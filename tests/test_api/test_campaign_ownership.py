"""Who may write to a table, and the sweep that keeps every write covered.

`ReaderGate` decides whether a request is served AT ALL, and every reader who
got through was equal: `campaign` is a field in the request body, so any
token-holder could `/edit` another table's prose, `/rescan` it, or
`DELETE /store-cluster` out of it. The gate was doing authorisation work it was
only built to do authentication for.
"""

import ast
from pathlib import Path

import pytest

from backend.campaign.ownership import may_write

#: EVERY ROUTER THAT WRITES TO A TABLE, swept as one.
#:
#: This was a single path, and the sweep it powered was the reason ownership is
#: enforced at all -- so a second router carrying seats, sessions, maps and
#: pictures had to arrive in this tuple on the day it was written, not the day
#: somebody remembered. That is the same argument the sweep makes about routes.
ROUTES: tuple[Path, ...] = (
    Path("backend/api/routes/homebrew.py"),
    Path("backend/api/routes/table.py"),
)

#: Empty since the fix round that gated the two former members: `plan-cluster`
#: now calls `may_touch` (ownership without the claim) and `draft-expansion`
#: calls `guard` -- both spend or disclose, so "read-only" stopped meaning
#: "free for everyone". Kept as a constant so the sweep's shape survives the
#: next route that genuinely belongs here, and every addition is argued.
READ_ONLY_POSTS: frozenset[str] = frozenset()

#: Either function refuses a write to a table this reader has no business
#: making, but THEY ARE NOT ONE STRICTER THAN THE OTHER -- each admits a case
#: the other refuses. `guard` asks "do you own this table" and CLAIMS it for
#: whoever writes to it first, so an unclaimed table admits anybody; `dm_only`
#: asks the narrower "are you seated in the DM's chair" via `roles.role_of`,
#: which returns a SEATED role before it ever falls back to ownership -- so a
#: reader seated with role `dm` who does NOT own the campaign PASSES
#: `dm_only` and would be REFUSED by `guard` (`ownership.may_write` requires
#: `owner == reader`), while an unclaimed table with nobody seated REFUSES
#: `dm_only` (no seat, no owner, `role_of` returns `""`) and would be ADMITTED
#: by `guard` (auto-claim). `/invite` uses `dm_only` on purpose: a co-DM
#: seating a player is delegation, not escalation, and that is exactly the
#: case `guard`'s ownership-only question cannot express.
#:
#: `_may_move` IS A THIRD SUCH FUNCTION, NOT A ROUTE THAT SKIPPED THE OTHERS.
#: `give_item`/`drop_item` call it instead of `guard` directly because it is a
#: second door beside `guard`, not a replacement for it: it falls through to
#: `guard` itself for everyone except a seated player or DM moving something
#: the party already holds. Walking only the route's own AST would not see
#: that inner `guard` call -- it lives in `_may_move`'s body, a different
#: function -- so `_may_move` has to be named here directly, the same way
#: `dm_only` is, rather than the sweep trying to inline every helper a route
#: might call.
OWNERSHIP_CHECKS = frozenset({"guard", "dm_only", "_may_move", "may_touch"})

#: Writes a PLAYER is supposed to be able to make to a table they do not own.
#:
#: THE OWNERSHIP GUARD IS THE WRONG TOOL HERE, not a rule being skipped.
#: `guard` asks "is this your table"; answering a scheduling poll is precisely
#: the thing a player does at somebody else's table, and requiring ownership
#: would mean only the DM could ever reply to their own question.
#:
#: EACH ONE MUST NARROW ITS OWN WRITE INSTEAD. `answer_sitting` can set exactly
#: one property on one edge, keyed to the reader the gate identified -- there
#: is no `reader` field in its body to forge. An entry added here without that
#: property is a hole, so the list stays short and every addition is argued.
PLAYER_WRITES = frozenset({"answer_sitting"})


def _handlers(paths: tuple[Path, ...] = ROUTES) -> list[tuple[ast.FunctionDef, set]]:
    """Every route function in the modules, with its HTTP verbs."""
    found = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            verbs = {
                d.func.attr
                for d in node.decorator_list
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
            }
            if verbs:
                found.append((node, verbs))
    return found


class TestEveryWriteRouteIsGuarded:
    """The same shape as the auth sweep, and for the same reason: a route added
    later must be covered the day it is added, not the day somebody remembers."""

    def test_there_are_routes_to_check(self):
        """Without this the sweep below passes by finding nothing -- which is
        exactly how the auth sweep once enumerated zero routes and went green."""
        assert len(_handlers()) > 10

    def test_each_mutating_route_calls_the_guard(self):
        missing = []
        for node, verbs in _handlers():
            if not (verbs & {"post", "delete", "put", "patch"}):
                continue
            if node.name in READ_ONLY_POSTS or node.name in PLAYER_WRITES:
                continue
            calls = {
                n.func.id for n in ast.walk(node)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            }
            if not calls & OWNERSHIP_CHECKS:
                missing.append(node.name)
        assert not missing, f"write routes with no ownership check: {missing}"

    def test_the_second_door_still_falls_through_to_the_guard(self):
        """`_may_move` is an ownership check ONLY BECAUSE OF ITS LAST LINE.

        `guard` and `dm_only` refuse by themselves; `_may_move` refuses by
        calling `guard` when its fast path does not admit the caller. Delete
        that one line and `give_item`/`drop_item` go completely unguarded while
        the sweep above stays green, because the sweep only asks whether the
        NAME appears in the route. So the name being in `OWNERSHIP_CHECKS` has
        to be earned here, on the body, the same way
        `test_a_player_write_takes_its_answerer_from_the_gate` earns the
        `PLAYER_WRITES` exemption on the body of the route it exempts.
        """
        tree = ast.parse(Path("backend/api/routes/table.py").read_text(encoding="utf-8"))
        bodies = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_may_move"
        ]
        assert len(bodies) == 1, "_may_move is named in OWNERSHIP_CHECKS but not defined"
        calls = {
            n.func.id for n in ast.walk(bodies[0])
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        assert "guard" in calls, (
            "_may_move no longer falls through to guard -- every route calling it "
            "is now unguarded, and the sweep above cannot see that"
        )

    def test_may_touch_still_asks_the_ownership_question(self):
        """`may_touch` is in OWNERSHIP_CHECKS only because its body applies
        `ownership.may_write` and raises. Hollow it out and `plan-cluster`
        goes unguarded while the sweep stays green."""
        tree = ast.parse(
            Path("backend/api/routes/homebrew.py").read_text(encoding="utf-8"))
        bodies = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "may_touch"
        ]
        assert len(bodies) == 1, "may_touch is named in OWNERSHIP_CHECKS but not defined"
        names = {
            n.attr for n in ast.walk(bodies[0]) if isinstance(n, ast.Attribute)
        }
        assert "may_write" in names, (
            "may_touch no longer consults ownership.may_write")

    def test_a_player_write_takes_its_answerer_from_the_gate(self):
        """The exemption is only sound while the route cannot be told who is
        answering. A `reader` field in the body would make "somebody marked me
        unavailable" a bug that looks exactly like a scheduling disagreement."""
        source = Path("backend/api/routes/table.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in PLAYER_WRITES:
                names = {
                    n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)
                }
                assert "reader" not in names, (
                    f"{node.name} reads a reader off the request body")
                calls = {
                    n.func.id for n in ast.walk(node)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                }
                assert "_reader" in calls, (
                    f"{node.name} does not take its answerer from the gate")

    def test_the_read_only_exemptions_still_exist(self):
        """A name left in the allowlist after the route is gone would silently
        exempt the next function that takes it."""
        names = {node.name for node, _ in _handlers()}
        assert READ_ONLY_POSTS <= names
        assert PLAYER_WRITES <= names


#: Every router with an HTTP surface, for the READ sweep. Wider than `ROUTES`:
#: the write sweep has no business in `access.py` (its routes are open by
#: design and would all "fail" it), but the read sweep's question -- CAN this
#: handler ask who is calling -- is asked of every route the app serves.
ALL_ROUTE_FILES: tuple[Path, ...] = (
    Path("backend/api/routes/access.py"),
    Path("backend/api/routes/lab.py"),
    *ROUTES,
)

#: Handlers that take no `Request` ON PURPOSE. Every entry needs a reason a
#: reviewer can reject; a name here without one is a hole. THE LIST IS THE
#: DECISION RECORD -- deleting a route must delete its row (enforced below),
#: and adding a Request-less route means arguing a new row past review.
UNGATED_BY_DESIGN: dict[str, str] = {
    "login": (
        "open by design, outside /api: how a returning player gets a token "
        "back. Gated, nobody with an account could ever sign in again. "
        "Returns no book text; one 401 message avoids account enumeration."),
    "read_invite": (
        "open by design, outside /api: an invited stranger holds no "
        "credential yet and must be told whose game they were asked to "
        "join. Needs a DM-minted code; returns campaign name and inviter "
        "only."),
    "accept_invite": (
        "open by design, outside /api: consumes a single-use DM-minted "
        "code and CREATES the credential it would otherwise demand."),
    "config": (
        "model list, prices, loaded-book titles and chapter counts, seed "
        "example subjects. Mild deployment metadata; no campaign material "
        "and no answer that differs by reader."),
    "read_log": (
        "safe by construction: it reports grants, and a grant IS the "
        "permission -- there is nothing in it a reader was not already "
        "allowed to see. The as_name coalesce is in the LOG query itself."),
    "list_books": (
        "book slugs, titles and chapter counts -- the shelf, not the "
        "prose. The picker needs it before a campaign exists."),
    "read_asset": (
        "bytes behind a content-addressed id (sha256, 256 bits): "
        "unguessable while nothing ungated hands ids out, which the "
        "/portraits gate now guarantees. Gating it would also break the "
        "immutable-cache contract player browsers already hold."),
}


class TestEveryRouteKnowsItsCaller:
    """The read sibling of the write sweep above: a route that takes no
    `Request` CANNOT ask who is calling and serves everyone the DM-shaped
    payload. Fourteen of those became the player-boundary audit; this makes
    the fifteenth a red test on the day it is written."""

    def test_there_are_routes_to_check(self):
        assert len(_handlers(ALL_ROUTE_FILES)) > 30

    def test_every_route_can_ask_who_is_calling(self):
        missing = []
        for node, _verbs in _handlers(ALL_ROUTE_FILES):
            if node.name in UNGATED_BY_DESIGN:
                continue
            annotations = {
                a.annotation.id
                for a in [*node.args.args, *node.args.kwonlyargs]
                if isinstance(a.annotation, ast.Name)
            }
            if "Request" not in annotations:
                missing.append(node.name)
        assert not missing, (
            "routes that cannot ask who is calling (take no Request) and are "
            f"not argued onto UNGATED_BY_DESIGN: {missing}")

    def test_the_allowlist_names_only_routes_that_exist(self):
        """A stale entry would silently exempt the next function to take
        its name -- the same discipline READ_ONLY_POSTS keeps."""
        names = {node.name for node, _ in _handlers(ALL_ROUTE_FILES)}
        assert set(UNGATED_BY_DESIGN) <= names, (
            set(UNGATED_BY_DESIGN) - names)

    def test_every_exemption_states_its_reason(self):
        for name, reason in UNGATED_BY_DESIGN.items():
            assert len(reason.split()) >= 8, (
                f"{name}: an allow-list entry without an argued reason "
                "is a hole")


class TestTheRule:
    """Three ways to be allowed, each a real state rather than a hole."""

    def test_an_unowned_campaign_is_open(self):
        """They predate this, and refusing would lock a DM out of their own
        table."""
        assert may_write("", "alice")

    def test_an_unidentified_reader_is_allowed(self):
        """`ACCESS_TOKENS` unset is the documented local case: nobody is
        identified, so there is nobody to check."""
        assert may_write("alice", "")

    def test_the_owner_may_write(self):
        assert may_write("alice", "alice")

    def test_another_reader_may_not(self):
        assert not may_write("alice", "bob")

    def test_nobody_at_all_is_allowed(self):
        assert may_write("", "")

    @pytest.mark.parametrize("owner,reader", [("Alice", "alice"), ("alice ", "alice")])
    def test_the_name_is_compared_exactly(self, owner, reader):
        """`mint_token` refuses a name with a comma or a colon and nothing
        else, so two readers CAN differ only by case -- folding here would let
        one write as the other."""
        assert not may_write(owner, reader)


class TestTheGuardActuallyRefuses:
    """The sweep above proves the guard is CALLED. This proves it says no --
    without which the sweep would be checking that every route runs a function
    that does nothing."""

    PREFIX = "pytest-own"

    @pytest.fixture
    def table(self):
        from backend.core.database import neo4j_session

        slug = f"{self.PREFIX}-camp"
        with neo4j_session() as session:
            session.run("MATCH (c:Campaign {slug:$s}) DETACH DELETE c",
                        {"s": slug}).consume()
            session.run("CREATE (:Campaign {slug:$s, name:'T', plane:'campaign'})",
                        {"s": slug}).consume()
            yield slug
            session.run("MATCH (c:Campaign {slug:$s}) DETACH DELETE c",
                        {"s": slug}).consume()

    def _request(self, reader):
        class _Req:
            scope = {"reader": reader} if reader else {}
        return _Req()

    def test_a_foreign_reader_is_refused(self, table):
        from fastapi import HTTPException

        from backend.api.routes.homebrew import guard

        guard(self._request("alice"), table)          # alice claims it
        with pytest.raises(HTTPException) as raised:
            guard(self._request("bob"), table)
        assert raised.value.status_code == 403

    def test_the_owner_is_let_through(self, table):
        from backend.api.routes.homebrew import guard

        guard(self._request("alice"), table)
        assert guard(self._request("alice"), table) == "alice"

    def test_the_first_identified_writer_claims_it(self, table):
        """Protection arrives without a migration, and without a DM losing a
        table they made before any of this existed."""
        from backend.core.database import neo4j_session

        from backend.api.routes.homebrew import guard

        assert guard(self._request("alice"), table) == "alice"
        with neo4j_session() as session:
            owner = session.run("MATCH (c:Campaign {slug:$s}) RETURN c.owner AS o",
                                {"s": table}).single()["o"]
        assert owner == "alice"

    def test_an_open_deployment_claims_nothing(self, table):
        """With `ACCESS_TOKENS` unset nobody is identified, so there is nobody
        to record and nothing to check."""
        from backend.core.database import neo4j_session

        from backend.api.routes.homebrew import guard

        assert guard(self._request(""), table) == ""
        with neo4j_session() as session:
            owner = session.run("MATCH (c:Campaign {slug:$s}) RETURN c.owner AS o",
                                {"s": table}).single()["o"]
        assert not owner

    def test_a_campaign_that_does_not_exist_is_not_conjured(self, table):
        """Claiming is a MATCH, not a MERGE: a typo in a slug must not create an
        empty table owned by whoever made the typo."""
        from backend.core.database import neo4j_session

        from backend.api.routes.homebrew import guard

        guard(self._request("alice"), f"{self.PREFIX}-typo")
        with neo4j_session() as session:
            n = session.run("MATCH (c:Campaign {slug:$s}) RETURN count(c) AS n",
                            {"s": f"{self.PREFIX}-typo"}).single()["n"]
        assert n == 0

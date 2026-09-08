"""The migration that gives sessions written before `closed_at` a closing.

ITS DOCSTRING MADE THREE SAFETY CLAIMS AND NOTHING ASSERTED ANY OF THEM: that
the plan writes nothing, that a second run is a no-op, and that what gets
closed is exactly what was printed. The third was FALSE as written -- plan and
apply were two human invocations, so a session opened between them was closed
without ever appearing in the list the operator approved -- and the other two
were true only by inspection. A dozen modules under `backend/scripts/` have
tests here; this one is a write against every `:Session` in a database that
holds two published books, which is the last place to rely on inspection.
"""

import pytest

from backend.campaign import sessions
from backend.core.database import neo4j_session, read_only_session
from backend.scripts.close_legacy_sessions import apply, plan

PREFIX = "pytest-legacy"
SLUG = f"{PREFIX}-camp"
#: A SECOND TABLE IS THE WHOLE POINT OF `--campaign`. Bounding a run to one
#: campaign cannot be tested with one campaign in the graph -- every scope
#: gives the same answer -- so the fixture builds the case the flag exists for.
OTHER = f"{PREFIX}-other"

pytestmark = pytest.mark.neo4j

#: EVERY WRITE HERE IS BOUNDED BY `--campaign` EXCEPT THE ONE TEST ABOUT NOT
#: BEING BOUNDED. An unbounded `apply` closes every open `:Session` in the test
#: database, including any another module's fixture is holding open, and a
#: migration test that quietly rewrites the rest of the suite's data is a
#: worse artifact than the untested script it replaces.


def _clean(s):
    for slug in (SLUG, OTHER):
        s.run("MATCH (c:Campaign {slug:$c})-[:HAS_SESSION]->(x:Session) "
              "DETACH DELETE x", {"c": slug}).consume()
        s.run("MATCH (n) WHERE n.campaign = $c DETACH DELETE n", {"c": slug}).consume()
        s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c", {"c": slug}).consume()


@pytest.fixture
def tables():
    with neo4j_session() as session:
        _clean(session)
        for slug in (SLUG, OTHER):
            session.run("CREATE (:Campaign {slug:$c, name:'L', plane:'campaign'})",
                        {"c": slug}).consume()
        yield session
        _clean(session)


def _open(session, slug, **kw):
    return session.execute_write(lambda tx: sessions.open_session(tx, slug=slug, **kw))


def _ids(rows):
    return sorted(r["id"] for r in rows)


def _is_open(session, slug, session_id):
    rows = session.execute_read(lambda tx: sessions.sessions(tx, slug=slug))
    return next(r["open"] for r in rows if r["id"] == session_id)


class TestThePlan:
    def test_an_open_session_is_found(self, tables):
        made = _open(tables, SLUG, title="The Sea Battle")
        found = plan(tables)
        assert made["id"] in _ids(found)

    def test_the_plan_writes_nothing(self, tables):
        """The claim `PLAN` carries in a comment -- "read-only, no `SET`" --
        run against a session Neo4j refuses writes on, so a `SET` slipped in
        later is a failing test rather than a silent migration."""
        made = _open(tables, SLUG, title="Untouched")
        with read_only_session() as reading:
            assert made["id"] in _ids(plan(reading))
        assert _is_open(tables, SLUG, made["id"])

    def test_a_session_the_dm_already_closed_is_not_in_it(self, tables):
        made = _open(tables, SLUG, title="Ended properly")
        tables.execute_write(lambda tx: sessions.close_session(
            tx, slug=SLUG, session=made["id"]))
        assert made["id"] not in _ids(plan(tables))


class TestTheWrite:
    def test_applying_closes_the_open_session(self, tables):
        made = _open(tables, SLUG, title="The Sea Battle")
        assert _is_open(tables, SLUG, made["id"])
        apply(tables, campaign=SLUG)
        assert not _is_open(tables, SLUG, made["id"])

    def test_a_second_run_closes_nothing(self, tables):
        """"Runs once, safely more than once" -- the predicate is
        `closed_at IS NULL`, so the second run has nothing left to match and
        needs no marker of its own to know that."""
        _open(tables, SLUG, title="Once")
        assert len(apply(tables, campaign=SLUG)) == 1
        assert apply(tables, campaign=SLUG) == []

    def test_what_is_closed_is_exactly_what_is_reported(self, tables):
        """The claim that was false while plan and apply were two invocations.

        `APPLY` returns the rows it stamped rather than a count, so the list on
        screen IS the list in the graph -- there is no second reading of the
        database between them for a session opened in the meantime to slip
        through unprinted.
        """
        one = _open(tables, SLUG, title="First")
        two = _open(tables, SLUG, title="Second")
        closed = apply(tables, campaign=SLUG)
        assert _ids(closed) == sorted([one["id"], two["id"]])
        assert not any(r["open"] for r in
                       tables.execute_read(lambda tx: sessions.sessions(tx, slug=SLUG)))

    def test_a_closing_the_dm_asserted_is_not_overwritten(self, tables):
        """The migration dates a closing to itself, which is only honest for a
        session that has none. Moving a real one would be inventing data."""
        made = _open(tables, SLUG, title="Ended properly")
        tables.execute_write(lambda tx: sessions.close_session(
            tx, slug=SLUG, session=made["id"]))
        before = tables.run("MATCH (s:Session {id:$id}) RETURN s.closed_at AS at",
                            {"id": made["id"]}).single()["at"]
        apply(tables, campaign=SLUG)
        after = tables.run("MATCH (s:Session {id:$id}) RETURN s.closed_at AS at",
                           {"id": made["id"]}).single()["at"]
        assert before == after


class TestTheCampaignBound:
    """The script is DATABASE-WIDE by default, on a database that holds two
    published books and every table drawing on them. Naming a table is scope,
    not a recency guess: it does not decide which session was last, only which
    game is being migrated."""

    def test_the_plan_bounds_itself_to_one_table(self, tables):
        mine = _open(tables, SLUG, title="Mine")
        theirs = _open(tables, OTHER, title="Theirs")
        found = _ids(plan(tables, campaign=SLUG))
        assert mine["id"] in found
        assert theirs["id"] not in found

    def test_the_write_leaves_the_other_table_alone(self, tables):
        mine = _open(tables, SLUG, title="Mine")
        theirs = _open(tables, OTHER, title="Theirs")
        assert _ids(apply(tables, campaign=SLUG)) == [mine["id"]]
        assert not _is_open(tables, SLUG, mine["id"])
        assert _is_open(tables, OTHER, theirs["id"]), (
            "a run bounded to one table must not close another table's night")

    def test_no_campaign_means_every_campaign(self, tables):
        """The default stays the whole-database event the migration is.

        ASSERTS MEMBERSHIP, NOT EQUALITY, and the difference is the point: an
        unbounded run reaches every open session in the database, so the set it
        returns is not this test's to predict. That it contains BOTH tables is
        exactly the claim.
        """
        mine = _open(tables, SLUG, title="Mine")
        theirs = _open(tables, OTHER, title="Theirs")
        closed = _ids(apply(tables))
        assert mine["id"] in closed
        assert theirs["id"] in closed

    def test_a_slug_nothing_uses_closes_nothing(self, tables):
        """A typo in a slug must be a no-op, not a database-wide run."""
        made = _open(tables, SLUG, title="Mine")
        assert apply(tables, campaign=f"{PREFIX}-typo") == []
        assert _is_open(tables, SLUG, made["id"])

"""The gate holding over HTTP, for a reader who is really a player.

The unit tests cover the queries. This covers the thing that actually ships: a
player holding a valid token, hitting the endpoints directly rather than
through a screen, because a token reaches every route whether or not any screen
calls it.
"""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.api import auth
from backend.api.main import app
from backend.campaign import inventory, roles
from backend.core.config import settings
from backend.core.database import neo4j_session
from backend.player import reader as visibility

PREFIX = "pytest-gate"
SLUG = f"{PREFIX}-camp"
STRAHD = f"{PREFIX}:strahd"
SECRET = f"{PREFIX}:the-twist"
TOME = f"{PREFIX}:tome"

DM_TOKEN = "gate-dm-token-for-tests"
PLAYER_TOKEN = "gate-player-token-for-tests"


@pytest.fixture
def table(monkeypatch):
    monkeypatch.setattr(
        settings, "access_tokens",
        f"ana:{auth.fingerprint(DM_TOKEN)},ben:{auth.fingerprint(PLAYER_TOKEN)}")
    with neo4j_session() as session:
        def clean(s):
            s.run("MATCH (n) WHERE n.campaign = $c DETACH DELETE n",
                  {"c": SLUG}).consume()
            s.run("MATCH (n) WHERE n.id STARTS WITH $p DETACH DELETE n",
                  {"p": PREFIX}).consume()
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                  {"c": SLUG}).consume()

        clean(session)
        session.run(
            "CREATE (:Campaign {slug:$slug, name:'Gate', campaign:$slug, "
            "  owner:'ana'}) "
            "CREATE (:Entity:NPC {id:$s, plane:'canon', "
            "  name:'Strahd von Zarovich'}) "
            "CREATE (:Entity:ITEM {id:$t, plane:'canon', name:'Tome'}) "
            "CREATE (:Section {id:$twist, heading:'The Twist', "
            "  text:'Ireena is his lost bride.', plane:'canon'})",
            {"slug": SLUG, "s": STRAHD, "t": TOME, "twist": SECRET}).consume()
        session.execute_write(lambda tx: roles.seat(
            tx, slug=SLUG, reader="ben", role=roles.PLAYER))
        yield session
        clean(session)


def _as(token: str) -> TestClient:
    client = TestClient(app)
    client.headers["Authorization"] = f"Bearer {token}"
    return client


class TestAPlayerHittingTheEndpointsDirectly:
    def test_an_unrevealed_entity_is_not_there(self, table):
        got = _as(PLAYER_TOKEN).get("/api/homebrew/entity", params={
            "entity_id": STRAHD, "campaign": SLUG})
        assert got.status_code == 404

    def test_an_unrevealed_scene_is_not_there(self, table):
        got = _as(PLAYER_TOKEN).get("/api/homebrew/section", params={
            "section_id": SECRET, "campaign": SLUG})
        assert got.status_code == 404

    def test_the_prose_is_not_in_the_refusal(self, table):
        """A 404 that quotes the thing it is refusing has refused nothing."""
        got = _as(PLAYER_TOKEN).get("/api/homebrew/section", params={
            "section_id": SECRET, "campaign": SLUG})
        assert "lost bride" not in got.text

    def test_search_does_not_confirm_a_name_exists(self, table):
        """Every screen can be gated and the search box still answers "does an
        entity called Strahd exist" with a yes."""
        found = _as(PLAYER_TOKEN).get("/api/table/search", params={
            "campaign": SLUG, "q": "strahd"}).json()["found"]
        assert found == []

    def test_the_assistant_is_closed_to_them(self, table):
        """It reads the whole book and cannot yet be seeded from the revealed
        closure, so it is refused rather than filtered."""
        got = _as(PLAYER_TOKEN).post("/api/lab/chat", json={
            "message": "who is Strahd?", "campaign": SLUG,
            "session_id": f"{PREFIX}-session"})
        assert got.status_code == 403
        assert "Strahd" not in got.json()["detail"]

    def test_a_player_may_not_reveal_things_to_themselves(self, table):
        got = _as(PLAYER_TOKEN).post("/api/table/reveal", json={
            "campaign": SLUG, "target": STRAHD})
        assert got.status_code == 403


class TestTheDMIsUnaffected:
    def test_the_owner_reads_everything(self, table):
        got = _as(DM_TOKEN).get("/api/homebrew/section", params={
            "section_id": SECRET, "campaign": SLUG})
        assert got.status_code == 200 and "lost bride" in got.json()["text"]

    def test_the_owner_can_reveal(self, table):
        assert _as(DM_TOKEN).post("/api/table/reveal", json={
            "campaign": SLUG, "target": STRAHD}).status_code == 200


class TestAfterARevealTheDoorOpens:
    def test_the_entity_arrives(self, table):
        _as(DM_TOKEN).post("/api/table/reveal",
                           json={"campaign": SLUG, "target": STRAHD})
        got = _as(PLAYER_TOKEN).get("/api/homebrew/entity", params={
            "entity_id": STRAHD, "campaign": SLUG})
        assert got.status_code == 200
        assert got.json()["name"] == "Strahd von Zarovich"

    def test_the_scene_stays_shut_until_it_too_is_given(self, table):
        """Knowing somebody exists is not having read the book about them."""
        _as(DM_TOKEN).post("/api/table/reveal",
                           json={"campaign": SLUG, "target": STRAHD})
        assert _as(PLAYER_TOKEN).get("/api/homebrew/section", params={
            "section_id": SECRET, "campaign": SLUG}).status_code == 404

    def test_concealing_shuts_it_again(self, table):
        _as(DM_TOKEN).post("/api/table/reveal",
                           json={"campaign": SLUG, "target": STRAHD})
        _as(DM_TOKEN).request("DELETE", "/api/table/reveal", params={
            "campaign": SLUG, "target": STRAHD})
        assert _as(PLAYER_TOKEN).get("/api/homebrew/entity", params={
            "entity_id": STRAHD, "campaign": SLUG}).status_code == 404


class TestTheShapeThatKeepsItTrue:
    """Not what the queries return -- what they are ALLOWED to be.

    Every leak this layer can have is a player query that selects a row before
    checking a grant, so the check is that no player query exists which is not
    anchored on one.
    """

    def _queries(self) -> dict:
        import backend.api.routes.table as table_routes

        return {
            "ENTITY_PLAYER": visibility.ENTITY_PLAYER,
            "SECTION_PLAYER": visibility.SECTION_PLAYER,
            "SEARCH_PLAYER": table_routes.SEARCH_PLAYER,
        }

    def _grant_only_queries(self) -> dict:
        """A second, narrower tier: player queries anchored on a `REVEALED`
        grant alone, with no rulebook branch.

        NOT FOLDED INTO `_queries()`, because the rulebook check there is a
        real second legitimate branch for an ENTITY or a SEARCH result --
        `Fireball` is public because it is in a rulebook -- and there is no
        equivalent for `PROVENANCE_PLAYER`: a `HOLDS` edge's holder (an NPC,
        the party) is never "public because it's in a rulebook" the way a
        spell is. Bolting a `b.reference = true` clause onto a query that has
        no real use for it would satisfy `test_every_player_query_gates_
        before_it_returns` instead of meaning anything, which is worse than
        leaving the query out of that tier. It still belongs in the
        parameter sweep below, so it gets its own dict rather than no dict
        at all.
        """
        from backend.campaign import inventory

        return {
            "PROVENANCE_PLAYER": inventory.PROVENANCE_PLAYER,
        }

    def test_every_player_query_gates_before_it_returns(self):
        """The rule survived the rulebook, in a stronger form.

        It used to be "the first line matches REVEALED", which stopped holding
        when public material gave the selection a second legitimate branch. The
        thing that actually matters is unchanged: the gate is part of choosing
        the rows, not something applied to rows already chosen. So everything
        before the first RETURN must carry BOTH branches -- the grant and the
        rulebook -- and a query that gained a third would fail here until
        somebody wrote it down.
        """
        for name, cypher in self._queries().items():
            selection = cypher.split("RETURN")[0]
            assert "REVEALED" in selection, f"{name} does not check a grant"
            assert "b.reference = true" in selection, (
                f"{name} does not check for a rulebook")

    def test_every_grant_only_query_gates_before_it_returns(self):
        """The second tier's half of the same rule -- anchored on `REVEALED`
        alone, deliberately with no rulebook assertion. See
        `_grant_only_queries` for why that absence is a decision rather than
        a gap."""
        for name, cypher in self._grant_only_queries().items():
            selection = cypher.split("RETURN")[0]
            assert "REVEALED" in selection, f"{name} does not check a grant"

    def test_no_player_query_takes_its_visibility_from_a_parameter(self):
        """An argument a caller can get wrong is one they can get wrong in the
        widening direction. `['']` would make the whole graph public, since
        every id starts with the empty string.

        BOTH TIERS. `PROVENANCE_PLAYER` is the first player query whose
        visibility branch reads a parameter at all (`holder.id = $party`),
        and it is safe only because `provenance_player` fills `$party`
        server-side rather than taking it from a caller -- a fact nothing
        structural recorded until this sweep was widened to cover it.
        """
        both = {**self._queries(), **self._grant_only_queries()}
        for name, cypher in both.items():
            selection = cypher.split("RETURN")[0]
            assert "$public" not in selection, f"{name} is told what is public"
            assert "$prefixes" not in selection, f"{name} is told what is public"

    def test_there_are_player_queries_to_check(self):
        """Without this the sweep above passes by finding nothing, which is how
        the auth sweep once enumerated zero routes and went green."""
        assert visibility.ENTITY_PLAYER and visibility.SECTION_PLAYER
        assert self._grant_only_queries()


class TestTheQuieterLeaks:
    """Not the screens anybody thinks about -- the lists beside them."""

    def test_the_atlas_does_not_name_places_they_have_not_met(self, table):
        """Every pin can be hidden and the sidebar still says Castle Ravenloft
        exists."""
        maps = _as(PLAYER_TOKEN).get("/api/table/maps",
                                     params={"campaign": SLUG}).json()["maps"]
        assert maps == []

    def test_the_plan_for_tonight_is_the_dm_s(self, table):
        """What a DM MEANT to run is next session's plot in list form."""
        session = _as(DM_TOKEN).post("/api/table/session",
                                     json={"campaign": SLUG}).json()["id"]
        got = _as(PLAYER_TOKEN).get("/api/table/session/diff", params={
            "campaign": SLUG, "session_id": session})
        assert got.status_code == 403

    def test_the_transcript_suggestions_are_the_dm_s(self, table):
        got = _as(PLAYER_TOKEN).get("/api/table/session/touched", params={
            "campaign": SLUG, "session_id": f"hb:{SLUG}:session-1"})
        assert got.status_code == 403


class TestAnItemsHistoryIsGatedTooNotJustItsCurrentHolder:
    """`read_provenance` took no `Request` at all until this was found --
    every hand an item passed through, NPCs included, went to any caller. The
    fix draws the same boundary `read_inventory` already draws for "now"."""

    def _give(self, holder, at):
        return _as(DM_TOKEN).post("/api/table/inventory/give", json={
            "campaign": SLUG, "item": TOME, "holder": holder, "at_session": at})

    def test_a_player_does_not_learn_an_unrevealed_holder_carried_it(self, table):
        self._give(STRAHD, "1")
        self._give(inventory.party_id(SLUG), "4")
        found = _as(PLAYER_TOKEN).get("/api/table/inventory/provenance", params={
            "campaign": SLUG, "item": TOME}).json()["held_by"]
        assert [f["holder"] for f in found] == ["The party"]

    def test_a_revealed_holder_becomes_visible(self, table):
        self._give(STRAHD, "1")
        self._give(inventory.party_id(SLUG), "4")
        _as(DM_TOKEN).post("/api/table/reveal",
                           json={"campaign": SLUG, "target": STRAHD})
        found = _as(PLAYER_TOKEN).get("/api/table/inventory/provenance", params={
            "campaign": SLUG, "item": TOME}).json()["held_by"]
        assert {f["holder"] for f in found} == {"Strahd von Zarovich", "The party"}

    def test_the_dm_sees_every_hand_regardless_of_reveal(self, table):
        self._give(STRAHD, "1")
        self._give(inventory.party_id(SLUG), "4")
        found = _as(DM_TOKEN).get("/api/table/inventory/provenance", params={
            "campaign": SLUG, "item": TOME}).json()["held_by"]
        assert {f["holder"] for f in found} == {"Strahd von Zarovich", "The party"}


class TestAnItemTheTableHasNoClaimOnHasNoHistoryToRead:
    """The second half of the same gate, and the half that was missing.

    Filtering the HOLDERS still let any `$item` through, so a seated player
    who could name an id -- and `SEARCH_PLAYER` hands out `e.id` for every
    revealed entity and every entity in a rulebook -- could ask after an
    item the party has never seen and be told which revealed NPC has been
    carrying it since session 2.
    """

    def _give(self, holder, at):
        return _as(DM_TOKEN).post("/api/table/inventory/give", json={
            "campaign": SLUG, "item": TOME, "holder": holder, "at_session": at})

    def _provenance(self, token):
        return _as(token).get("/api/table/inventory/provenance", params={
            "campaign": SLUG, "item": TOME}).json()["held_by"]

    def test_a_player_probing_an_item_the_party_never_held_learns_nothing(self, table):
        """The holder is REVEALED, so the holder gate alone would pass this
        row straight through -- it is the item gate that refuses it."""
        self._give(STRAHD, "2")
        _as(DM_TOKEN).post("/api/table/reveal",
                           json={"campaign": SLUG, "target": STRAHD})
        assert self._provenance(PLAYER_TOKEN) == []

    def test_not_even_the_name_of_the_holder_is_in_the_response(self, table):
        """A refusal that names what it is refusing has refused nothing."""
        self._give(STRAHD, "2")
        _as(DM_TOKEN).post("/api/table/reveal",
                           json={"campaign": SLUG, "target": STRAHD})
        got = _as(PLAYER_TOKEN).get("/api/table/inventory/provenance", params={
            "campaign": SLUG, "item": TOME})
        assert "Strahd" not in got.text

    def test_the_dm_reads_the_full_history_of_that_same_item(self, table):
        """The gate is the player's, not the route's."""
        self._give(STRAHD, "2")
        assert [f["holder"] for f in self._provenance(DM_TOKEN)] == [
            "Strahd von Zarovich"]

    def test_an_item_the_party_once_held_still_has_a_readable_history(self, table):
        """"We had it once" is the case provenance exists to answer, so a
        CLOSED party holding opens the item, not just an open one."""
        self._give(inventory.party_id(SLUG), "1")
        self._give(STRAHD, "2")
        _as(DM_TOKEN).post("/api/table/reveal",
                           json={"campaign": SLUG, "target": STRAHD})
        assert {f["holder"] for f in self._provenance(PLAYER_TOKEN)} == {
            "The party", "Strahd von Zarovich"}

    def test_a_revealed_item_opens_its_own_history(self, table):
        """The other branch of the item gate: the table has been shown the
        thing itself, so what it knows about its hands is not a leak."""
        self._give(STRAHD, "2")
        for target in (STRAHD, TOME):
            _as(DM_TOKEN).post("/api/table/reveal",
                               json={"campaign": SLUG, "target": target})
        assert [f["holder"] for f in self._provenance(PLAYER_TOKEN)] == [
            "Strahd von Zarovich"]


class TestWhatWeKnow:
    """The players' shared memory, which is the thing six people actually lose
    between sessions."""

    def test_an_untold_table_is_told_so(self, table):
        got = _as(PLAYER_TOKEN).get("/api/table/ask", params={
            "campaign": SLUG, "q": "who is Strahd?"}).json()
        assert got["passages"] == [] and "told about" in got["why"]

    def test_the_prose_is_not_in_the_answer_either(self, table):
        got = _as(PLAYER_TOKEN).get("/api/table/ask", params={
            "campaign": SLUG, "q": "tell me about the bride"})
        assert "lost bride" not in got.text

    def test_a_revealed_scene_is_quoted_back(self, table):
        for target in (STRAHD, SECRET):
            _as(DM_TOKEN).post("/api/table/reveal",
                               json={"campaign": SLUG, "target": target})
        got = _as(PLAYER_TOKEN).get("/api/table/ask", params={
            "campaign": SLUG, "q": "what about the twist?"}).json()
        assert [p["heading"] for p in got["passages"]] == ["The Twist"]

    def test_an_empty_question_asks_nothing(self, table):
        got = _as(PLAYER_TOKEN).get("/api/table/ask", params={
            "campaign": SLUG, "q": "  "}).json()
        assert got["passages"] == []


class TestTheScreensThatAreTheDMsWhole:
    """Not a narrowed view -- no view. A running order is the plot of
    everything the table has not reached, listed in order."""

    def test_the_running_order_is_refused(self, table):
        got = _as(PLAYER_TOKEN).get("/api/homebrew/running-order",
                                    params={"campaign": SLUG})
        assert got.status_code == 403

    def test_the_cast_is_refused(self, table):
        """It names every NPC, place and quest this table invented, including
        the ones nobody has met."""
        got = _as(PLAYER_TOKEN).get("/api/homebrew/elements",
                                    params={"campaign": SLUG})
        assert got.status_code == 403

    def test_the_dm_still_reads_both(self, table):
        for path in ("running-order", "elements"):
            got = _as(DM_TOKEN).get(f"/api/homebrew/{path}",
                                    params={"campaign": SLUG})
            assert got.status_code == 200, path


class TestTheAdventureLog:
    def test_a_player_may_read_it(self, table):
        """Safe by construction: it reports grants, and a grant is the
        permission."""
        _as(DM_TOKEN).post("/api/table/reveal",
                           json={"campaign": SLUG, "target": STRAHD})
        got = _as(PLAYER_TOKEN).get("/api/table/log", params={"campaign": SLUG})
        assert got.status_code == 200
        assert got.json()["log"][0]["learned"][0]["name"] == "Strahd von Zarovich"

    def test_it_holds_nothing_ungranted(self, table):
        _as(DM_TOKEN).post("/api/table/reveal",
                           json={"campaign": SLUG, "target": STRAHD})
        got = _as(PLAYER_TOKEN).get("/api/table/log", params={"campaign": SLUG})
        assert "lost bride" not in got.text and "The Twist" not in got.text

    def test_an_alias_is_what_the_log_remembers(self, table):
        _as(DM_TOKEN).post("/api/table/reveal", json={
            "campaign": SLUG, "target": STRAHD, "as_name": "the coachman"})
        got = _as(PLAYER_TOKEN).get("/api/table/log", params={"campaign": SLUG})
        assert "coachman" in got.text and "Strahd" not in got.text

    def test_the_dm_may_read_their_own_log(self, table):
        got = _as(DM_TOKEN).get("/api/table/log", params={"campaign": SLUG})
        assert got.status_code == 200

    def test_a_stranger_to_the_table_may_not_read_its_log(self, table):
        """`read_log` took no `Request` and could not tell a seated player
        from any other valid token on the deployment -- any campaign slug,
        including one this reader has never sat at. `ben` is seated at
        `SLUG`, not at `other`."""
        other = f"{PREFIX}-other-log"
        with neo4j_session() as s:
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                  {"c": other}).consume()
            s.run("CREATE (:Campaign {slug:$c, campaign:$c, name:'O', "
                  "owner:'ana'})", {"c": other}).consume()
        got = _as(PLAYER_TOKEN).get("/api/table/log", params={"campaign": other})
        with neo4j_session() as s:
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                  {"c": other}).consume()
        assert got.status_code == 403


class TestThePartysPockets:
    def test_a_player_does_not_read_an_npc_s_inventory(self, table):
        """The full ledger names every holder, so reading it would tell a
        player that somebody called Strahd is carrying a tome."""
        table.run(
            "MERGE (i:Entity:ITEM {id:$i, plane:'canon', name:'Tome'})",
            {"i": f"{PREFIX}:tome"}).consume()
        _as(DM_TOKEN).post("/api/table/inventory/give", json={
            "campaign": SLUG, "item": f"{PREFIX}:tome", "holder": STRAHD})
        got = _as(PLAYER_TOKEN).get("/api/table/inventory",
                                    params={"campaign": SLUG})
        assert got.json()["held"] == []
        assert "Strahd" not in got.text

    def test_but_does_read_the_party_s(self, table):
        table.run(
            "MERGE (i:Entity:ITEM {id:$i, plane:'canon', name:'Rope'})",
            {"i": f"{PREFIX}:rope"}).consume()
        _as(DM_TOKEN).post("/api/table/inventory/give", json={
            "campaign": SLUG, "item": f"{PREFIX}:rope",
            "holder": f"hb:{SLUG}:the-party"})
        got = _as(PLAYER_TOKEN).get("/api/table/inventory",
                                    params={"campaign": SLUG}).json()["held"]
        assert [h["name"] for h in got] == ["Rope"]

    def test_a_player_cannot_hand_things_around(self, table):
        got = _as(PLAYER_TOKEN).post("/api/table/inventory/give", json={
            "campaign": SLUG, "item": f"{PREFIX}:rope", "holder": STRAHD})
        assert got.status_code == 403


class TestARefusalSaysWhyItRefused:
    """One gate now guards three different things, and a message that explains
    the wrong one reads as a broken product rather than a closed door."""

    def test_the_running_order_talks_about_the_running_order(self, table):
        detail = _as(PLAYER_TOKEN).get("/api/homebrew/running-order",
                                       params={"campaign": SLUG}).json()["detail"]
        assert "running order" in detail and "assistant" not in detail

    def test_the_cast_talks_about_the_cast(self, table):
        detail = _as(PLAYER_TOKEN).get("/api/homebrew/elements",
                                       params={"campaign": SLUG}).json()["detail"]
        assert "not met" in detail and "assistant" not in detail

    def test_the_assistant_talks_about_the_assistant(self, table):
        detail = _as(PLAYER_TOKEN).post("/api/lab/chat", json={
            "message": "hello", "campaign": SLUG,
            "session_id": "t"}).json()["detail"]
        assert "assistant" in detail

    def test_no_refusal_names_what_it_is_hiding(self, table):
        """A 403 that quotes the secret has refused nothing."""
        for got in (
            _as(PLAYER_TOKEN).get("/api/homebrew/running-order",
                                  params={"campaign": SLUG}),
            _as(PLAYER_TOKEN).get("/api/homebrew/elements",
                                  params={"campaign": SLUG}),
        ):
            assert "Strahd" not in got.text and "lost bride" not in got.text


class _Req:
    """The one thing `auth.reader_of` reads off a request."""

    def __init__(self, reader: str):
        self.scope = {"reader": reader}


class TestOmittingTheCampaignIsNotAWayIn:
    """`dm_only` used to return early on an empty campaign; `campaign` is
    OPTIONAL on the lab routes, so a player who omitted the field got the
    whole-book assistant on the DM's bill. Verified live before this fix."""

    def test_a_player_omitting_the_campaign_is_still_refused(self, table):
        got = _as(PLAYER_TOKEN).post("/api/lab/chat", json={
            "message": "who is Strahd, what is his weakness?",
            "session_id": f"{PREFIX}-no-campaign"})
        assert got.status_code == 403
        assert "Strahd" not in got.json()["detail"]

    def test_generate_is_closed_the_same_way(self, table):
        got = _as(PLAYER_TOKEN).post("/api/lab/generate", json={
            "kind": "npc", "subject": "the dusk elf"})
        assert got.status_code == 403

    def test_the_dm_keeps_book_only_mode(self, table):
        """`campaign: null` is what ChatPane sends for canon-only chat; the
        gate must pass the DM without a table named. Called directly so the
        test proves the GATE and never spends a model call."""
        from backend.api.routes.homebrew import dm_only

        dm_only(_Req("ana"), "")  # ana owns the table; must not raise

    def test_a_seated_dm_who_owns_nothing_is_refused(self, table):
        """Used to prove a seated `dm` passed book-only mode without owning
        the table -- that WAS the hole: a non-owner treating a seat as the
        DM's chair. Under the no-co-DM ruling there is no `dm` chair, so
        `roles.seat` can no longer write this row; it is planted directly to
        prove `role_of`/`runs_a_table` fail closed on one that predates the
        ruling. `cody` is seated (so `tables_for` is non-empty) but does not
        own `SLUG`, so `dm_only` refuses with its own reason, not
        `WHY_NO_TABLE` -- the seated-nowhere message would be the wrong
        refusal for someone who plainly has a table, just not as its DM."""
        from backend.api.routes.homebrew import WHY_DM_ONLY, dm_only

        with neo4j_session() as s:
            s.run(
                "MATCH (c:Campaign {slug:$slug}) "
                "MERGE (p:Player {reader:'cody', campaign:$slug}) "
                "MERGE (p)-[r:PLAYS_IN]->(c) SET r.role = 'dm'",
                {"slug": SLUG}).consume()
        with pytest.raises(HTTPException) as raised:
            dm_only(_Req("cody"), "")
        assert raised.value.detail == WHY_DM_ONLY

    def test_the_open_deployment_is_untouched(self, monkeypatch):
        """No tokens, no accounts: one person at the machine, running their
        own game. The same pinning idiom `test_auth.py`'s `open_` fixture
        argues for."""
        from backend.api.routes.homebrew import dm_only

        monkeypatch.setattr(settings, "access_tokens", "")
        monkeypatch.setattr(auth, "_ACCOUNTS_EXIST", False)
        monkeypatch.setattr(auth, "_PRIMED", True)
        dm_only(_Req(""), "")  # must not raise

    def test_a_first_run_reader_gets_the_actionable_refusal(self, table):
        """Seated nowhere, owns nothing: `WHY_NO_TABLE` -- the message that
        tells THEM what to do -- not the caller's own reason, which was
        written for someone who already has a table."""
        from backend.api.routes.homebrew import WHY_NO_TABLE, dm_only

        with pytest.raises(HTTPException) as raised:
            dm_only(_Req("nobody-has-ever-seated-this-reader"), "",
                    "resetting a lab session is your DM's to do")
        assert raised.value.detail == WHY_NO_TABLE

    def test_a_seated_player_gets_the_callers_own_reason(self, table):
        """`ben` is seated as a PLAYER at `SLUG` and owns nothing, so
        `runs_a_table` still refuses them -- but they know what a table is,
        so the caller's own refusal is the actionable one, not `WHY_NO_TABLE`.
        This is `/lab/reset`'s exact shape, called directly so the test pins
        the gate rather than spending a real reset."""
        from backend.api.routes.homebrew import dm_only

        with pytest.raises(HTTPException) as raised:
            dm_only(_Req("ben"), "", "resetting a lab session is your DM's to do")
        assert raised.value.detail == "resetting a lab session is your DM's to do"


class TestTheDmsInstrumentsAreClosedToPlayers:
    def test_find_elements_is_refused(self, table):
        got = _as(PLAYER_TOKEN).post("/api/lab/find-elements", json={
            "body": "The dusk elf who serves the count",
            "subject": "the dusk elf", "campaign": SLUG})
        assert got.status_code == 403

    def test_find_elements_without_a_campaign_is_refused_too(self, table):
        got = _as(PLAYER_TOKEN).post("/api/lab/find-elements", json={
            "body": "The dusk elf who serves the count",
            "subject": "the dusk elf"})
        assert got.status_code == 403

    def test_a_player_cannot_reset_a_lab_session(self, table):
        """`memory.forget` for a guessed session id would erase the DM's
        persistent lab memory -- the one write hole the audit found."""
        got = _as(PLAYER_TOKEN).post(
            "/api/lab/reset", params={"session_id": "the-dms-session"})
        assert got.status_code == 403

    def test_the_dm_can_still_reset(self, table):
        got = _as(DM_TOKEN).post(
            "/api/lab/reset", params={"session_id": f"{PREFIX}-mine"})
        assert got.status_code == 200

    def test_the_reveal_audit_answers_the_dm_only(self, table):
        """`/revealed` returns the TRUE name beside every alias; it is the
        DM's audit of their own game. Players have /log and /cast."""
        _as(DM_TOKEN).post("/api/table/reveal", json={
            "campaign": SLUG, "target": STRAHD, "as_name": "the coachman"})
        got = _as(PLAYER_TOKEN).get(
            "/api/table/revealed", params={"campaign": SLUG})
        assert got.status_code == 403
        assert "Strahd" not in got.text
        assert _as(DM_TOKEN).get(
            "/api/table/revealed",
            params={"campaign": SLUG}).status_code == 200


class TestHomebrewIsTheOwnersDesk:
    def test_a_player_cannot_draft_about_the_dms_entities(self, table):
        got = _as(PLAYER_TOKEN).post("/api/homebrew/draft-expansion", json={
            "campaign": SLUG, "entity_id": f"{PREFIX}:anything"})
        assert got.status_code == 403

    def test_a_player_cannot_probe_names_with_a_dry_run(self, table):
        """plan-cluster echoes collisions against the campaign's existing
        entities and canon aliases -- "does the DM have an NPC named X"."""
        got = _as(PLAYER_TOKEN).post("/api/homebrew/plan-cluster", json={
            "campaign": SLUG, "kind": "npc", "title": "Rahadin", "body": "x"})
        assert got.status_code == 403

    def test_the_dry_run_does_not_claim_an_unowned_slug(self, table):
        """`guard` auto-claims; a PREVIEW must not. A typo'd slug previewed
        once must not become the previewer's table."""
        from backend.campaign import ownership

        unowned = f"{PREFIX}-unclaimed"
        with neo4j_session() as s:
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                  {"c": unowned}).consume()
            s.run("CREATE (:Campaign {slug:$c, campaign:$c, name:'U'})",
                  {"c": unowned}).consume()
        got = _as(DM_TOKEN).post("/api/homebrew/plan-cluster", json={
            "campaign": unowned, "kind": "npc", "title": "Someone", "body": "x"})
        assert got.status_code == 200, got.text
        with neo4j_session() as s:
            owner = s.execute_read(
                lambda tx: ownership.owner_of(tx, unowned))
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                  {"c": unowned}).consume()
        assert owner == "", "a dry run claimed the slug"

    def test_draft_expansion_does_not_claim_an_unowned_slug_either(self, table):
        """`draft-expansion`'s own docstring says it "stores nothing"; it was
        given `guard` anyway, which claims an unclaimed slug for whoever
        drafts against it once. Same shape as `plan-cluster` above, same
        fix: `may_touch`, never `guard`, for a route that spends or discloses
        without writing."""
        from backend.campaign import ownership

        unowned = f"{PREFIX}-unclaimed-draft"
        with neo4j_session() as s:
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                  {"c": unowned}).consume()
            s.run("CREATE (:Campaign {slug:$c, campaign:$c, name:'U'})",
                  {"c": unowned}).consume()
        got = _as(DM_TOKEN).post("/api/homebrew/draft-expansion", json={
            "campaign": unowned, "entity_id": f"{PREFIX}:nonexistent"})
        assert got.status_code == 404, got.text
        with neo4j_session() as s:
            owner = s.execute_read(
                lambda tx: ownership.owner_of(tx, unowned))
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                  {"c": unowned}).consume()
        assert owner == "", "a dry call claimed the slug"

    def test_a_player_sees_only_their_own_tables(self, table):
        other = f"{PREFIX}-other"
        with neo4j_session() as s:
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                  {"c": other}).consume()
            s.run("CREATE (:Campaign {slug:$c, campaign:$c, name:'O', "
                  "owner:'ana'})", {"c": other}).consume()
        found = _as(PLAYER_TOKEN).get("/api/homebrew/campaigns").json()
        slugs = [c["slug"] for c in found["campaigns"]]
        with neo4j_session() as s:
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                  {"c": other}).consume()
        assert SLUG in slugs, "a player's own table is theirs to see"
        assert other not in slugs, "somebody else's table leaked into the list"


class TestTheTableRecordIsShapedForTheSeat:
    def test_settings_drop_the_owner_and_the_premise(self, table):
        found = _as(PLAYER_TOKEN).get(
            "/api/table/settings", params={"campaign": SLUG}).json()
        assert found["slug"] == SLUG and found["name"] == "Gate"
        assert "owner" not in found, "the DM's login identity leaked"
        assert "premise" not in found, (
            "the premise is prose; prose goes through the grant door")

    def test_the_dm_keeps_owner_and_premise(self, table):
        found = _as(DM_TOKEN).get(
            "/api/table/settings", params={"campaign": SLUG}).json()
        assert found["owner"] == "ana" and "premise" in found

    def test_seats_show_a_player_the_local_part_only(self, table):
        with neo4j_session() as s:
            s.execute_write(lambda tx: roles.seat(
                tx, slug=SLUG, reader="kira@example.com", role=roles.PLAYER))
        got = _as(PLAYER_TOKEN).get(
            "/api/table/seats", params={"campaign": SLUG})
        assert "kira@example.com" not in got.text, "a teammate's email leaked"
        readers = [s["reader"] for s in got.json()["seats"]]
        assert "kira" in readers and "ben" in readers

    def test_the_dm_keeps_the_exact_reader_strings(self, table):
        """Unseating needs the exact string; truncating the DM's view would
        break their own settings screen."""
        with neo4j_session() as s:
            s.execute_write(lambda tx: roles.seat(
                tx, slug=SLUG, reader="kira@example.com", role=roles.PLAYER))
        readers = [s["reader"] for s in _as(DM_TOKEN).get(
            "/api/table/seats", params={"campaign": SLUG}).json()["seats"]]
        assert "kira@example.com" in readers

    def test_sessions_drop_the_dms_prep_signals(self, table):
        _as(DM_TOKEN).post("/api/table/session", json={"campaign": SLUG})
        rows = _as(PLAYER_TOKEN).get(
            "/api/table/sessions", params={"campaign": SLUG}).json()["sessions"]
        assert rows, "the session itself must still be listed"
        for row in rows:
            assert set(row) == {"id", "number", "title", "held_on", "open"}, (
                "planned/covered/status telegraph the DM's prep")

    def test_the_dm_keeps_the_counts(self, table):
        _as(DM_TOKEN).post("/api/table/session", json={"campaign": SLUG})
        rows = _as(DM_TOKEN).get(
            "/api/table/sessions", params={"campaign": SLUG}).json()["sessions"]
        assert "planned" in rows[0] and "covered" in rows[0]


class TestSittingsCountWithoutNaming:
    def _sitting(self) -> str:
        return _as(DM_TOKEN).post("/api/table/sitting", json={
            "campaign": SLUG, "on": "2026-09-14"}).json()["id"]

    def test_a_player_gets_counts_and_their_own_answer(self, table):
        sitting = self._sitting()
        _as(PLAYER_TOKEN).post("/api/table/sitting/answer", json={
            "campaign": SLUG, "sitting": sitting, "answer": "yes"})
        row = _as(PLAYER_TOKEN).get(
            "/api/table/sittings", params={"campaign": SLUG}).json()["sittings"][0]
        assert row["yes"] == 1 and row["no"] == 0 and row["maybe"] == 0
        assert row["mine"] == "yes"
        assert "who_said" not in row, "the roster leaked into a player payload"

    def test_the_dm_still_sees_who_said_what(self, table):
        sitting = self._sitting()
        _as(PLAYER_TOKEN).post("/api/table/sitting/answer", json={
            "campaign": SLUG, "sitting": sitting, "answer": "no"})
        row = _as(DM_TOKEN).get(
            "/api/table/sittings", params={"campaign": SLUG}).json()["sittings"][0]
        assert row["who_said"]["no"] == ["ben"] and row["no"] == 1


class TestPortraitsAreNotAnOracle:
    def _portray(self):
        with neo4j_session() as s:
            s.run(
                "MATCH (e:Entity {id:$e}) "
                "MERGE (a:Asset {id:$a}) "
                "ON CREATE SET a.origin = 'imagined', a.campaign = $slug, "
                "  a.media_type = 'image/png', a.sha256 = 'pytestgatesha' "
                "MERGE (e)-[r:PORTRAYED_BY]->(a) SET r.campaign = $slug",
                {"e": STRAHD, "a": f"{PREFIX}:asset-1", "slug": SLUG},
            ).consume()

    def test_an_unrevealed_entitys_portraits_are_not_listed(self, table):
        """The empty answer is identical to "nobody drew this", so the route
        stops being an existence oracle for the DM's prep."""
        self._portray()
        got = _as(PLAYER_TOKEN).get("/api/table/portraits", params={
            "entity_id": STRAHD, "campaign": SLUG})
        assert got.status_code == 200
        assert got.json()["portraits"] == []

    def test_a_reveal_opens_the_gallery(self, table):
        self._portray()
        _as(DM_TOKEN).post("/api/table/reveal", json={
            "campaign": SLUG, "target": STRAHD, "as_name": "the coachman"})
        found = _as(PLAYER_TOKEN).get("/api/table/portraits", params={
            "entity_id": STRAHD, "campaign": SLUG}).json()["portraits"]
        assert [p["id"] for p in found] == [f"{PREFIX}:asset-1"]

    def test_the_dm_sees_them_regardless(self, table):
        self._portray()
        found = _as(DM_TOKEN).get("/api/table/portraits", params={
            "entity_id": STRAHD, "campaign": SLUG}).json()["portraits"]
        assert len(found) == 1


class TestTheAtlasUsesTheAlias:
    def test_a_place_revealed_under_an_alias_maps_under_it(self, table):
        """Channel 7: MAPS_PLAYER returned `place.name` raw."""
        with neo4j_session() as s:
            s.run(
                "MATCH (c:Campaign {slug:$slug}) "
                "CREATE (p:Entity:LOCATION {id:$p, plane:'canon', "
                "  name:'Van Richtens Tower'}) "
                "CREATE (m:Map {id:$m, campaign:$slug, name:'tower map'}) "
                "CREATE (m)-[:MAP_OF]->(p)",
                {"slug": SLUG, "p": f"{PREFIX}:e-tower",
                 "m": f"{PREFIX}:map-1"}).consume()
        _as(DM_TOKEN).post("/api/table/reveal", json={
            "campaign": SLUG, "target": f"{PREFIX}:e-tower",
            "as_name": "the ruined tower"})
        got = _as(PLAYER_TOKEN).get(
            "/api/table/maps", params={"campaign": SLUG})
        rows = got.json()["maps"]
        # SELECTED BY ID, NOT BY POSITION -- `ORDER BY m.name` sorts the
        # answer, and a row picked by `rows[0]` only happens to be this map
        # because nothing else in this test's table sorts ahead of it.
        by_id = {r["id"]: r for r in rows}
        assert by_id[f"{PREFIX}:map-1"]["place"] == "the ruined tower"
        assert "Van Richten" not in got.text

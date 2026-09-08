"""The reads the player's rooms are built on."""

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.campaign import roles
from backend.core.database import neo4j_session
from backend.player import reader

SLUG = "test-rooms-table"

#: Every id this file's tests mint, so the teardown below can delete them by
#: name rather than by prefix. `tests/conftest.py` opens by describing what
#: prefix-based cleanup already cost this codebase once -- 573 orphaned nodes
#: from fixtures that swept by a hand-written prefix and got it wrong -- and a
#: bare `e-` prefix is exactly that mistake again: nothing scopes it to this
#: file or this campaign, so it reaches any `:Entity` in a database CI shares
#: with every other test. Tasks 2 and 3 reuse the `table` fixture and will
#: mint ids of their own (seated players, items); add those ids to this list
#: in the file that mints them rather than widening the query.
#:
#: The inventory tests below add "wheel-lock key", "the DM's notebook",
#: "saltmarrow" (an NPC holder), and the party entity itself -- `give()`
#: matches both item and holder by `id` against an existing `:Entity`, so
#: each has to be minted before a test can hand it anywhere, and each is an
#: `:Entity` the campaign-owned sweep below never reaches on its own.
MINTED_ENTITY_IDS = [
    "e-met", "e-unmet", "e-alias", "e-inv", "e-route",
    "wheel-lock key", "the DM's notebook", "saltmarrow", "kira",
    f"hb:{SLUG}:the-party",
]


@pytest.fixture
def table():
    """A disposable campaign. CI runs against a fresh database, so a test that
    assumes p13-home exists is a test that never runs."""
    with neo4j_session() as s:
        s.run("MERGE (c:Campaign {slug:$slug}) SET c.name = 'Rooms Test'", {"slug": SLUG})
    yield SLUG
    with neo4j_session() as s:
        # `t` ONLY CATCHES WHAT WAS REVEALED -- an entity created to prove it is
        # NOT in the cast (an unmet NPC, an unrevealed anything) is by
        # definition never reached by a REVEALED edge, so a teardown that only
        # follows that edge leaves it behind. Found the hard way: the first
        # run of `test_the_cast_is_only_what_was_revealed` left `e-unmet`
        # orphaned, and the second run then failed on a uniqueness
        # constraint -- a fixture that only cleans up on the happy path is not
        # a fixture that cleans up. `MINTED_ENTITY_IDS` closes that gap by
        # naming exactly what to delete, instead of a prefix wide enough to
        # reach nodes this file never created.
        #
        # `sess` IS SCOPED THROUGH `HAS_SESSION`, NOT LISTED BY ID. A session's
        # id embeds a number `sessions.open_session` assigns from what already
        # exists (`NEXT_NUMBER`), so this file cannot know it ahead of time the
        # way it can name a hand-picked entity id. Reaching it by campaign
        # relationship instead means it dies with the campaign even though the
        # id was never enumerable -- and it must die: `DETACH DELETE c` alone
        # removes the `HAS_SESSION` edge but leaves the `:Session` node
        # itself, so the next test's `MERGE (s:Session {id:$id})` in
        # `sessions.OPEN` would rematch that stale node -- carrying whatever
        # `closed_at` the previous test left on it -- instead of creating a
        # fresh one.
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "OPTIONAL MATCH (c)-[:REVEALED]->(t) "
            "OPTIONAL MATCH (p:Player {campaign:$slug}) "
            "OPTIONAL MATCH (c)-[:HAS_SESSION]->(sess:Session) "
            "OPTIONAL MATCH (orphan:Entity) WHERE orphan.id IN $ids "
            "DETACH DELETE c, t, p, sess, orphan",
            {"slug": SLUG, "ids": MINTED_ENTITY_IDS},
        )


@pytest.mark.neo4j
def test_the_cast_is_only_what_was_revealed(table):
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "CREATE (met:Entity {id:'e-met', name:'Captain Saltmarrow', kind:'npc'}) "
            "CREATE (unmet:Entity {id:'e-unmet', name:'The Mysterious Patron', kind:'npc'}) "
            "CREATE (c)-[:REVEALED {at_session:'s3'}]->(met)",
            {"slug": SLUG},
        )
        found = reader.cast_for(s, slug=SLUG, reader="somebody")
    names = [row["name"] for row in found]
    assert "Captain Saltmarrow" in names
    assert "The Mysterious Patron" not in names, "an unrevealed entity is not cast"


@pytest.mark.neo4j
def test_the_cast_uses_the_name_the_table_learned(table):
    # The alias mechanic made visible: if you met somebody under a false name,
    # that is the name you get.
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "CREATE (e:Entity {id:'e-alias', name:'Strahd von Zarovich', kind:'npc'}) "
            "CREATE (c)-[:REVEALED {as_name:'the coachman', at_session:'s1'}]->(e)",
            {"slug": SLUG},
        )
        found = reader.cast_for(s, slug=SLUG, reader="somebody")
    row = next(r for r in found if r["id"] == "e-alias")
    assert row["name"] == "the coachman"
    assert "Strahd" not in str(row), "the true name must not be in the payload at all"


@pytest.mark.neo4j
def test_the_cast_never_carries_the_invented_mark(table):
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "CREATE (e:Entity {id:'e-inv', name:'a benefactor', kind:'npc', invented:'name'}) "
            "CREATE (c)-[:REVEALED]->(e)",
            {"slug": SLUG},
        )
        found = reader.cast_for(s, slug=SLUG, reader="somebody")
    assert all("invented" not in r for r in found), (
        "reader.py:130 refuses this for entities; the cast must not reintroduce it"
    )


@pytest.mark.neo4j
def test_the_route_returns_the_cast(table):
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "CREATE (e:Entity {id:'e-route', name:'Enna', kind:'npc'}) "
            "CREATE (c)-[:REVEALED]->(e)",
            {"slug": SLUG},
        )
    got = TestClient(app).get(f"/api/table/cast?campaign={SLUG}")
    assert got.status_code == 200
    assert [r["name"] for r in got.json()["cast"]] == ["Enna"]


@pytest.mark.neo4j
def test_a_seated_player_may_move_a_party_held_item(table, monkeypatch):
    from backend.api import auth
    from backend.campaign import inventory

    with neo4j_session() as s:
        # An OWNED campaign, and the owner is not "kira" -- `guard` alone
        # would refuse her outright, same as any other non-owner, so what
        # gets her through has to be the party-holds door and nothing else.
        s.run("MATCH (c:Campaign {slug:$slug}) SET c.owner = 'the-dm'", {"slug": SLUG})
        # `give` matches its item and holder by `id` against an existing
        # `:Entity` -- it does not mint either -- so both have to exist
        # before the item can be handed anywhere: the item to be picked up,
        # and "kira" as the PC the route will hand it to.
        s.run("MERGE (:Entity:ITEM {id:'wheel-lock key', plane:'canon', "
              "name:'wheel-lock key'})")
        s.run("MERGE (:Entity:PC {id:'kira', plane:'campaign', "
              "campaign:$slug, name:'Kira'})", {"slug": SLUG})
        s.execute_write(lambda tx: roles.seat(tx, slug=SLUG, reader="kira", role=roles.PLAYER))
        s.execute_write(lambda tx: inventory.ensure_party(tx, slug=SLUG))
        s.execute_write(lambda tx: inventory.give(
            tx, slug=SLUG, item="wheel-lock key", holder=inventory.party_id(SLUG)))

    # The actor comes from the seat, never the body -- the /sitting/answer rule.
    monkeypatch.setattr(auth, "identify", lambda token: "kira" if token == "k" else "")
    monkeypatch.setattr(auth, "readers", lambda: {"x": "owner"})
    got = TestClient(app).post(
        "/api/table/inventory/give",
        headers={"Authorization": "Bearer k"},
        json={"campaign": SLUG, "item": "wheel-lock key", "holder": "kira"},
    )
    assert got.status_code == 200


@pytest.mark.neo4j
def test_a_player_may_not_move_an_item_the_party_does_not_hold(table, monkeypatch):
    from backend.api import auth
    from backend.campaign import inventory

    with neo4j_session() as s:
        s.run("MATCH (c:Campaign {slug:$slug}) SET c.owner = 'the-dm'", {"slug": SLUG})
        # The item and its holder both have to exist for `give` to plant the
        # holding this test is about a player NOT being allowed to move.
        s.run("MERGE (:Entity:ITEM {id:\"the DM's notebook\", plane:'canon', "
              "name:\"the DM's notebook\"})")
        s.run("MERGE (:Entity:NPC {id:'saltmarrow', plane:'canon', "
              "name:'Captain Saltmarrow'})")
        s.execute_write(lambda tx: roles.seat(tx, slug=SLUG, reader="kira", role=roles.PLAYER))
        s.execute_write(lambda tx: inventory.give(
            tx, slug=SLUG, item="the DM's notebook", holder="saltmarrow"))

    monkeypatch.setattr(auth, "identify", lambda token: "kira" if token == "k" else "")
    monkeypatch.setattr(auth, "readers", lambda: {"x": "owner"})
    got = TestClient(app).post(
        "/api/table/inventory/give",
        headers={"Authorization": "Bearer k"},
        json={"campaign": SLUG, "item": "the DM's notebook", "holder": "kira"},
    )
    assert got.status_code == 403


@pytest.mark.neo4j
def test_an_unseated_reader_may_not_move_anything(table, monkeypatch):
    from backend.api import auth
    from backend.campaign import inventory

    with neo4j_session() as s:
        s.run("MATCH (c:Campaign {slug:$slug}) SET c.owner = 'the-dm'", {"slug": SLUG})
        s.run("MERGE (:Entity:ITEM {id:'wheel-lock key', plane:'canon', "
              "name:'wheel-lock key'})")
        s.execute_write(lambda tx: inventory.ensure_party(tx, slug=SLUG))
        s.execute_write(lambda tx: inventory.give(
            tx, slug=SLUG, item="wheel-lock key", holder=inventory.party_id(SLUG)))

    monkeypatch.setattr(auth, "identify", lambda token: "stranger" if token == "s" else "")
    monkeypatch.setattr(auth, "readers", lambda: {"x": "owner"})
    got = TestClient(app).post(
        "/api/table/inventory/give",
        headers={"Authorization": "Bearer s"},
        json={"campaign": SLUG, "item": "wheel-lock key", "holder": "stranger"},
    )
    assert got.status_code == 403


@pytest.mark.neo4j
def test_a_player_may_not_move_an_item_the_party_no_longer_holds(table, monkeypatch):
    """`give` never deletes a closed `HOLDS` edge, only stamps it -- so
    `party_holds` has to ask what the party holds NOW, not EVER, or a player
    could still move something the party gave away sessions ago."""
    from backend.api import auth
    from backend.campaign import inventory

    with neo4j_session() as s:
        s.run("MATCH (c:Campaign {slug:$slug}) SET c.owner = 'the-dm'", {"slug": SLUG})
        s.run("MERGE (:Entity:ITEM {id:'wheel-lock key', plane:'canon', "
              "name:'wheel-lock key'})")
        s.run("MERGE (:Entity:NPC {id:'saltmarrow', plane:'canon', "
              "name:'Captain Saltmarrow'})")
        s.execute_write(lambda tx: roles.seat(tx, slug=SLUG, reader="kira", role=roles.PLAYER))
        s.execute_write(lambda tx: inventory.ensure_party(tx, slug=SLUG))
        s.execute_write(lambda tx: inventory.give(
            tx, slug=SLUG, item="wheel-lock key", holder=inventory.party_id(SLUG)))
        # The party HELD it, once -- this closes that holding by handing it
        # on to an NPC, leaving the old edge in the graph but no longer open.
        s.execute_write(lambda tx: inventory.give(
            tx, slug=SLUG, item="wheel-lock key", holder="saltmarrow"))

    monkeypatch.setattr(auth, "identify", lambda token: "kira" if token == "k" else "")
    monkeypatch.setattr(auth, "readers", lambda: {"x": "owner"})
    got = TestClient(app).post(
        "/api/table/inventory/give",
        headers={"Authorization": "Bearer k"},
        json={"campaign": SLUG, "item": "wheel-lock key", "holder": "kira"},
    )
    assert got.status_code == 403


@pytest.mark.neo4j
def test_a_new_session_is_open_and_closing_it_is_a_fact_the_dm_asserts(table):
    from backend.campaign import sessions as sess

    with neo4j_session() as s:
        made = s.execute_write(lambda tx: sess.open_session(
            tx, slug=SLUG, title="The Sea Battle"))
        sid = made["id"]
        rows = s.execute_read(lambda tx: sess.sessions(tx, slug=SLUG))
        assert [r["open"] for r in rows if r["id"] == sid] == [True]

        closed = s.execute_write(lambda tx: sess.close_session(tx, slug=SLUG, session=sid))
        assert closed == 1
        rows = s.execute_read(lambda tx: sess.sessions(tx, slug=SLUG))
        assert [r["open"] for r in rows if r["id"] == sid] == [False]


@pytest.mark.neo4j
def test_closing_a_session_twice_is_not_an_error(table):
    # A DM tapping the button twice must not see a failure.
    from backend.campaign import sessions as sess

    with neo4j_session() as s:
        made = s.execute_write(lambda tx: sess.open_session(tx, slug=SLUG, title="Twice"))
        s.execute_write(lambda tx: sess.close_session(tx, slug=SLUG, session=made["id"]))
        again = s.execute_write(lambda tx: sess.close_session(tx, slug=SLUG, session=made["id"]))
    assert again == 0

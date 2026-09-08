"""The reads the player's rooms are built on."""

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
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
MINTED_ENTITY_IDS = ["e-met", "e-unmet", "e-alias", "e-inv", "e-route"]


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
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "OPTIONAL MATCH (c)-[:REVEALED]->(t) "
            "OPTIONAL MATCH (p:Player {campaign:$slug}) "
            "OPTIONAL MATCH (orphan:Entity) WHERE orphan.id IN $ids "
            "DETACH DELETE c, t, p, orphan",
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

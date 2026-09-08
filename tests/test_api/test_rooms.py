"""The reads the player's rooms are built on."""

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.core.database import neo4j_session
from backend.player import reader

SLUG = "test-rooms-table"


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
        # a fixture that cleans up. Every id this file mints uses the `e-`
        # prefix, which is not a scheme any real entity in this graph uses
        # (`cos:...`, `hb:<slug>:...`), so sweeping it is safe on the disposable
        # test instance `tests/conftest.py` already insists on.
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "OPTIONAL MATCH (c)-[:REVEALED]->(t) "
            "OPTIONAL MATCH (p:Player {campaign:$slug}) "
            "OPTIONAL MATCH (orphan:Entity) WHERE orphan.id STARTS WITH 'e-' "
            "DETACH DELETE c, t, p, orphan",
            {"slug": SLUG},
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

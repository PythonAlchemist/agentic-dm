"""Who is carrying what, and who was carrying it before.

The interesting assertions are about TIME. A holding that ends is closed, never
deleted -- that the party carried the Sunsword for six sessions is true whether
or not they still do.
"""

import pytest

from backend.campaign import inventory
from backend.core.database import neo4j_session
from backend.player import reader as visibility

PREFIX = "pytest-inv2"
SLUG = f"{PREFIX}-camp"
SWORD = f"{PREFIX}:sunsword"
ISMARK = f"{PREFIX}:ismark"
IREENA = f"{PREFIX}:ireena"


@pytest.fixture
def graph():
    with neo4j_session() as session:
        def clean(s):
            s.run("MATCH (n) WHERE n.campaign = $c DETACH DELETE n",
                  {"c": SLUG}).consume()
            s.run("MATCH (n) WHERE n.id STARTS WITH $p DETACH DELETE n",
                  {"p": PREFIX}).consume()

        clean(session)
        session.run(
            "CREATE (:Campaign {slug:$slug, name:'Inv', campaign:$slug}) "
            "CREATE (:Entity:ITEM {id:$s, plane:'canon', name:'Sunsword'}) "
            "CREATE (:Entity:NPC {id:$i, plane:'canon', name:'Ismark'}) "
            "CREATE (:Entity:NPC {id:$r, plane:'canon', name:'Ireena'})",
            {"slug": SLUG, "s": SWORD, "i": ISMARK, "r": IREENA},
        ).consume()
        yield session
        clean(session)


def _give(graph, holder, at=""):
    return graph.execute_write(lambda tx: inventory.give(
        tx, slug=SLUG, item=SWORD, holder=holder, at_session=at))


class TestHolding:
    def test_giving_records_a_holder(self, graph):
        _give(graph, ISMARK)
        held = graph.execute_read(lambda tx: inventory.held_by(
            tx, slug=SLUG, holder=ISMARK))
        assert [h["name"] for h in held] == ["Sunsword"]

    def test_canon_is_not_touched(self, graph):
        """The Sunsword is the book's; who carries it is this table's."""
        _give(graph, ISMARK)
        row = graph.run(
            "MATCH (e:Entity {id:$s}) RETURN e.plane AS plane, e.campaign AS c",
            {"s": SWORD}).single()
        assert row["plane"] == "canon" and row["c"] is None

    def test_an_item_that_is_not_there_is_refused(self, graph):
        with pytest.raises(ValueError):
            graph.execute_write(lambda tx: inventory.give(
                tx, slug=SLUG, item=f"{PREFIX}:nothing", holder=ISMARK))


class TestHandingOver:
    def test_the_previous_holder_is_closed(self, graph):
        _give(graph, ISMARK, at="1")
        found = _give(graph, IREENA, at="4")
        assert found["took_from"] == 1

    def test_only_one_holder_is_open(self, graph):
        """An item with two open holders is not a state a DM can see and fix;
        the graph would just answer "who has it" twice."""
        _give(graph, ISMARK, at="1")
        _give(graph, IREENA, at="4")
        open_now = graph.run(
            "MATCH ()-[h:HOLDS {campaign:$c}]->(:Entity {id:$s}) "
            "WHERE h.until_session IS NULL RETURN count(h) AS n",
            {"c": SLUG, "s": SWORD}).single()["n"]
        assert open_now == 1

    def test_the_old_holder_stops_carrying_it(self, graph):
        _give(graph, ISMARK, at="1")
        _give(graph, IREENA, at="4")
        assert graph.execute_read(lambda tx: inventory.held_by(
            tx, slug=SLUG, holder=ISMARK)) == []

    def test_dropping_closes_rather_than_deletes(self, graph):
        _give(graph, ISMARK, at="1")
        assert graph.execute_write(lambda tx: inventory.drop(
            tx, slug=SLUG, item=SWORD, holder=ISMARK, at_session="2")) == 1
        edges = graph.run(
            "MATCH ()-[h:HOLDS]->(:Entity {id:$s}) RETURN count(h) AS n",
            {"s": SWORD}).single()["n"]
        assert edges == 1


class TestHistory:
    def test_every_hand_it_passed_through(self, graph):
        """The reason time is a property rather than a second graph."""
        _give(graph, ISMARK, at="1")
        _give(graph, IREENA, at="4")
        found = graph.execute_read(lambda tx: inventory.provenance(
            tx, slug=SLUG, item=SWORD))
        assert [f["holder"] for f in found] == ["Ismark", "Ireena"]
        assert found[0]["until_session"] == "4"

    def test_an_unknown_session_is_recorded_as_unknown(self, graph):
        """A DM writing history from memory does not always know which
        session, and inventing one is worse than leaving it out."""
        _give(graph, ISMARK)
        found = graph.execute_read(lambda tx: inventory.provenance(
            tx, slug=SLUG, item=SWORD))
        assert found[0]["since_session"] is None


class TestTheParty:
    """The party is an entity, so "the party has it" is not a special case."""

    def test_it_is_minted_on_demand(self, graph):
        _give(graph, inventory.party_id(SLUG))
        row = graph.run(
            "MATCH (p:Entity {id:$id}) RETURN p.name AS name, p.plane AS plane, "
            "labels(p) AS labels", {"id": inventory.party_id(SLUG)}).single()
        assert row["name"] == "The party" and row["plane"] == "campaign"
        assert "FACTION" in row["labels"]

    def test_a_typo_in_a_slug_does_not_conjure_a_party(self, graph):
        with pytest.raises(ValueError):
            graph.execute_write(lambda tx: inventory.ensure_party(
                tx, slug=f"{PREFIX}-typo"))

    def test_the_ledger_reads_by_holder(self, graph):
        _give(graph, inventory.party_id(SLUG))
        found = graph.execute_read(lambda tx: inventory.ledger(tx, slug=SLUG))
        assert [(f["holder"], f["name"]) for f in found] == [
            ("The party", "Sunsword")]


class TestClosingWithoutADate:
    """The case that was broken, and could not be seen from any single read.

    Setting a Cypher property to NULL removes it, so closing an undated holding
    with a NULL stamp left `until_session IS NULL` true and closed nothing. The
    item stayed open under both holders and the graph answered "who has it"
    twice, with both rows looking like facts.
    """

    def test_an_undated_handover_still_closes_the_old_holder(self, graph):
        _give(graph, ISMARK)
        _give(graph, IREENA)
        open_now = graph.run(
            "MATCH ()-[h:HOLDS {campaign:$c}]->(:Entity {id:$s}) "
            "WHERE h.until_session IS NULL RETURN count(h) AS n",
            {"c": SLUG, "s": SWORD}).single()["n"]
        assert open_now == 1

    def test_an_undated_drop_still_closes_it(self, graph):
        _give(graph, ISMARK)
        graph.execute_write(lambda tx: inventory.drop(
            tx, slug=SLUG, item=SWORD, holder=ISMARK))
        assert graph.execute_read(lambda tx: inventory.held_by(
            tx, slug=SLUG, holder=ISMARK)) == []

    def test_an_unknown_end_is_recorded_as_unknown_not_as_open(self, graph):
        _give(graph, ISMARK)
        _give(graph, IREENA)
        found = graph.execute_read(lambda tx: inventory.provenance(
            tx, slug=SLUG, item=SWORD))
        closed = [f for f in found if f["holder"] == "Ismark"][0]
        assert closed["until_session"] == ""


class TestPlayerVisibleHistory:
    """`provenance_player` is `provenance`'s player-safe twin -- see the
    ruling on `PROVENANCE_PLAYER`.

    THE ITEM IS REVEALED IN THE HOLDER TESTS BELOW ON PURPOSE. There are two
    gates now, and a holder test run against an item the table has no claim
    on would return `[]` whatever the holder gate did -- passing for the
    wrong reason, and going green the day the holder gate was deleted.
    """

    def _reveal(self, graph, entity_id):
        graph.run("MATCH (c:Campaign {slug:$s}), (e:Entity {id:$e}) "
                  "MERGE (c)-[:REVEALED]->(e)", {"s": SLUG, "e": entity_id}).consume()

    def test_an_unrevealed_holder_is_withheld(self, graph):
        self._reveal(graph, SWORD)
        _give(graph, ISMARK, at="1")
        _give(graph, IREENA, at="4")
        found = graph.execute_read(lambda tx: inventory.provenance_player(
            tx, slug=SLUG, item=SWORD))
        assert found == []

    def test_a_revealed_holder_survives(self, graph):
        self._reveal(graph, SWORD)
        self._reveal(graph, ISMARK)
        _give(graph, ISMARK, at="1")
        _give(graph, IREENA, at="4")
        found = graph.execute_read(lambda tx: inventory.provenance_player(
            tx, slug=SLUG, item=SWORD))
        assert [f["holder"] for f in found] == ["Ismark"]

    def test_an_item_the_table_has_no_claim_on_has_no_history(self, graph):
        """The item gate, with the holder gate deliberately satisfied: Ismark
        is revealed, so only the item's own absence from this table's reach
        can be what empties this."""
        self._reveal(graph, ISMARK)
        _give(graph, ISMARK, at="1")
        found = graph.execute_read(lambda tx: inventory.provenance_player(
            tx, slug=SLUG, item=SWORD))
        assert found == []

    def test_a_closed_party_holding_still_opens_the_item(self, graph):
        """"We had it once" is the question provenance exists to answer."""
        self._reveal(graph, ISMARK)
        _give(graph, inventory.party_id(SLUG), at="1")
        _give(graph, ISMARK, at="4")
        found = graph.execute_read(lambda tx: inventory.provenance_player(
            tx, slug=SLUG, item=SWORD))
        assert [f["holder"] for f in found] == ["The party", "Ismark"]

    def test_the_party_needs_no_reveal(self, graph):
        """The party is never itself a secret."""
        _give(graph, ISMARK, at="1")
        _give(graph, inventory.party_id(SLUG), at="4")
        found = graph.execute_read(lambda tx: inventory.provenance_player(
            tx, slug=SLUG, item=SWORD))
        assert [f["holder"] for f in found] == ["The party"]

    def test_a_dm_read_is_unaffected(self, graph):
        """`provenance` -- the DM's -- takes no reveal into account at all."""
        _give(graph, ISMARK, at="1")
        _give(graph, IREENA, at="4")
        found = graph.execute_read(lambda tx: inventory.provenance(
            tx, slug=SLUG, item=SWORD))
        assert [f["holder"] for f in found] == ["Ismark", "Ireena"]


class TestPocketsHonourTheAlias:
    PREFIX = "pytest-invalias"
    SLUG = f"{PREFIX}-camp"
    AMULET = f"{PREFIX}:e-amulet"
    HOLDER = f"{PREFIX}:e-holder"

    @pytest.fixture
    def pockets(self):
        with neo4j_session() as session:
            def clean(s):
                s.run("MATCH (n) WHERE n.campaign = $c DETACH DELETE n",
                      {"c": self.SLUG}).consume()
                s.run("MATCH (n) WHERE n.id STARTS WITH $p DETACH DELETE n",
                      {"p": self.PREFIX}).consume()
                s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                      {"c": self.SLUG}).consume()

            clean(session)
            session.run(
                "CREATE (:Campaign {slug:$slug, campaign:$slug, name:'P'}) "
                "CREATE (:Entity:ITEM {id:$item, plane:'canon', "
                "  name:'Holy Symbol of Ravenkind'}) "
                "CREATE (:Entity:NPC {id:$npc, plane:'canon', name:'Rahadin'})",
                {"slug": self.SLUG, "item": self.AMULET, "npc": self.HOLDER},
            ).consume()
            yield session
            clean(session)

    def test_the_party_ledger_shows_the_name_the_table_learned(self, pockets):
        """Channel 9: PARTY_LEDGER returned `item.name` raw."""
        pockets.execute_write(lambda tx: visibility.reveal(
            tx, slug=self.SLUG, target=self.AMULET,
            as_name="a strange amulet"))
        pockets.execute_write(lambda tx: inventory.give(
            tx, slug=self.SLUG, item=self.AMULET,
            holder=inventory.party_id(self.SLUG)))
        rows = pockets.execute_read(lambda tx: inventory.party_ledger(
            tx, slug=self.SLUG))
        assert rows and rows[0]["name"] == "a strange amulet"
        assert "Ravenkind" not in str(rows)

    def test_provenance_names_holders_as_the_table_met_them(self, pockets):
        """Channel 8: PROVENANCE_PLAYER returned `holder.name` raw."""
        pockets.execute_write(lambda tx: visibility.reveal(
            tx, slug=self.SLUG, target=self.HOLDER, as_name="The Dusk Elf"))
        pockets.execute_write(lambda tx: inventory.give(
            tx, slug=self.SLUG, item=self.AMULET, holder=self.HOLDER,
            at_session="s2"))
        pockets.execute_write(lambda tx: inventory.give(
            tx, slug=self.SLUG, item=self.AMULET,
            holder=inventory.party_id(self.SLUG), at_session="s4"))
        rows = pockets.execute_read(lambda tx: inventory.provenance_player(
            tx, slug=self.SLUG, item=self.AMULET))
        holders = {r["holder"] for r in rows}
        assert "The Dusk Elf" in holders
        assert "Rahadin" not in str(rows)

"""Who sits at a table, and in which chair.

The gate knows WHO a request is from and `ownership` knows whether the table is
theirs -- one bit, yours or not yours. The roadmap needs two chairs at the same
table: a DM who sees everything, and a player who must not.
"""

import pytest

from backend.campaign import roles
from backend.campaign.ownership import claim
from backend.core.database import neo4j_session

PREFIX = "pytest-roles"
SLUG = f"{PREFIX}-camp"


@pytest.fixture
def table():
    with neo4j_session() as session:
        def clean(s):
            s.run("MATCH (p:Player {campaign:$c}) DETACH DELETE p", {"c": SLUG}).consume()
            s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c", {"c": SLUG}).consume()

        clean(session)
        session.run(
            "CREATE (:Campaign {slug:$c, name:'Roles', plane:'campaign'})",
            {"c": SLUG},
        ).consume()
        yield session
        clean(session)


def _seat(session, reader, role):
    return session.execute_write(
        lambda tx: roles.seat(tx, slug=SLUG, reader=reader, role=role))


def _role(session, reader):
    return session.execute_read(
        lambda tx: roles.role_of(tx, slug=SLUG, reader=reader))


class TestASeatIsAnEdge:
    """One person runs one table and plays at another, so the role cannot live
    on the person."""

    def test_a_seated_player_has_that_role(self, table):
        _seat(table, "bob", roles.PLAYER)
        assert _role(table, "bob") == roles.PLAYER

    def test_a_seated_dm_has_that_role(self, table):
        _seat(table, "ana", roles.DM)
        assert _role(table, "ana") == roles.DM

    def test_seating_twice_moves_the_chair_rather_than_adding_one(self, table):
        _seat(table, "bob", roles.PLAYER)
        _seat(table, "bob", roles.DM)
        assert _role(table, "bob") == roles.DM
        assert len(table.execute_read(lambda tx: roles.seated(tx, slug=SLUG))) == 1

    def test_a_chair_that_does_not_exist_is_refused(self, table):
        with pytest.raises(ValueError):
            _seat(table, "bob", "spectator")

    def test_a_seat_needs_somebody_in_it(self, table):
        with pytest.raises(ValueError):
            _seat(table, "", roles.PLAYER)


class TestDefaultDeny:
    def test_an_unseated_reader_has_no_role(self, table):
        assert _role(table, "stranger") == ""

    def test_an_unidentified_reader_has_no_role(self, table):
        """On an open deployment there is nobody to check, and this will not
        invent an identity to check."""
        assert _role(table, "") == ""

    def test_a_campaign_that_does_not_exist_gives_no_role(self, table):
        role = table.execute_read(
            lambda tx: roles.role_of(tx, slug=f"{PREFIX}-nowhere", reader="ana"))
        assert role == ""

    def test_seating_cannot_conjure_a_campaign(self, table):
        """A typo in a slug must not create a table with one player in it."""
        table.execute_write(
            lambda tx: roles.seat(tx, slug=f"{PREFIX}-typo", reader="ana",
                                  role=roles.DM))
        n = table.run("MATCH (c:Campaign {slug:$c}) RETURN count(c) AS n",
                      {"c": f"{PREFIX}-typo"}).single()["n"]
        assert n == 0


class TestTheOwnerIsTheDM:
    """`ownership.claim` records whoever first writes to a table. Requiring
    them to then grant themselves a chair would be a rule whose only effect is
    locking a DM out of their own game."""

    def test_the_owner_needs_no_seat(self, table):
        table.execute_write(lambda tx: claim(tx, SLUG, "ana"))
        assert _role(table, "ana") == roles.DM

    def test_but_the_owner_can_still_be_seated_as_something_else(self, table):
        """A DM handing their table over should not be fought by a default."""
        table.execute_write(lambda tx: claim(tx, SLUG, "ana"))
        _seat(table, "ana", roles.PLAYER)
        assert _role(table, "ana") == roles.PLAYER

    def test_ownership_does_not_leak_to_anybody_else(self, table):
        table.execute_write(lambda tx: claim(tx, SLUG, "ana"))
        assert _role(table, "bob") == ""


class TestTakingTheChairAway:
    def test_unseat_removes_the_role(self, table):
        _seat(table, "bob", roles.PLAYER)
        assert table.execute_write(
            lambda tx: roles.unseat(tx, slug=SLUG, reader="bob")) == 1
        assert _role(table, "bob") == ""

    def test_unseating_nobody_is_not_an_error(self, table):
        assert table.execute_write(
            lambda tx: roles.unseat(tx, slug=SLUG, reader="ghost")) == 0

    def test_the_roster_lists_everyone(self, table):
        _seat(table, "ana", roles.DM)
        _seat(table, "bob", roles.PLAYER)
        found = table.execute_read(lambda tx: roles.seated(tx, slug=SLUG))
        assert [(r["reader"], r["role"]) for r in found] == [
            ("ana", roles.DM), ("bob", roles.PLAYER)]


class TestRunsATable:
    """The question a campaign-less surface asks: is this reader a DM at all."""

    PREFIX = "pytest-runsatable"
    SLUG = f"{PREFIX}-camp"
    UNOWNED = f"{PREFIX}-unowned"

    @pytest.fixture
    def graph(self):
        with neo4j_session() as session:
            def clean(s):
                for slug in (self.SLUG, self.UNOWNED):
                    s.run("MATCH (n) WHERE n.campaign = $c DETACH DELETE n",
                          {"c": slug}).consume()
                    s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                          {"c": slug}).consume()

            clean(session)
            session.run(
                # One owned table, and one whose owner is the EMPTY STRING --
                # the shape `ownership.owner_of` coalesces to, and the one an
                # anonymous reader must not be allowed to "own".
                "CREATE (:Campaign {slug:$slug, campaign:$slug, owner:'ana'}) "
                "CREATE (:Campaign {slug:$un, campaign:$un, owner:''})",
                {"slug": self.SLUG, "un": self.UNOWNED}).consume()
            session.execute_write(lambda tx: roles.seat(
                tx, slug=self.SLUG, reader="ben", role=roles.PLAYER))
            session.execute_write(lambda tx: roles.seat(
                tx, slug=self.SLUG, reader="cody", role=roles.DM))
            yield session
            clean(session)

    def test_an_owner_runs_a_table(self, graph):
        assert roles.runs_a_table(graph, reader="ana") is True

    def test_a_seated_dm_runs_a_table_without_owning_one(self, graph):
        assert roles.runs_a_table(graph, reader="cody") is True

    def test_a_seated_player_runs_nothing(self, graph):
        assert roles.runs_a_table(graph, reader="ben") is False

    def test_a_stranger_runs_nothing(self, graph):
        assert roles.runs_a_table(graph, reader="nobody-here") is False

    def test_an_empty_reader_runs_nothing(self, graph):
        """`''` is what `reader_of` returns on the open deployment, and a
        campaign's `owner` can BE `''` -- the two must never match."""
        assert roles.runs_a_table(graph, reader="") is False

    def test_the_query_itself_refuses_the_empty_reader(self, graph):
        """Belt AND braces: even a caller that skips the Python guard must not
        match the empty-owner campaign, NOR an empty-reader seat -- a
        `:Player {reader:''}` node is not something `seat()` can create today,
        but the query must not rely on that staying true."""
        graph.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "MERGE (p:Player {reader:'', campaign:$slug}) "
            "MERGE (p)-[r:PLAYS_IN]->(c) SET r.role = 'dm'",
            {"slug": self.SLUG}).consume()
        row = graph.run(roles.RUNS_A_TABLE, {"reader": ""}).single()
        assert bool(row["runs"]) is False


class TestTablesFor:
    """Moved here from `homebrew.py`'s `MY_TABLES`, which asked this only of
    `/campaigns`. `/table/log`'s membership gate now asks the same question
    of one slug, so this is the shared answer both rely on."""

    PREFIX = "pytest-tablesfor"
    SLUG = f"{PREFIX}-camp"
    OTHER = f"{PREFIX}-other"

    @pytest.fixture
    def graph(self):
        with neo4j_session() as session:
            def clean(s):
                for slug in (self.SLUG, self.OTHER):
                    s.run("MATCH (n) WHERE n.campaign = $c DETACH DELETE n",
                          {"c": slug}).consume()
                    s.run("MATCH (c:Campaign {slug:$c}) DETACH DELETE c",
                          {"c": slug}).consume()

            clean(session)
            session.run(
                "CREATE (:Campaign {slug:$slug, campaign:$slug, owner:'ana'}) "
                "CREATE (:Campaign {slug:$other, campaign:$other, owner:''})",
                {"slug": self.SLUG, "other": self.OTHER}).consume()
            session.execute_write(lambda tx: roles.seat(
                tx, slug=self.SLUG, reader="ben", role=roles.PLAYER))
            yield session
            clean(session)

    def test_the_owner_is_a_member(self, graph):
        assert self.SLUG in roles.tables_for(graph, reader="ana")

    def test_a_seated_player_is_a_member(self, graph):
        assert self.SLUG in roles.tables_for(graph, reader="ben")

    def test_a_stranger_belongs_nowhere(self, graph):
        assert roles.tables_for(graph, reader="nobody-here") == frozenset()

    def test_neither_table_leaks_into_the_other(self, graph):
        assert roles.tables_for(graph, reader="ben") == {self.SLUG}

    def test_an_empty_reader_gets_nothing_even_against_an_unowned_slug(self, graph):
        """`c.owner = ''` on `OTHER` must never match an anonymous reader --
        the same invariant `RUNS_A_TABLE`'s empty-reader guard protects."""
        assert roles.tables_for(graph, reader="") == frozenset()

    def test_the_query_itself_refuses_the_empty_reader(self, graph):
        """Belt AND braces, the same argument `TestRunsATable` makes: even a
        caller that skips the Python guard must not match an empty-reader
        seat, whether or not `seat()` can create one today."""
        graph.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "MERGE (p:Player {reader:'', campaign:$slug}) "
            "MERGE (p)-[r:PLAYS_IN]->(c) SET r.role = 'dm'",
            {"slug": self.SLUG}).consume()
        row = graph.run(roles.TABLES_FOR, {"reader": ""}).single()
        assert list(row["slugs"]) == []

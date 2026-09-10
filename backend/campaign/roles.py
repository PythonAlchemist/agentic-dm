"""Who sits at a table, and in which chair.

THE GATE KNOWS WHO, AND NOTHING KNEW WHAT THEY MAY DO. `auth.identify` returns
a reader's name and `ReaderGate` puts it on the request; `ownership.py` uses it
to stop one reader writing to another's campaign. That is one bit -- yours or
not yours -- and this module answers a second one: whose CHAIR is this.

NO CO-DM. There is one DM per table, and it is whoever owns it. A chair
(`:Player`) is a PLAYER'S chair and nothing else -- `ROLES` admits only
`PLAYER`, so `seat()` cannot grant anyone a `dm` role by construction. This
is a ruling, not an oversight: a seated-`dm` notion of "who runs this table"
used to live beside `ownership.may_write`'s "is this your table", and the two
disagreed -- a non-owner seated as `dm` was refused ordinary DM writes
(`ownership.may_write` didn't know their chair) but COULD write another
player's vitals (`_may_write_vitals` asked `role_of`, which did). Removing
the seated-`dm` branch, rather than patching the one gate that used it, is
what stops the next new power from picking the weaker notion again.

A SEAT IS AN EDGE, NOT A PROPERTY. One person runs one table and plays at
another, so `role` cannot live on a `:Player` node; it lives on the edge that
joins them to a campaign. That is the same reason `HOLDS` will carry its
campaign rather than the item carrying an owner.

`:Player` IS APPARATUS. It is not a claim about the world -- it is a seat -- so
it carries no `plane`, for the reason `schema.APPARATUS_LABELS` records. It is
NOT the character they play: that is an `:Entity:PC` in the campaign plane, and
a person is not their character.

DEFAULT DENY, WITH ONE EXCEPTION THAT IS NOT A HOLE. A reader with no seat gets
no role. The exception is the campaign's OWNER, who is its DM by construction --
`ownership.claim` records whoever first writes to a table, and requiring them to
then grant themselves a chair would be a rule whose only effect is locking
people out of their own game. `DM` survives as a constant for exactly this: it
is `role_of`'s return value for an owner, and `player.audience` compares
against it. It is not, any longer, a value a seat can hold.
"""

from __future__ import annotations

DM = "dm"
PLAYER = "player"
ROLES = frozenset({PLAYER})

SEAT = """
MATCH (c:Campaign {slug:$slug})
MERGE (p:Player {reader:$reader, campaign:$slug})
MERGE (p)-[r:PLAYS_IN]->(c)
SET r.role = $role, p.campaign = $slug
RETURN r.role AS role
"""

ROLE_OF = """
MATCH (c:Campaign {slug:$slug})
OPTIONAL MATCH (p:Player {reader:$reader, campaign:$slug})-[r:PLAYS_IN]->(c)
RETURN coalesce(r.role, '') AS role, coalesce(c.owner, '') AS owner
"""

SEATED = """
MATCH (p:Player {campaign:$slug})-[r:PLAYS_IN]->(:Campaign {slug:$slug})
RETURN p.reader AS reader, r.role AS role ORDER BY p.reader
"""

UNSEAT = """
MATCH (p:Player {reader:$reader, campaign:$slug})
DETACH DELETE p RETURN count(p) AS n
"""


def seat(tx, *, slug: str, reader: str, role: str) -> str:
    """Give this reader a chair at this table.

    MERGEd on `(reader, campaign)`, so seating somebody twice moves their chair
    rather than giving them two. A `MATCH` on the campaign, never a `MERGE`: a
    typo in a slug must not conjure a table with one player in it, which is the
    ruling `ownership.claim` already makes for the same reason.
    """
    if role not in ROLES:
        raise ValueError(f"{role!r} is not a chair at this table: {sorted(ROLES)}")
    if not reader:
        raise ValueError("a seat needs somebody to sit in it")
    row = tx.run(SEAT, {"slug": slug, "reader": reader, "role": role}).single()
    return (row["role"] if row else "") or ""


def role_of(tx, *, slug: str, reader: str) -> str:
    """This reader's chair, or `""`. `DM` only for the OWNER's unseated
    default -- never for a seat, no matter what the seat's row says.

    THE OWNER IS THE DM WITHOUT BEING SEATED. `ownership.claim` records whoever
    first writes to a table; making them then grant themselves a role would be
    a rule whose only effect is locking a DM out of their own game.

    A SEAT, WHEN THERE IS ONE, IS CHECKED FIRST -- so a DM who has explicitly
    seated themselves as a `PLAYER` (handing the table over, or just wanting
    the player's view) is honoured as one, same as before this ruling. What
    changed is what a seat's STORED VALUE is trusted to mean: it is never
    trusted to say `DM`. `seat()` can no longer write a `dm` row (`ROLES`
    admits only `PLAYER`), but a row written before that ruling can still be
    sitting in the graph, and code does not get to assume the data it once
    wrote has been cleaned up behind it. So any seat at all -- `dm`-shaped
    legacy row included -- reads as `PLAYER`, never as whatever string
    happens to be stored. Only a READER WITH NO SEAT falls through to the
    owner check, which is the only remaining path to `DM`. That is
    fail-closed on purpose: the two notions of "DM" measurably disagreed, and
    a stored `dm` is the one that must lose.

    AN UNIDENTIFIED READER GETS NO ROLE, not the DM's. On an open deployment
    -- `ACCESS_TOKENS` unset, the documented local case -- there is nobody to
    check, and callers decide what that means; `role_of` will not decide it for
    them by inventing an identity.
    """
    if not reader:
        return ""
    row = tx.run(ROLE_OF, {"slug": slug, "reader": reader}).single()
    if row is None:
        return ""
    if row["role"]:
        return PLAYER
    return DM if row["owner"] and row["owner"] == reader else ""


RUNS_A_TABLE = """
RETURN $reader <> '' AND EXISTS {
  MATCH (c:Campaign) WHERE c.owner = $reader
} AS runs
"""


TABLES_FOR = """
MATCH (c:Campaign)
WHERE $reader <> '' AND (
  c.owner = $reader
  OR EXISTS { MATCH (:Player {reader:$reader})-[:PLAYS_IN]->(c) }
)
RETURN collect(c.slug) AS slugs
"""


def tables_for(tx, *, reader: str) -> frozenset[str]:
    """Every table this reader has a claim on: owns, or holds a seat at.

    MOVED HERE FROM `homebrew.py`, where it was `MY_TABLES` and answered only
    `/campaigns`'s "which of these are mine" -- `/log`'s membership question
    ("does this reader belong at THIS table") is the same predicate asked of
    one slug instead of all of them, so this is reused rather than a second
    query making the same argument.

    THE GUARD IS IN THE QUERY, NOT JUST THE CALLER, the same belt-and-braces
    reasoning `RUNS_A_TABLE` earns with
    `test_the_query_itself_refuses_the_empty_reader`: an empty reader must
    match nothing on either branch even if a caller forgets to check first.
    `MY_TABLES` relied on a Python `if reader:` at its one call site instead --
    fine while that stayed the only caller, not once a second one relies on
    the query being safe by itself.

    THE SEAT BRANCH WALKS THE EDGE, not a `Player` node's `campaign`
    property, matching it instead would trust a field `SEAT` happens to set
    alongside the edge rather than the edge `PLAYS_IN` itself records. This
    branch does not care what ROLE the edge carries -- any seat, including a
    `dm`-shaped legacy row, is membership at this table. It is `role_of`
    that decides what a seat is WORTH, not this function, which only asks
    whether the reader belongs here at all.
    """
    if not reader:
        return frozenset()
    row = tx.run(TABLES_FOR, {"reader": reader}).single()
    return frozenset(row["slugs"]) if row else frozenset()


def runs_a_table(tx, *, reader: str) -> bool:
    """Whether this reader runs SOME table: owns a campaign. Nothing else --
    there is no seat that makes this true, because there is no `dm` chair to
    sit in.

    THE QUESTION A CAMPAIGN-LESS SURFACE ASKS. `homebrew.dm_only` gates lab
    routes whose `campaign` is legitimately optional -- book-only canon mode
    -- so "are you the DM of this table" has no table to be asked about. The
    honest substitute is "are you a DM at all on this deployment", and under
    the no-co-DM ruling that is exactly "do you own one" -- ownership is the
    only source of the `DM` role now, so this needed no seat branch to begin
    with once that ruling landed. It used to have one (`EXISTS { MATCH
    (:Player)-[r:PLAYS_IN]->(:Campaign) WHERE r.role = 'dm' }`), which is
    what let a non-owner seated as `dm` treat themselves as running a table
    they did not own -- the same disagreement `role_of` closes.

    AN EMPTY READER RUNS NOTHING, in Python AND in the query. `''` is what
    `auth.reader_of` returns when nobody was identified, and a campaign's
    `owner` is coalesced to `''` by `ownership.owner_of` -- without the guard
    an anonymous caller would "own" every unclaimed table. The leading
    `$reader <> ''` gates the whole `EXISTS`, so the query stays safe even
    for a caller that skips this function.
    """
    if not reader:
        return False
    row = tx.run(RUNS_A_TABLE, {"reader": reader}).single()
    return bool(row and row["runs"])


def seated(tx, *, slug: str) -> list[dict]:
    """Everyone with a chair, for the settings screen."""
    return [dict(r) for r in tx.run(SEATED, {"slug": slug})]


def unseat(tx, *, slug: str, reader: str) -> int:
    """Take the chair away. Returns how many were removed."""
    return tx.run(UNSEAT, {"slug": slug, "reader": reader}).single()["n"]

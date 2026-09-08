"""One-shot: close every `:Session` that predates `closed_at`.

    uv run python -m backend.scripts.close_legacy_sessions                 # plan, every table
    uv run python -m backend.scripts.close_legacy_sessions --campaign p13-home
    uv run python -m backend.scripts.close_legacy_sessions --campaign p13-home --apply

NOT WIRED INTO `apply_schema` AND NOT AUTO-RUN. `closed_at` is a fact a DM
asserts by tapping "end the night" (`sessions.close_session`), and every
session written before that button existed has no such tap on record. Left
alone, `sessions.sessions()`'s `s.closed_at IS NULL AS open` reads every one
of them as open forever -- Tonight would announce the table is live for a
game last played months ago, which is the exact failure `close_session`'s
own docstring says the feature exists to prevent.

THE JUSTIFICATION IS DEPLOY-TIME, NOT PER-SESSION. This does not try to
figure out which historical session was "really" the last one played --
that would be a recency rule, and a recency rule is the inference this
feature replaced, wrong every time a session ran long or a DM forgot to
close one. What IS true and auditable is a fact about the moment this
migration runs: nothing is live right now, because nothing could be --
`close_session` did not exist yet for any DM to leave open on purpose. So
every session with no `closed_at` gets one, all at once, dated to the
migration and not to whatever night it actually was. That is the one true
statement available; anything more precise would be a guess dressed as data.

`--campaign` BOUNDS THE BLAST RADIUS, AND INFERS NOTHING. The deploy-time
argument above is about WHEN, not about WHICH TABLE, and unbounded this
statement runs across a database that holds two published books and every
table drawing on them. Naming the table is scope, not recency: it does not
guess which session was last, it only says which game is being migrated. The
default stays every table, because the original migration is a whole-database
event -- but a DM repairing one campaign should not have to close somebody
else's to do it.

RUNS ONCE, SAFELY MORE THAN ONCE. The statement only ever touches sessions
where `closed_at IS NULL`, so a second run finds nothing to close and is a
no-op -- it does not need a marker of its own to avoid double-running.

WHAT GETS CLOSED IS EXACTLY WHAT IS PRINTED, because the write and the report
are ONE STATEMENT in ONE TRANSACTION. They used to be two human invocations --
plan, read, re-run with `--apply` -- and a session opened between them was
closed without ever appearing in the plan the operator approved. `APPLY` now
returns the rows it stamped rather than a count, so the list on screen is the
list in the graph; there is no window between them for a session to slip
through.
"""

from __future__ import annotations

import argparse

from backend.core.database import neo4j_session, read_only_session

#: EVERY TABLE, OR ONE. `$campaign = ''` is the unbounded run rather than a
#: second query, so the plan and the write cannot drift apart in how they scope
#: -- which is the whole point of them sharing a predicate.
SCOPE = "MATCH (s:Session) WHERE s.closed_at IS NULL AND ($campaign = '' OR s.campaign = $campaign)"

#: What this run would do -- read-only, no `SET`.
PLAN = f"""
{SCOPE}
RETURN s.id AS id, s.campaign AS campaign, s.title AS title, s.number AS number
ORDER BY s.campaign, s.number
"""

#: The write. Same predicate as the plan and the SAME ROWS BACK, so the report
#: is the receipt rather than a second reading of the graph that might disagree
#: with it.
APPLY = f"""
{SCOPE}
SET s.closed_at = datetime()
RETURN s.id AS id, s.campaign AS campaign, s.title AS title, s.number AS number
ORDER BY s.campaign, s.number
"""


def plan(session, *, campaign: str = "") -> list[dict]:
    return [dict(r) for r in session.run(PLAN, {"campaign": campaign})]


def apply(session, *, campaign: str = "") -> list[dict]:
    """Close them, and say which ones. One transaction, one statement.

    RETURNS THE ROWS, NOT A COUNT. A count cannot be checked against anything;
    the ids can, and they are the only record that the migration touched what
    the operator meant it to.
    """
    return session.execute_write(
        lambda tx: [dict(r) for r in tx.run(APPLY, {"campaign": campaign})]
    )


def _report(rows: list[dict]) -> None:
    for row in rows:
        print(f"  {row['campaign']}: #{row['number']} {row['id']} {row['title']!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="actually set closed_at (default: print the plan only)")
    parser.add_argument("--campaign", default="",
                        help="bound the run to one table's slug (default: every table)")
    args = parser.parse_args()

    where = f"campaign {args.campaign!r}" if args.campaign else "every campaign"

    if not args.apply:
        with read_only_session() as session:
            rows = plan(session, campaign=args.campaign)
        print(f"{len(rows)} session(s) in {where} would be closed:")
        _report(rows)
        if rows:
            print("\nRe-run with --apply to close them.")
        return

    with neo4j_session() as session:
        rows = apply(session, campaign=args.campaign)
    print(f"closed {len(rows)} session(s) in {where}:")
    _report(rows)


if __name__ == "__main__":
    main()

"""One-shot: close every `:Session` that predates `closed_at`.

    uv run python -m backend.scripts.close_legacy_sessions            # plan
    uv run python -m backend.scripts.close_legacy_sessions --apply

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

RUNS ONCE, SAFELY MORE THAN ONCE. The query only ever touches sessions
where `closed_at IS NULL`, so a second run finds nothing to close and is a
no-op -- it does not need a marker of its own to avoid double-running.
"""

from __future__ import annotations

import argparse

from backend.core.database import neo4j_session, read_only_session

#: What this run would do -- read-only, no `SET`.
PLAN = """
MATCH (s:Session) WHERE s.closed_at IS NULL
RETURN s.id AS id, s.campaign AS campaign, s.title AS title, s.number AS number
ORDER BY s.campaign, s.number
"""

#: The write. Scoped by the same predicate as the plan, so what gets closed
#: is exactly what was printed.
APPLY = """
MATCH (s:Session) WHERE s.closed_at IS NULL
SET s.closed_at = datetime()
RETURN count(s) AS n
"""


def plan(session) -> list[dict]:
    return [dict(r) for r in session.run(PLAN)]


def apply(session) -> int:
    return session.execute_write(
        lambda tx: tx.run(APPLY).single()["n"]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="actually set closed_at (default: print the plan only)")
    args = parser.parse_args()

    if not args.apply:
        with read_only_session() as session:
            rows = plan(session)
        print(f"{len(rows)} session(s) would be closed:")
        for row in rows:
            print(f"  {row['campaign']}: #{row['number']} {row['id']} {row['title']!r}")
        if rows:
            print("\nRe-run with --apply to close them.")
        return

    with neo4j_session() as session:
        n = apply(session)
    print(f"closed {n} session(s)")


if __name__ == "__main__":
    main()

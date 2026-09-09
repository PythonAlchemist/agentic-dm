# Player app — open items

Filed from the v2 player-rooms work (branches `feat/player-identity`,
`feat/rooms-backend`, `feat/player-shell`, `feat/remaining-rooms`). Each entry
says what is wrong, why it was not fixed in the branch that found it, and what
the fix needs to know.

## Settled

**Is an alias a secret? No — it is a display convenience.** Ruled 2026-09-09.
Canon entity ids are name-derived (`cos:rahadin`) and triply load-bearing: a
dedup merge key, a prefix-as-scope in fifteen files, and the `/e/{id}` URL
contract. Making them opaque is a week of translation-boundary work, and it
buys a guarantee the book itself defeats -- a player who wants to know who The
Dusk Elf is can read Curse of Strahd. So the id in the URL stays.

What that ruling does NOT excuse: the places the product already claims to mask
a name and fails to. Those are bugs under either answer, and they are real --
opening a revealed NPC's *neighbour* renders the true name as visible link
text, because `ENTITY_PLAYER`'s connections select `far.name` raw. Four more
sites have the same missed coalesce, and `/table/revealed` hands any player the
complete alias-to-truth mapping in one response. See
`.superpowers/audits/alias-leak-surface.md`.

## The player boundary — audited, planned

A full audit of all 76 HTTP routes (2026-09-09,
`.superpowers/audits/player-boundary.md`) replaced the earlier guess of "nine
routes take no `Request`". The real tally: 56 correctly gated, 6 ungated by
design, **14 leaking**.

**One is Critical and verified live.** `dm_only` (`backend/api/routes/homebrew.py:359`)
reads `if not campaign: return`, and `/lab/chat` calls it as
`dm_only(http, request.campaign or "", ...)`. A player token that simply omits
the `campaign` field reaches the OpenAI call with the whole book in retrieval —
confirmed by request, not by reading: with `campaign` supplied the route 403s,
without it the request reached the model. This voids the spec's hardest rule,
"no generative endpoint is exposed to a player, on any path". The fix is not a
naive fail-closed, because `campaign: null` is legitimate for a DM in book-only
Lab mode.

The rest, in the audit's fix order: `/lab/find-elements` ungated;
`/table/revealed` unmasking every alias; `/homebrew/draft-expansion` letting a
player generate prose about unrevealed entities on the DM's bill;
`/table/seats` and `/table/sittings` shipping player email addresses;
`/table/portraits` chaining into `/asset/{id}` for any unrevealed NPC's
portrait; `/lab/reset` as the one ungated write.

Being fixed under `docs/superpowers/plans/2026-09-09-player-boundary.md`.

## Blocked on data that does not exist yet

**Nothing mints a `:PC`.** This gates the Character room outright, and with it
per-character inventory: `pc_holds` is fixture-only, the Party roster shows
seats rather than characters, and no HP exists anywhere in the graph. Two
recorded over-cuts in `PROVENANCE_PLAYER` resolve themselves the day a PC
exists — both are noted in `backend/campaign/inventory.py` beside the query.

**D&D Beyond cannot serve this table's sheets.** Four of five characters are
403 private; an authenticated scrape returns race, class and abilities only.
The Character room needs `PythonAlchemist/ddb-mcp` extended with a full-sheet
scraper first.

## Smaller, well-understood

**`cast/page.tsx:61` and `maps/page.tsx:49` hardcode a player tab.** The mirror
of the fixed `e/[id]` / `s/[id]` bug wearing the other hat: a DM who reaches
either room by URL sees nothing lit. No DM-facing link points at these routes,
which is why the impact is lower — the fix is the same `runs === true` branch.

**The `⌘K` gesture has no on-screen affordance.** `AskOverlay` mounts on every
campaign screen for both roles, and nothing anywhere tells a player it is
there. A chip in the header is the obvious answer.

**The legacy-session migration is unrun, and it shows on screen.** Tonight
renders the one un-closed session in `p13-home` as a bare "#1" with no title,
and `sessions()` reads `closed_at IS NULL AS open` — so the table looks like it
is mid-session. The fix already exists and is dry-run by default:
`PYTHONPATH=. .venv/bin/python backend/scripts/close_legacy_sessions.py --campaign p13-home`
prints the plan; `--apply` performs it. **Left for the DM deliberately** — the
session is still `status: 'planned'` and the script's own docstring says
`closed_at` is a fact a DM asserts, not one a script infers.

**The Character room does not exist, and stale apparatus is in the way.**
`link_player_to_character` and `get_player_characters` in
`backend/graph/operations.py` are dead code — nothing calls them — and they use
an older `:Entity {entity_type:'PC'}` shape while the spec and `roles.py` both
want `:Entity:PC`. Three names exist for one idea: `PLAYS_IN` (seats),
`PLAYS_AS` (the dead code), and the spec's `PLAYS`. Reconcile before building.

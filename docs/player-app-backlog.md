# Player app — open items

Filed from the v2 player-rooms work (branches `feat/player-identity`,
`feat/rooms-backend`, `feat/player-shell`, `feat/remaining-rooms`). Each entry
says what is wrong, why it was not fixed in the branch that found it, and what
the fix needs to know.

## Awaiting a decision from the table

**Is an alias a secret?** The product marks an NPC the party knows as
"Ismark" while the DM's notes call them something else. Two channels leak the
true name on every player read: the name-derived id (`cos:strahd-von-zarovich`
travels in every link href) and `e.role`. If aliases are meant to hold, both
need to change and ids need to stop being name-derived — a migration, not a
patch. If they are not meant to hold, the alias is a display convenience and
the `xfail` test in `tests/test_player/` should be deleted. A strict `xfail`
marks the spot either way.

## Security-shaped, not yet reached by a branch's own surface

**Nine routes take no `Request` at all.** `read_settings`, `read_revealed`,
`list_seats` and six others never see the caller, so they cannot gate on role.
`list_seats` is the one to look at first: the Party roster now makes it a
player-facing surface. The rule this branch settled on — close it in-branch
when the branch's own surface reaches the hole, file it when it does not —
is why these are here rather than fixed.

**`/sittings` ships email addresses to the browser.** `sitting.yes` / `maybe` /
`no` arrive as arrays of `reader` strings, used only for an `aria-pressed`
comparison. Nothing renders them, so no address is visible today; the payload
still crosses the wire. Same class as `list_seats`.

**`atTable` is a rendering fix, not a boundary fix.** The Party roster prints
the local part of an address because the address is what the server sends. The
durable answer is a `Seat` shape carrying a display name the server derived, so
the address never reaches the client. Two different players at different
domains with the same local part currently render as two identical rows.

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

**The legacy-session migration is unrun.** One session in `p13-home`.

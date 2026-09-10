# QA session — the character subsystem, live

2026-09-10. Two hours against a running app on the dev graph, five identities
(DM, campaign owner, two players, a stranger with a valid token and no seat),
every room, desktop and phone widths, with the backend up and down.

Seventeen findings. Fourteen fixed and re-verified in the browser; one
architectural decision left to the owner; one non-finding recorded so nobody
chases it again.

## What the browser found that the tests could not

Three of these were invisible to unit tests by construction, and are the
argument for doing this at all.

**Two writers, no live updates, silent lost updates.** The design lets both a
player and the DM write hit points. Nothing refetched. So: the DM marks you to
3, your phone still says 5 eight seconds later, you take one more hit, do the
arithmetic you can SEE, and save 4 — erasing the DM's mark with no warning,
attributed to you. No unit test models "the player is just sitting there looking
at the screen." Half fixed (refetch on focus); see Open below.

**Adding a condition twice, then removing it once, removed three.** Removal
filtered by value. It also threw fifteen React duplicate-key warnings. One root
cause — no dedupe on add — produced all three symptoms. No fixture enters the
same value three times; a distracted player at a table does.

**The sixth nav tab pushed a room off the phone.** 437px of nav in a 390px
viewport, so "Maps" could not be tapped. jsdom cannot measure layout, so no
frontend test could have caught it. The DM's nav had never fitted either.

## Fixed and verified live

- Conditions dedupe (client AND `_clean`, so a second client cannot reintroduce it)
- 24-char cap on a condition; 80 on a character name
- The DM's own roster shows real addresses again — `atTable` was truncating for
  the one person entitled to see them
- Attribution reads "5 minutes ago", exact stamp in a `title`, instead of
  `2026-09-10T15:58:29.732743+00:00`
- `inputMode="numeric"` on all seven number fields — a phone gave a QWERTY
  keyboard to someone marking damage mid-fight
- Duplicate-name error speaks in names, no internal id, no instruction to delete
  something the product cannot delete
- The character switcher stopped repeating the active name beside its own H1
- Nav scrolls within itself; page overflow 0 for both chairs at 390px
- Transport failures say "Couldn't reach the table" instead of
  `TypeError: Failed to fetch` — the raw pattern was in 38 call sites across 16 files
- **A failed load no longer renders as authoritative emptiness.** With the
  backend down the Party room used to say "Nobody has a seat at this table yet"
  next to the error. It has five seats.
- Vitals refetch when the window regains focus, without clobbering an unsaved edit
- The ask overlay takes focus, is a real `role="dialog"` with `aria-modal` and a
  label, traps Tab, and restores focus on close
- One genuinely broken test found and fixed: the campaign home mocked six API
  methods and spread the rest, so Tonight's fifth load reached the network under
  jsdom. Three tests had failed in isolation for days while the suite stayed
  green, because another file's timing hid it.

## Open — the owner's call

**The product has two notions of "DM" and they disagree.** A co-DM seated at the
table cannot give the party a rope (inventory gates on OWNERSHIP) but can set
every player's hit points (the character subsystem gates on SEAT ROLE). That
power is new and landed on the weaker notion without anyone choosing. Neither
answer is obviously wrong; having both silently is. The `dm` seat role currently
buys almost nothing else, which suggests seat-awareness everywhere was the
unfinished intent.

**Conflict detection on vitals writes.** Refetch-on-focus fixes the common case.
It does not fix two people editing at once. Sending the `at` stamp with a write
and refusing when it has moved would make the remaining loss visible instead of
silent — but it changes the write contract, so it was not done unilaterally.

## Recorded so it is not re-investigated

`/c/{campaign}/told` returned HTTP 500 mid-session. Not a defect: a fix agent
was mid-write in `api.ts` and the file did not parse. Next 500s the whole route
tree on a parse error. **Do not measure a tree that is being written.**

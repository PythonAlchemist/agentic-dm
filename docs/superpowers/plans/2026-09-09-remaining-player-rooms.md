# The Remaining Player Rooms Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finish the player's side of v2 — Maps, Party and Journal shaped for a
player, and the ask box raised over every room instead of living on one page.

**Architecture:** All four rooms already have working pages or components; none of
them knows what a player is. `log/page.tsx`, `party/page.tsx` and `m/[id]/page.tsx`
render identically for both roles, and `m/[id]` passes `section="play"` — a DM tab
— so a player following a map link sees nothing highlighted. This plan makes the
existing surfaces role-aware and adds the one route that is missing.

**Tech Stack:** Next.js 16, React 19, TypeScript, Tailwind v4 with the Daylight
tokens, vitest + `@testing-library/react`.

**Spec:** `docs/superpowers/specs/2026-09-08-player-app-design.md` — §5 (each room's
one idea), §7 (sized for N, not 4), §4 (provenance).

## Global Constraints

- TypeScript strict; `npm run lint` clean; no new dependencies. Tests: `cd web && npm test`.
- **`◇ INVENTED` is DM-only.** Two components leaked it and were gated this week (`EntityProfile.tsx:65`, `SectionReader.tsx:589`), both on `runs === true` — never `!== false`, because `useRuns` returns `null` until `whoami` resolves and the in-flight state must fail closed. Any new surface showing provenance follows that idiom, and prefers `<SourceMark>`, whose allow-list refuses anything not player-visible.
- **No hit points, AC, conditions or death saves.** Nothing mints a `:PC`, so the data does not exist. The Party roster shows **seats**, not characters.
- **Sized for N, not 4.** Lists scroll; nothing hardcodes a party size.
- **No generative controls on any player surface.** `/ask` quotes and never generates — it is not one.
- **Never render a mark the payload does not support.** An empty `plane` gets no mark (`cast/page.tsx:90`), the same ruling `Tonight.tsx:178` already follows.
- Chrome from `CHROME`; source hues are reserved for provenance.
- House comment style: a docstring saying *why*, load-bearing rulings in capitals.
- TDD: failing test first.

---

## File Structure

| File | Responsibility |
|---|---|
| `web/src/app/c/[campaign]/maps/page.tsx` *(new)* | The Maps room — the index that does not exist today. |
| `web/src/components/product/Shell.tsx` *(modify)* | Nav gains Maps; `section` union gains `'maps'`. |
| `web/src/app/c/[campaign]/m/[id]/page.tsx` *(modify)* | `section="maps"` for a player instead of the DM's `"play"`. |
| `web/src/app/c/[campaign]/party/page.tsx` *(modify)* | Role-shaped: a player sees the roster and the haul, not the DM's controls. |
| `web/src/app/c/[campaign]/log/page.tsx` *(modify)* | Journal: player-shaped, and `section` correct for both roles. |
| `web/src/components/product/AskOverlay.tsx` *(new)* | `WhatWeKnow` raised over any room. |

**Not in this plan:** the Character room — blocked on `ddb-mcp` reading full D&D
Beyond sheets. `:PC` minting — no route creates one, which is why the Party roster
shows seats.

---

### Task 1: The Maps room, and the nav's fifth door

**Files:**
- Create: `web/src/app/c/[campaign]/maps/page.tsx`
- Modify: `web/src/components/product/Shell.tsx`, `web/src/app/c/[campaign]/m/[id]/page.tsx`
- Test: `web/src/app/c/[campaign]/maps/__tests__/page.test.tsx`, and extend `web/src/components/product/__tests__/Shell.test.tsx`

**Interfaces:**
- Produces: route `/c/{campaign}/maps`; `Shell`'s `section` union gains `'maps'`; the player nav becomes **Tonight · Party · Cast · Journal · Maps**.

Maps was held out of the nav in the last plan for one reason: it had no index to
land on. This adds it, so the reason expires.

`tableAPI.maps(campaign)` already returns the player-safe list — `MAPS_PLAYER`
(`backend/api/routes/table.py:625`) scopes it to revealed places by seat.

- [ ] **Step 1: Write the failing test**

```tsx
// @vitest-environment jsdom
/**
 * The room that had no door.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('next/navigation', () => ({ useParams: () => ({ campaign: 'p13-home' }) }))
vi.mock('@/components/product/Shell', () => ({
  Shell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}))
vi.mock('@/lib/api', () => ({
  tableAPI: {
    maps: async () => ({ maps: [
      { id: 'm1', name: 'The Jolly Pelican — lower deck', place: 'the-pelican' },
      { id: 'm2', name: 'Revel’s End — tier 3', place: 'revels-end' },
    ] }),
  },
}))

import MapsPage from '@/app/c/[campaign]/maps/page'

describe('the Maps room', () => {
  it('lists the maps this table has been shown', async () => {
    render(<MapsPage />)
    await waitFor(() => expect(screen.getByText(/Jolly Pelican/)).toBeTruthy())
    expect(screen.getByText(/Revel’s End/)).toBeTruthy()
  })

  it('links each one to the map itself', async () => {
    render(<MapsPage />)
    const link = await screen.findByRole('link', { name: /Jolly Pelican/ })
    expect(link.getAttribute('href')).toBe('/c/p13-home/m/m1')
  })

  it('says so plainly when the table has been shown none', async () => {
    vi.resetModules()
    vi.doMock('@/lib/api', () => ({ tableAPI: { maps: async () => ({ maps: [] }) } }))
    const { default: Empty } = await import('@/app/c/[campaign]/maps/page')
    render(<Empty />)
    // An empty room and a broken room are the two states a reader must never
    // confuse -- Shell.tsx makes the same argument about the Door.
    await waitFor(() => expect(screen.getByText(/no maps yet/i)).toBeTruthy())
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd web && npm test -- maps`
Expected: FAIL — cannot resolve `@/app/c/[campaign]/maps/page`.

- [ ] **Step 3: Write minimal implementation**

Build `maps/page.tsx` as a client component following `party/page.tsx`'s shape —
`useParams`, a `useCallback` loader, `useEffect` keyed on campaign, `setState` in
the promise callback. Render `<Shell campaign={campaign} section="maps">` around a
list of `<Link href={`/c/${campaign}/m/${m.id}`}>`, with an explicit empty state.

Docstring:

```
 * Everywhere the table has been shown.
 *
 * THE LIST IS ALREADY THE PLAYER'S. `MAPS_PLAYER` scopes it by seat, so this
 * room needs no filter of its own -- and a filter here would be a second
 * visibility rule for the first to disagree with.
 *
 * AN EMPTY ROOM SAYS SO. A blank page and a broken page are the two states a
 * reader must never confuse; `Shell` makes the same argument about the Door.
```

In `Shell.tsx`: add `'maps'` to the `section` union, add the Maps tab to the
player branch linking `/c/${campaign}/maps`, and update the docstring — it
currently records that Maps is held back for want of a route, and that is no
longer true. Extend `Shell.test.tsx`'s player list to five rooms.

In `m/[id]/page.tsx`: the page hardcodes `section="play"`, a DM tab. Pass
`section="maps"` when the reader is not a DM. That file has **no** role awareness at all --
verified, there is no `useRuns`, no `whoami` and no `role` in it -- so you are
introducing it, exactly as the `SectionReader` fix did this week. `useRuns(campaign)`,
and the DM branch is gated `runs === true` so the in-flight `null` lands a reader on
the player's tab rather than the DM's.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd web && npm test`
Expected: PASS — the three new tests plus the extended Shell list.

- [ ] **Step 5: Lint and commit**

```bash
cd web && npm run lint && npm test
git add "web/src/app/c/[campaign]/maps" web/src/components/product/Shell.tsx "web/src/app/c/[campaign]/m" web/src/components/product/__tests__/Shell.test.tsx
git commit -m "Give the maps a room to be listed in"
```

---

### Task 2: Party, shaped for the table rather than the DM

**Files:**
- Modify: `web/src/app/c/[campaign]/party/page.tsx`
- Test: `web/src/app/c/[campaign]/party/__tests__/page.test.tsx` *(new)*

Today's Party page is the DM's: it groups holdings by holder and offers controls
that a player's token will be refused for. A player needs the roster, the shared
haul with where each thing came from, and the give/drop they are actually allowed.

**What a player may now do, verified on `main`:** `_may_move`
(`backend/api/routes/table.py`) admits a seat-holder moving an item the party or a
PC of this campaign holds, to the party or a PC of this campaign. So **giving an
item back to the pile and passing it to another player both work** — that was
fixed this week. Anything else still falls to `guard` and 403s.

**The roster is seats, not characters.** `tableAPI.seats(campaign)` is the only
thing that exists. Nothing mints a `:PC`, so there are no character rows, no hit
points and no classes. Do not invent them.

- [ ] **Step 1: Write the failing test**

```tsx
// @vitest-environment jsdom
/**
 * What the table is carrying, and who is at it.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

const seats = [
  { reader: 'kira', role: 'player' },
  { reader: 'chris', role: 'dm' },
]
const held = [
  { item_id: 'i1', name: 'wheel-lock key', plane: 'campaign', since_session: 's4', note: '' },
]

vi.mock('next/navigation', () => ({ useParams: () => ({ campaign: 'p13-home' }) }))
vi.mock('@/components/product/Shell', () => ({
  Shell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}))
vi.mock('@/lib/role', () => ({ useRuns: () => false }))
vi.mock('@/lib/api', () => ({
  tableAPI: {
    seats: async () => ({ seats }),
    inventory: async () => ({ held }),
    partyId: () => 'hb:p13-home:the-party',
    provenance: async () => ({ held_by: [] }),
    give: vi.fn(async () => ({})),
    drop: vi.fn(async () => ({})),
  },
}))

import PartyPage from '@/app/c/[campaign]/party/page'

describe('the Party room, for a player', () => {
  it('shows who is at the table', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('kira')).toBeTruthy())
  })

  it('shows no hit points, because no character data exists', async () => {
    const { container } = render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('wheel-lock key')).toBeTruthy())
    expect(container.textContent).not.toMatch(/\bHP\b/)
    expect(container.textContent).not.toMatch(/hit points/i)
  })

  it('offers a player the give-back the backend now allows', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('wheel-lock key')).toBeTruthy())
    expect(screen.getByRole('button', { name: /give/i })).toBeTruthy()
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd web && npm test -- party`
Expected: FAIL — the page renders no seats today.

- [ ] **Step 3: Write minimal implementation**

Read the whole of `party/page.tsx` first. Add a `useRuns(campaign)` gate, keep the
DM's existing view for `runs === true` unchanged, and give the player a view with
three parts: the seats, the shared haul with its `since_session` provenance, and
give/drop. Follow `Tonight.tsx` for the rail idiom and `SourceMark` for any
attributed line.

Docstring addition, in the house style, recording the ruling:

```
 * THE ROSTER IS SEATS, NOT CHARACTERS. Nothing in this repo mints a `:PC`, so
 * there are no hit points to show and no classes to name. The mockups drew
 * them; a placeholder number on a sheet is a lie a player acts on mid-fight.
 *
 * THE GIVE-BACK IS REAL NOW. `_may_move` admits a seat-holder moving what the
 * party or a PC of this campaign holds, INTO the party or a PC of this
 * campaign -- so returning a thing to the pile works, and handing it to a
 * canon NPC does not.
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd web && npm test`

- [ ] **Step 5: Lint and commit**

```bash
cd web && npm run lint && npm test
git add "web/src/app/c/[campaign]/party"
git commit -m "Let the table see the table, not the DM's ledger"
```

---

### Task 3: Journal, and the ask box over every room

**Files:**
- Modify: `web/src/app/c/[campaign]/log/page.tsx`
- Create: `web/src/components/product/AskOverlay.tsx`
- Modify: `web/src/components/product/Shell.tsx`
- Test: `web/src/components/product/__tests__/AskOverlay.test.tsx`

The Journal is the log, which is already player-safe by construction — its own
comment says a grant *is* the permission, so there is nothing in it a reader could
see that they were not already allowed to see. It needs the scrapbook shape and
nothing more.

The ask box currently lives on one page. Spec §5 wants it as a gesture available in
every room: *"reference is a gesture, not a place."*

- [ ] **Step 1: Write the failing test**

```tsx
// @vitest-environment jsdom
/**
 * The shared memory, reachable from wherever you are.
 */
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/components/product/WhatWeKnow', () => ({
  WhatWeKnow: () => <div>what we know panel</div>,
}))

import { AskOverlay } from '@/components/product/AskOverlay'

describe('the ask overlay', () => {
  it('is closed until asked for', () => {
    render(<AskOverlay campaign="p13-home" />)
    expect(screen.queryByText('what we know panel')).toBeNull()
  })

  it('opens on its keyboard gesture and closes on escape', () => {
    render(<AskOverlay campaign="p13-home" />)
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    expect(screen.getByText('what we know panel')).toBeTruthy()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByText('what we know panel')).toBeNull()
  })

  it('also opens on ctrl, because not every table is on a Mac', () => {
    render(<AskOverlay campaign="p13-home" />)
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    expect(screen.getByText('what we know panel')).toBeTruthy()
  })

  it('says it quotes rather than generates', () => {
    render(<AskOverlay campaign="p13-home" />)
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    // The panel's own promise, on its face: /api/table/ask has no model in the
    // loop, and a player should be able to see that without being told.
    expect(screen.getByText(/quoted, not generated/i)).toBeTruthy()
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd web && npm test -- AskOverlay`
Expected: FAIL — cannot resolve `@/components/product/AskOverlay`.

- [ ] **Step 3: Write minimal implementation**

`AskOverlay` holds open/closed state, listens for `⌘K`/`Ctrl+K` and `Escape` on
`window` in an effect with a cleanup, and renders `<WhatWeKnow campaign={campaign} />`
inside an overlay when open. Add a line on its face saying it quotes rather than
generates. Mount it once in `Shell` so every room has it.

`@testing-library/user-event` is **not** a dependency here -- verified against
`web/package.json`, which carries only `@testing-library/dom` and
`@testing-library/react`. The test above drives the keyboard with `fireEvent`
for that reason. Do not add the package.

Then reshape `log/page.tsx` into the Journal: the latest night expanded with its
learned rows, earlier nights as compact cards. Use `<SourceMark>` for attribution
and link each learned row the way `log/page.tsx:76` already does.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd web && npm test`

- [ ] **Step 5: Lint, full run, commit**

```bash
cd web && npm run lint && npm test
git add web/src/components/product/AskOverlay.tsx web/src/components/product/Shell.tsx "web/src/app/c/[campaign]/log" web/src/components/product/__tests__/AskOverlay.test.tsx
git commit -m "Make the shared memory a gesture rather than a place"
```

---

## Manual verification

With the backend running and the frontend on `localhost:3000`, seated as a player:

1. The nav is **Tonight · Party · Cast · Journal · Maps** — five rooms, no Character.
2. `/maps` lists the revealed maps; following one highlights **Maps**, not Play.
3. Party shows the seats and the haul, no hit points, and give-back works.
4. `⌘K` opens the ask box from any room and `Escape` closes it.

Step 3 is the one to watch: giving an item back to the pile is the thing that was
broken until this week.

## What this plan does not do

- The Character room — blocked on `ddb-mcp`.
- `:PC` minting — no route creates one, which is why the roster is seats. Both the
  Character room and per-character inventory wait on it.
- `e/[id]` and `s/[id]` still pass `section="library"`, a DM tab, so a player
  following a Cast card sees nothing highlighted. Same class as the `m/[id]` fix in
  Task 1; left out to keep that task's diff to one route.

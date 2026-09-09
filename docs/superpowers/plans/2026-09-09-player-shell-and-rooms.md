# The Player's Shell and First Rooms Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give a player a frame of their own and the two rooms that carry v2's
structural bet — Tonight, the room you open on a Thursday, and Cast, the room
that did not exist.

**Architecture:** `web/` is Next.js App Router with client components. Every room
is a page under `src/app/c/[campaign]/`, fetching through `tableAPI` in
`src/lib/api.ts` in an effect, exactly as `party/page.tsx` already does. `Shell`
already forks its nav on role; this replaces the player branch.

**Tech Stack:** Next.js 16, React 19, TypeScript, Tailwind v4 with the Daylight
tokens in `src/app/globals.css`, vitest + `@testing-library/react`.

**Spec:** `docs/superpowers/specs/2026-09-08-player-app-design.md` — §2 (the six
rooms and why the timeline lost), §4 (provenance), §5 (each room's one idea), §7
(sized for N, not 4).

## Global Constraints

- TypeScript strict; `npm run lint` clean. Tests are `npm test` (vitest, run from `web/`).
- **Four rooms in the player nav: Tonight · Party · Cast · Journal.** Two are held back for the same reason, and it is the reason the role fork exists at all — `Shell.tsx` already argues that tabs behind locked doors read as broken rather than as gated. **Character** is blocked on extending `PythonAlchemist/ddb-mcp` to read full sheets: 4 of 5 of this table's D&D Beyond characters are private and the authenticated scrape returns only race, class and ability scores. **Maps** has no route — `src/app/c/[campaign]/` has `m/[id]` for one map but no index — and it lands with the next plan. A nav item that 404s is the same mistake as one that leads to a broken room; it just fails faster.
- **No hit points, anywhere.** Nothing in the repo mints a `:PC` node, so per-character HP, AC, conditions and death saves do not exist as data. The Figma mockups show them; the rooms do not. Build against what the graph holds. Do not invent placeholder numbers.
- **Sized for N, not 4** (spec §7). Rosters and lists scroll; nothing hardcodes a party size; no string says "split four ways".
- **Players have no generative controls.** No draft, generate, or model-facing affordance appears on any player surface. `/ask` quotes and never generates, and the panel says so.
- **Provenance is carried by hue + glyph + word**, from `src/lib/palette.ts` — `SOURCE`, `SOURCE_GLYPH`, `SOURCE_EDGE`. Never a hue alone. Players see three sources: `§ BOOK`, `✎ YOURS`, `❝ TABLE`. **The `◇ INVENTED` mark is DM-only** — `backend/player/reader.py:130` refuses to send the field and states why; no player surface may display it.
- Chrome uses `CHROME` from `palette.ts` — contrast, never a hue. A selected tab may not borrow a source colour.
- House comment style: a docstring at the top of each component saying *why* it is shaped that way, load-bearing rulings in capitals. `party/page.tsx` and `Shell.tsx` are the models.

---

## File Structure

| File | Responsibility |
|---|---|
| `web/src/lib/api.ts` *(modify)* | `tableAPI.cast()`, `tableAPI.closeSession()`. |
| `web/src/components/product/Shell.tsx` *(modify)* | The player nav becomes the four rooms. DM nav untouched. |
| `web/src/app/c/[campaign]/page.tsx` *(modify)* | Forks: DM keeps today's Prep; a player gets Tonight. |
| `web/src/components/product/Tonight.tsx` *(new)* | The player's campaign home. |
| `web/src/app/c/[campaign]/cast/page.tsx` *(new)* | The Cast room. |
| `web/src/components/product/SourceMark.tsx` *(new)* | One provenance mark, used by both rooms. |
| `web/src/lib/__tests__/*` and `web/src/components/product/__tests__/*` | Tests beside their subjects, as the repo does. |

**Not in this plan:** Party, Journal, Maps and the ask overlay — the next plan.
Character — blocked. This plan's deliverable is a player who can sign in, land in
Tonight, and browse the Cast.

---

### Task 1: The API client learns the two new calls

**Files:**
- Modify: `web/src/lib/api.ts`
- Test: `web/src/lib/__tests__/cast.test.ts` *(new)*

**Interfaces:**
- Produces: `type CastMember = { id: string; name: string; kind: string; as_name: string; at_session: string; blurb: string; portrait: string }`; `tableAPI.cast(campaign: string): Promise<{ cast: CastMember[] }>`; `tableAPI.closeSession(campaign: string, session: string): Promise<{ closed: number }>`.

- [ ] **Step 1: Write the failing test**

```ts
/**
 * The two calls the rooms need. Thin, but the shape is the contract the rooms
 * are written against, so it is worth pinning.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

function withStorage() {
  const store = new Map<string, string>()
  vi.stubGlobal('window', {
    location: { protocol: 'http:', hostname: 'localhost' },
    localStorage: {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
    },
  })
}

describe('the cast call', () => {
  beforeEach(() => {
    vi.resetModules()
    vi.unstubAllGlobals()
    withStorage()
  })
  afterEach(() => vi.unstubAllGlobals())

  it('asks for one campaign and returns its rows', async () => {
    const seen: string[] = []
    vi.stubGlobal('fetch', async (url: string) => {
      seen.push(url)
      return new Response(
        JSON.stringify({
          cast: [{
            id: 'e-1', name: 'the coachman', kind: 'npc',
            as_name: 'the coachman', at_session: 's1', blurb: '', portrait: '',
          }],
        }),
        { status: 200 },
      )
    })
    const { tableAPI } = await import('@/lib/api')
    const got = await tableAPI.cast('p13-home')
    expect(seen[0]).toContain('/table/cast?campaign=p13-home')
    expect(got.cast[0].name).toBe('the coachman')
  })

  it('closes a session by naming it, not by guessing which is current', async () => {
    let body: unknown = null
    vi.stubGlobal('fetch', async (_url: string, init: RequestInit) => {
      body = JSON.parse(String(init.body))
      return new Response(JSON.stringify({ closed: 1 }), { status: 200 })
    })
    const { tableAPI } = await import('@/lib/api')
    await tableAPI.closeSession('p13-home', 'hb:p13-home:session-4')
    expect(body).toEqual({ campaign: 'p13-home', session: 'hb:p13-home:session-4' })
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd web && npm test -- cast`
Expected: FAIL — `tableAPI.cast is not a function`

- [ ] **Step 3: Write minimal implementation**

Add the type beside the other row types in `api.ts`:

```ts
/** One row of the Cast room. `portrait` is an asset id or '' — the backend
 *  joins it so the room does not fire one /portraits call per member. */
export type CastMember = {
  id: string
  name: string
  kind: string
  as_name: string
  at_session: string
  blurb: string
  portrait: string
}
```

Add to `tableAPI`, following the shape of `maps` and `openSession` immediately
around it:

```ts
  cast(campaign: string): Promise<{ cast: CastMember[] }> {
    return getJSON(`/table/cast?${query({ campaign })}`)
  },

  closeSession(campaign: string, session: string) {
    return post('/table/session/close', { campaign, session })
  },
```

`getJSON` (api.ts:494), `post` (:531) and `query` (:835) are the existing
helpers -- verified, so the code above is correct as written. Match how the
neighbouring `maps` and `openSession` calls use them.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd web && npm test -- cast`
Expected: PASS, 2 tests.

- [ ] **Step 5: Lint and commit**

```bash
cd web && npm run lint
git add web/src/lib/api.ts web/src/lib/__tests__/cast.test.ts
git commit -m "Teach the client to ask who we have met"
```

---

### Task 2: One provenance mark, in one place

**Files:**
- Create: `web/src/components/product/SourceMark.tsx`
- Test: `web/src/components/product/__tests__/SourceMark.test.tsx`

**Interfaces:**
- Produces: `<SourceMark source={'book' | 'yours' | 'table'} />`, rendering hue + glyph + word.

Both rooms carry provenance and the redesign's whole correction was that it
belongs on attribution lines rather than as a rule bar on every row. One
component so the two rooms cannot drift.

- [ ] **Step 1: Write the failing test**

```tsx
// @vitest-environment jsdom
/**
 * The promise, in the smallest component that carries it.
 */
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { SourceMark } from '@/components/product/SourceMark'

describe('a source mark', () => {
  it('names its source in words, not only in colour', () => {
    render(<SourceMark source="book" />)
    expect(screen.getByText(/BOOK/)).toBeTruthy()
  })

  it('carries a glyph as well, so colour is never the only channel', () => {
    const { container } = render(<SourceMark source="table" />)
    expect(container.textContent).toContain('❝')
    expect(container.textContent).toContain('TABLE')
  })

  it('refuses to render the invented mark, which is the DM\'s alone', () => {
    // backend/player/reader.py:130 nulls `invented` for players and says why:
    // authorship is "corrosive to the person playing". If a payload ever
    // carries it anyway, the component must not be the thing that shows it.
    // @ts-expect-error deliberately outside the union
    const { container } = render(<SourceMark source="invented" />)
    expect(container.textContent).toBe('')
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd web && npm test -- SourceMark`
Expected: FAIL — cannot resolve `@/components/product/SourceMark`

- [ ] **Step 3: Write minimal implementation**

```tsx
'use client'

import { SOURCE, SOURCE_GLYPH, SOURCE_WORD } from '@/lib/palette'

/**
 * Where one claim came from, said in three channels at once.
 *
 * HUE IS NEVER ALONE. `DESIGN.md` §6 gives four channels and the reason: the
 * pair most at risk under deuteranopia is book against table, so the glyph and
 * the word carry the distinction where the colour fails. A reader with the
 * colour removed still reads the source.
 *
 * THERE IS NO `invented` CASE, AND THAT IS THE POINT. `player/reader.py` nulls
 * that field for players deliberately -- which parts a model supplied is "a
 * fact about the AUTHORSHIP, useful to the person writing and corrosive to the
 * person playing". A payload should never carry it here; if one ever does,
 * this renders nothing rather than becoming the leak.
 */
export type PlayerSource = 'book' | 'yours' | 'table'

export function SourceMark({ source }: { source: PlayerSource }) {
  // THE WORD COMES FROM `palette.ts`, NOT FROM A SECOND MAP HERE. That file is
  // the contract for every provenance channel, and a local copy of the words
  // is the copy that disagrees the day one of them is reworded.
  const word = SOURCE_WORD[source]
  if (!word) return null
  return (
    <span className={`text-label ${SOURCE[source]}`}>
      {SOURCE_GLYPH[source]}&nbsp;&nbsp;{word}
    </span>
  )
}
```

`palette.ts` exports `SOURCE` (:51), `SOURCE_GLYPH` (:69) and `SOURCE_WORD`
(:78) -- verified. Use those — the keys and the class strings must come from that file, which
is the contract, not from this snippet.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd web && npm test -- SourceMark`
Expected: PASS, 3 tests.

- [ ] **Step 5: Lint and commit**

```bash
cd web && npm run lint
git add web/src/components/product/SourceMark.tsx web/src/components/product/__tests__/SourceMark.test.tsx
git commit -m "One mark for where a thing came from, so two rooms cannot disagree"
```

---

### Task 3: The player's nav becomes five rooms

**Files:**
- Modify: `web/src/components/product/Shell.tsx`
- Test: `web/src/components/product/__tests__/Shell.test.tsx` *(new)*

**Interfaces:**
- Consumes: nothing new.
- Produces: `Shell`'s `section` prop gains `'tonight' | 'cast'`; the player branch renders Tonight · Party · Cast · Journal.

`Shell` already forks the nav on role and its docstring already argues why —
five tabs where three are locked doors reads as broken rather than as gated.
This replaces the player branch with the rooms and leaves the DM's seven alone.

- [ ] **Step 1: Write the failing test**

```tsx
// @vitest-environment jsdom
/**
 * Which chair you are in decides which product you see.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/api', () => ({
  auth: { load: () => {}, onRefused: () => {} },
  tableAPI: { whoami: async () => ({ identified: true, role: 'player', reader: 'kira' }) },
}))

import { Shell } from '@/components/product/Shell'

describe('the player nav', () => {
  it('is the five rooms', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    for (const room of ['Tonight', 'Party', 'Cast', 'Journal']) {
      expect(screen.getByText(room)).toBeTruthy()
    }
  })

  it('offers no Character room while the sheet cannot be read', async () => {
    // 4 of 5 of this table's D&D Beyond characters are private and the
    // authenticated scrape returns race, class and abilities only. A nav item
    // leading to a room that fails for most of the table is worse than none.
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    expect(screen.queryByText('Character')).toBeNull()
  })

  it('shows a player none of the DM rooms and no Lab', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    for (const dmOnly of ['Prep', 'Library', 'Play', 'Told', 'Setup', 'Lab']) {
      expect(screen.queryByText(dmOnly)).toBeNull()
    }
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd web && npm test -- Shell`
Expected: FAIL — `Tonight` is not in the document; the player branch still renders "Your table".

- [ ] **Step 3: Write minimal implementation**

In `Shell.tsx`: widen the `section` union to include `'tonight'` and `'cast'`,
and replace the player branch of the nav with the five rooms, linking
`/c/${campaign}` for Tonight, `/party`, `/cast`, and `/log` for Journal. Keep the DM branch
exactly as it is.

Extend the component docstring with the ruling:

```
 * FOUR ROOMS, NOT SIX, and both absences are the same argument as the fork
 * itself. CHARACTER is blocked: 4 of 5 of this table's D&D Beyond sheets are
 * private and the authenticated scrape returns race, class and ability
 * scores, nothing a sheet needs. MAPS has no index route to land on. A nav
 * item that fails for most of the table, or that 404s, is the locked door
 * this fork exists to remove -- it just fails later. Character lands when
 * `ddb-mcp` can read a full sheet; Maps lands with the next plan.
```

Read the file before editing: the `Tab` component, the `runs` boolean and the
existing DM branch are all already there, and the player branch is a small edit
rather than a rewrite.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd web && npm test -- Shell`
Expected: PASS, 3 tests.

- [ ] **Step 5: Lint, full test run, commit**

```bash
cd web && npm run lint && npm test
git add web/src/components/product/Shell.tsx web/src/components/product/__tests__/Shell.test.tsx
git commit -m "Give a player a frame of their own, five rooms wide"
```

---

### Task 4: Tonight, and the Cast room

**Files:**
- Create: `web/src/components/product/Tonight.tsx`, `web/src/app/c/[campaign]/cast/page.tsx`
- Modify: `web/src/app/c/[campaign]/page.tsx`
- Test: `web/src/components/product/__tests__/Tonight.test.tsx`

**Interfaces:**
- Consumes: `tableAPI.cast`, `tableAPI.sittings`, `tableAPI.sessions`, `tableAPI.log`, `tableAPI.inventory`, `tableAPI.maps`, `SourceMark`.

**Tonight** is the room you open on a Thursday: the next sitting on top, what
happened last time, the trail of sessions so far, and a rail carrying what the
party is holding and where you are. **Cast** is everyone met, under the names
the table learned.

**What is deliberately absent from both:** hit points, AC, conditions, and any
per-character vitals. Nothing mints a `:PC`, so that data does not exist. Do not
render a placeholder for it and do not invent numbers.

- [ ] **Step 1: Write the failing test**

```tsx
// @vitest-environment jsdom
/**
 * The room you open on a Thursday.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/api', () => ({
  tableAPI: {
    sittings: async () => ({ sittings: [{ id: 's1', on: 'Thursday Sep 11, 7pm', note: 'Back aboard the Jolly Pelican.', answers: [] }] }),
    sessions: async () => ({ sessions: [
      { id: 'hb:p:session-5', number: 5, title: 'Ice and iron', open: false },
      { id: 'hb:p:session-4', number: 4, title: 'The Silence breaks', open: false },
    ] }),
    log: async () => ({ log: [{ session: 'hb:p:session-5', title: 'Ice and iron', grants: [] }] }),
    inventory: async () => ({ held: [{ item: 'wheel-lock key', holder: 'the party', at_session: 's4' }] }),
    maps: async () => ({ maps: [{ id: 'm1', name: 'The Jolly Pelican' }] }),
  },
}))

import { Tonight } from '@/components/product/Tonight'

describe('Tonight', () => {
  it('leads with the next sitting', async () => {
    render(<Tonight campaign="p13-home" />)
    await waitFor(() => expect(screen.getByText(/Thursday Sep 11/)).toBeTruthy())
  })

  it('shows what the party is carrying', async () => {
    render(<Tonight campaign="p13-home" />)
    await waitFor(() => expect(screen.getByText('wheel-lock key')).toBeTruthy())
  })

  it('shows no hit points, because no character data exists', async () => {
    // Nothing in the repo mints a :PC. The mockups drew HP; the graph has
    // none, and a placeholder number is a lie a player would act on.
    const { container } = render(<Tonight campaign="p13-home" />)
    await waitFor(() => expect(screen.getByText(/Thursday Sep 11/)).toBeTruthy())
    expect(container.textContent).not.toMatch(/\bHP\b/)
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd web && npm test -- Tonight`
Expected: FAIL — cannot resolve `@/components/product/Tonight`.

- [ ] **Step 3: Write minimal implementation**

Build `Tonight.tsx` as a client component following `party/page.tsx`'s exact
shape: `useCallback` loaders, `useEffect` keyed on campaign, `setState` in
promise callbacks rather than `await` in the effect body. Layout: a main column
carrying the next sitting, last time, and the trail of sessions; a rail carrying
what the party carries and the maps seen. Use `CHROME` for chrome and
`SourceMark` for any attributed line.

Give it a docstring opening with the ruling:

```
 * The room you open on a Thursday.
 *
 * NOT A CHRONICLE. An earlier version made the session timeline the spine and
 * it was rejected: a timeline makes the product a document about the past,
 * something you read once, alone. A player's anchor is the world as the table
 * currently knows it. The sessions are still here -- as a trail across the
 * top and as the Journal -- but nothing hangs off them.
 *
 * NO HIT POINTS. The mockups drew them; nothing in the repo mints a `:PC`, so
 * the data does not exist. A placeholder number here is a lie a player would
 * act on at a table.
```

Then `cast/page.tsx`: a grid of cards, each with the name the table learned, the
kind, the blurb, a `SourceMark`, and "met session N". The grid is `N`-safe — it
wraps, it is not a fixed number of columns of a fixed number of rows. Wire the
portrait through `tableAPI.assetURL(row.portrait)` when `portrait` is non-empty,
and render initials in a circle when it is empty.

Then `c/[campaign]/page.tsx`: keep today's DM Prep view for a DM, and render
`<Tonight campaign={campaign} />` for a player, forking on the role the page
already fetches.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd web && npm test -- Tonight`
Expected: PASS, 3 tests.

- [ ] **Step 5: Lint, full test run, commit**

```bash
cd web && npm run lint && npm test
git add web/src/components/product/Tonight.tsx "web/src/app/c/[campaign]/cast/page.tsx" "web/src/app/c/[campaign]/page.tsx" web/src/components/product/__tests__/Tonight.test.tsx
git commit -m "The room you open on a Thursday, and everyone we have met"
```

---

## Manual verification

With the backend running and the frontend on `localhost:3000`:

1. As a DM (no `ACCESS_TOKENS`, so the gate is open), open `/c/p13-home` — you should still get **Prep**, unchanged, with all seven tabs.
2. Seat yourself as a player: `POST /api/table/seat` with `role: "player"`, then reload. The nav should become **Tonight · Party · Cast · Journal**, with no Character, no Maps and no Lab.
3. Tonight should show the next sitting if one is proposed, the trail of sessions, and what the party carries. **No hit points anywhere.**
4. `/c/p13-home/cast` should list everyone revealed, under the names the table learned — check that an aliased entity shows its alias, not its true name.

Step 4 is the one that matters: it is the room that did not exist, and the alias
is the guarantee it is carrying.

## What this plan does not do

- The **redesigned** Party, Journal and Maps rooms, and the ask overlay — the
  next plan. Party and Journal are in the nav because `/party` and `/log` already
  exist and work; a player following them lands on today's pages, not on v2's.
  That is a real seam and it is deliberate: a working old page beats a missing
  new one, and it disappears when the next plan replaces them. Maps is out of the
  nav entirely because it has no index route to land on.
- The Character room — blocked on `ddb-mcp` reading a full sheet.
- Any per-character vitals, anywhere, until something mints a `:PC`.

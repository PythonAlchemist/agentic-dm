// @vitest-environment jsdom
/**
 * What the table is carrying, and who is at it.
 */
import { afterAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

// ONE SEAT IS EMAIL-SHAPED AND ONE IS NOT, because both are real: an
// account-seated player's `reader` IS their email (`auth.identify` falls
// through to `identity.who_holds`), while an env-key deployment seats a bare
// name. The roster has to be right for both.
const seats = [
  { reader: 'kira@example.com', role: 'player' },
  { reader: 'chris', role: 'dm' },
]
// `holder_id` MATCHES `tableAPI.partyId` -- a non-DM's `/inventory` is always
// `party_ledger`, so every real row carries the party's own id here. A
// fixture without it would let the suppressed give button pass by accident.
const held = [
  {
    item_id: 'i1', name: 'wheel-lock key', plane: 'campaign', since_session: 's4',
    note: '', holder_id: 'hb:p13-home:the-party',
  },
]
const characterRows = [
  {
    id: 'hb:p13-home:vex', name: 'Vex', player: 'kira', active: true,
    mine: true,
    vitals: { hp_current: 20, hp_max: 27, temp: 0, hit_dice_left: 3,
              saves_ok: 0, saves_fail: 0, conditions: [], notes: '' },
  },
  {
    id: 'hb:p13-home:mira', name: 'Mira', player: 'kira', active: false,
    mine: true,
    vitals: { hp_current: 9, hp_max: 9, temp: 0, hit_dice_left: 1,
              saves_ok: 0, saves_fail: 0, conditions: [], notes: '' },
  },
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
    search: vi.fn(async () => ({ found: [] })),
    // A FRESH ARRAY (AND FRESH ROW OBJECTS) EVERY CALL, deliberately not the
    // same `characterRows` reference handed back twice -- a refetch that
    // returns the exact same object React already holds bails out of
    // re-rendering (`Object.is` sees no change), which would make a refetch
    // test pass or fail for the wrong reason. Mutating `characterRows[i]`
    // between calls is how a test simulates another writer's change landing
    // on the server.
    characters: vi.fn(async () => ({
      characters: characterRows.map((c) => ({ ...c, vitals: { ...c.vitals } })),
    })),
    writeVitals: vi.fn(async () => ({ vitals: characterRows[0].vitals })),
  },
}))

import { tableAPI } from '@/lib/api'
import PartyPage from '@/app/c/[campaign]/party/page'

describe('the Party room, for a player', () => {
  // `tableAPI.drop` IS ONE `vi.fn` FOR THE WHOLE FILE, so a
  // `not.toHaveBeenCalled()` in a later test would be reading the
  // click a previous one made rather than its own.
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('shows who is at the table', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('kira')).toBeTruthy())
    expect(screen.getByText('chris')).toBeTruthy()
  })

  // FINDING 2 (whole-branch review): this room made every teammate's email
  // address visible to every player. Until it existed, `seat.reader` rendered
  // in exactly one place -- the DM's own Setup tab.
  it('names a seat without publishing the address behind it', async () => {
    const { container } = render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('kira')).toBeTruthy())
    expect(container.textContent).not.toContain('@')
    expect(container.textContent).not.toContain('example.com')
  })

  it('groups characters under the seat that plays them, with hit points', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    // RELATIONAL, NOT GLOBAL: both of kira's characters must be found
    // WITHIN kira's own seat row, not merely somewhere on the page --
    // `getByText` alone would still pass with every character grouped
    // under the wrong seat (mutation-verified: flipping `page.tsx`'s
    // `atTable(c.player) === atTable(seat.reader)` to `!==` puts Vex and
    // Mira under chris instead, and a purely global assertion never
    // notices).
    const kiraRow = screen.getByText('kira').closest('li')!
    // TWO CHARACTERS, ONE SEAT: both appear (spec §9).
    expect(within(kiraRow).getByText('Mira')).toBeTruthy()
    expect(within(kiraRow).getByText('Vex')).toBeTruthy()
    expect(within(kiraRow).getByText('20 / 27 HP')).toBeTruthy()
    expect(within(kiraRow).getByText('9 / 9 HP')).toBeTruthy()
    // THE PLAYER GETS NO EDITOR. Hit points are read-only numbers here --
    // the DM's `HpMark` input and its save button belong only to `DmParty`.
    expect(screen.queryByLabelText('hit points')).toBeNull()
    expect(screen.queryByRole('button', { name: 'save' })).toBeNull()
  })

  it('still names a seat with no character as a bare seat', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('chris')).toBeTruthy())
    // BARE MEANS BARE: chris plays nothing, so neither of kira's
    // characters -- who both exist on the page -- may appear in his row.
    const chrisRow = screen.getByText('chris').closest('li')!
    expect(within(chrisRow).queryByText('Vex')).toBeNull()
    expect(within(chrisRow).queryByText('Mira')).toBeNull()
  })

  // FIX ROUND 2: the round-1 version of this test clicked "give" and picked
  // "the party" -- but every row here is already the party's, so that click
  // was a destructive self-move (see the docstring on `TableParty`): it
  // stamps the row's own open holding closed and reopens it with no
  // `since_session`, permanently erasing the very cue this room shows. The
  // control is suppressed for exactly that row shape, so the test now
  // asserts the suppression instead of exercising the move it prevents.
  it('does not offer give on a row the party already holds -- which is every row it can show', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('wheel-lock key')).toBeTruthy())
    expect(screen.queryByRole('button', { name: 'give' })).toBeNull()
  })

  // FINDING 3 (whole-branch review): drop used to fire on one click. From
  // this chair it is irreversible -- the row leaves `PARTY_LEDGER`, and
  // `_may_move` then 403s the give-back -- so the click that does it has to
  // be the second one.
  it('does not drop on the first click', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('wheel-lock key')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'drop' }))
    expect(tableAPI.drop).not.toHaveBeenCalled()
    expect(screen.getByText(/drop wheel-lock key\?/)).toBeTruthy()
  })

  it("drop is this room's only move, and confirming calls tableAPI.drop with the item and its holder", async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('wheel-lock key')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'drop' }))
    fireEvent.click(screen.getByRole('button', { name: 'yes' }))
    await waitFor(() =>
      expect(tableAPI.drop).toHaveBeenCalledWith('p13-home', 'i1', 'hb:p13-home:the-party'),
    )
  })

  it('cancelling puts the row back without dropping anything', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('wheel-lock key')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'drop' }))
    fireEvent.click(screen.getByRole('button', { name: 'cancel' }))
    expect(tableAPI.drop).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'drop' })).toBeTruthy()
  })
})

// FINDING 3 (round 1): every test above hardcoded `useRuns: () => false`, so
// nothing ever exercised the fork itself -- `page.tsx:27` could have read
// `runs !== false` and every test above would still pass.
describe('the Party room, forking on the seat', () => {
  // NIT (round 2): `@/lib/role` is re-mocked per test below via `doMock`
  // without ever being restored, so a test appended after this block would
  // silently inherit whichever value the last one set. `doUnmock` puts the
  // module back to unmocked once this block is done; nothing here runs
  // after it, and nothing that does should have to know this block ran.
  afterAll(() => {
    vi.doUnmock('@/lib/role')
  })

  it('gives the DM their own ledger when runs === true', async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
    const { default: Page } = await import('@/app/c/[campaign]/party/page')
    render(<Page />)
    await waitFor(() => expect(screen.getByText('Carried')).toBeTruthy())
    expect(screen.queryByText('At the table')).toBeNull()
  })

  it('lands an unresolved (in-flight) reader on the player room, not the DM one', async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => null }))
    const { default: Page } = await import('@/app/c/[campaign]/party/page')
    render(<Page />)
    await waitFor(() => expect(screen.getByText('At the table')).toBeTruthy())
    expect(screen.queryByText('Carried')).toBeNull()
  })

  it('lets the DM mark damage inline on a character row', async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
    const { default: Page } = await import('@/app/c/[campaign]/party/page')
    // The re-imported page gets a fresh instance of the hoisted api mock;
    // grab THAT instance, not the one imported at the top of this file.
    const { tableAPI: api } = await import('@/lib/api')
    render(<Page />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    const row = screen.getByText('Vex').closest('li')!
    fireEvent.change(within(row).getByLabelText('hit points'),
      { target: { value: '8' } })
    fireEvent.click(within(row).getByRole('button', { name: 'save' }))
    await waitFor(() => expect(api.writeVitals).toHaveBeenCalledWith(
      'p13-home', 'hb:p13-home:vex', { hp_current: 8 }))
  })

  it('offers the DM no save button until the number actually changes', async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
    const { default: Page } = await import('@/app/c/[campaign]/party/page')
    render(<Page />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(screen.queryByRole('button', { name: 'save' })).toBeNull()
  })

  // FINDING 4: the DM's own roster truncated `qa.mail@example.com` to
  // `qa.mail` -- true FOR A PLAYER, because the server already shapes the
  // value first, but the server hands the DM the real address on purpose,
  // and two players sharing a local part at different domains became
  // indistinguishable on the one screen where the DM most needs to tell
  // them apart. `atTable` stays for `TableParty`; `DmParty` must not call it.
  it("the DM's own roster shows the real address, never truncated to a local part", async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
    const before = characterRows[0].player
    characterRows[0].player = 'qa.mail@example.com'
    try {
      const { default: Page } = await import('@/app/c/[campaign]/party/page')
      render(<Page />)
      await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
      expect(screen.getByText('qa.mail@example.com')).toBeTruthy()
      expect(screen.queryByText('qa.mail')).toBeNull()
    } finally {
      characterRows[0].player = before
    }
  })

  it("the DM's inline HP mark gets a number pad too", async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
    const { default: Page } = await import('@/app/c/[campaign]/party/page')
    render(<Page />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    const row = screen.getByText('Vex').closest('li')!
    expect(within(row).getByLabelText('hit points').getAttribute('inputmode')).toBe('numeric')
  })

  // FINDING 16: nothing ever asked the DM's own screen to look again either --
  // "The table" section IS the surface the DM's pen writes through, so a
  // stale mark there is just as real a lost update as on the player's side.
  describe('refetch on focus (finding 16)', () => {
    it("picks up another writer's change to a character's HP on window focus", async () => {
      vi.resetModules()
      vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
      const { default: Page } = await import('@/app/c/[campaign]/party/page')
      render(<Page />)
      await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
      const before = characterRows[0].vitals.hp_current
      characterRows[0].vitals.hp_current = 3
      try {
        fireEvent(window, new Event('focus'))
        const row = screen.getByText('Vex').closest('li')!
        await waitFor(() =>
          expect((within(row).getByLabelText('hit points') as HTMLInputElement).value).toBe('3'))
      } finally {
        characterRows[0].vitals.hp_current = before
      }
    })

    // THE ONE MOST LIKELY TO BE SKIPPED: a DM mid-typing a mark on one
    // character must not have it erased because a focus refetch landed while
    // the OTHER character's row changed underneath it.
    it('does not clobber a DM mark that has not been saved yet', async () => {
      vi.resetModules()
      vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
      const { default: Page } = await import('@/app/c/[campaign]/party/page')
      const { tableAPI: api } = await import('@/lib/api')
      render(<Page />)
      await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
      const row = screen.getByText('Vex').closest('li')!
      fireEvent.change(within(row).getByLabelText('hit points'), { target: { value: '5' } })
      expect(within(row).getByRole('button', { name: 'save' })).toBeTruthy()

      // `writeVitals` IS ONE SHARED MOCK FOR THE WHOLE FILE (like `drop`'s
      // own comment above notes for a different call) -- an earlier test in
      // this same describe block already called it once, so the assertion
      // below has to be "no NEW call", not "never called".
      const writeCallsBefore = (api.writeVitals as ReturnType<typeof vi.fn>).mock.calls.length
      const callsBefore = (api.characters as ReturnType<typeof vi.fn>).mock.calls.length
      const before = characterRows[0].vitals.hp_current
      characterRows[0].vitals.hp_current = 3
      try {
        fireEvent(window, new Event('focus'))
        await waitFor(() =>
          expect((api.characters as ReturnType<typeof vi.fn>).mock.calls.length)
            .toBeGreaterThan(callsBefore))
        await waitFor(() => expect(screen.getByText('Mira')).toBeTruthy())
        expect((within(row).getByLabelText('hit points') as HTMLInputElement).value).toBe('5')
        expect(within(row).getByRole('button', { name: 'save' })).toBeTruthy()
        expect((api.writeVitals as ReturnType<typeof vi.fn>).mock.calls.length)
          .toBe(writeCallsBefore)
      } finally {
        characterRows[0].vitals.hp_current = before
      }
    })
  })
})

// QA finding 3/14: with the backend unreachable, this room used to render the
// raw error AND both empty states -- "Nobody has a seat at this table yet."
// and "The party is carrying nothing." -- alongside it. Both sentences are
// false: there are five seats and a haul. A room that failed to load must not
// assert either. These tests fail against the pre-fix code because `failed`
// and the empty-state renders were independent of each other.
describe('the Party room, when the table failed to load', () => {
  afterAll(() => {
    vi.doUnmock('@/lib/api')
    vi.doUnmock('@/lib/role')
  })

  it("does not tell a player their table is empty when the load rejected -- it says the request failed", async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => false }))
    vi.doMock('@/lib/api', async (orig) => {
      const real = await orig<typeof import('@/lib/api')>()
      return {
        describeFailure: real.describeFailure,
        tableAPI: {
          seats: vi.fn(async () => { throw new TypeError('Failed to fetch') }),
          inventory: vi.fn(async () => { throw new TypeError('Failed to fetch') }),
          characters: vi.fn(async () => { throw new TypeError('Failed to fetch') }),
          partyId: () => 'hb:p13-home:the-party',
          give: vi.fn(async () => ({})),
          drop: vi.fn(async () => ({})),
        },
      }
    })
    const { default: Page } = await import('@/app/c/[campaign]/party/page')
    render(<Page />)

    await waitFor(() =>
      expect(screen.getByText(/couldn.t reach the table/i)).toBeTruthy(),
    )
    // THE FALSE SENTENCES MUST BE ABSENT, not merely outnumbered by the error.
    // A room showing both would still pass a weaker "the error is present"
    // assertion -- which is exactly today's bug.
    expect(screen.queryByText('Nobody has a seat at this table yet.')).toBeNull()
    expect(screen.queryByText('The party is carrying nothing.')).toBeNull()
    // AND NOT THE RAW JS TYPE NAME EITHER (QA finding 2/13).
    expect(screen.queryByText(/TypeError/)).toBeNull()
  })

  it("does the same for the DM's own ledger", async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
    vi.doMock('@/lib/api', async (orig) => {
      const real = await orig<typeof import('@/lib/api')>()
      return {
        describeFailure: real.describeFailure,
        tableAPI: {
          inventory: vi.fn(async () => { throw new TypeError('Failed to fetch') }),
          characters: vi.fn(async () => { throw new TypeError('Failed to fetch') }),
          partyId: () => 'hb:p13-home:the-party',
          give: vi.fn(async () => ({})),
          writeVitals: vi.fn(async () => ({})),
        },
      }
    })
    const { default: Page } = await import('@/app/c/[campaign]/party/page')
    render(<Page />)

    await waitFor(() =>
      expect(screen.getByText(/couldn.t reach the table/i)).toBeTruthy(),
    )
    expect(screen.queryByText('No characters yet.')).toBeNull()
    expect(screen.queryByText('Nobody is carrying anything.')).toBeNull()
    expect(screen.queryByText(/TypeError/)).toBeNull()
  })
})

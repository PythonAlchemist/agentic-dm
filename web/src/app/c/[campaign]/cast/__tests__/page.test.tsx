// @vitest-environment jsdom
/**
 * The room that did not exist: everyone the table has met.
 *
 * Covers the two guarantees the fix-round review found untested: the alias
 * is the only name that ever appears, and the provenance mark reads `plane`
 * (where the FIGURE came from), never `as_name` (a property of the reveal,
 * not of the figure) -- see the page's own docstring for the full ruling.
 * Also covers the N-safe grid at both ends: one member and nine.
 */
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { CastMember } from '@/lib/api'

let castRows: CastMember[] = []

vi.mock('next/navigation', () => ({
  useParams: () => ({ campaign: 'p13-home' }),
}))

vi.mock('@/lib/api', async (orig) => {
  const real = await orig<typeof import('@/lib/api')>()
  return {
    ...real,
    tableAPI: {
      ...real.tableAPI,
      cast: async () => ({ cast: castRows }),
      // MOCKED SO THE REAL `Shell` DOES NOT REACH THE NETWORK. This file
      // mounts the page whole, `Shell` included, and `Shell` asks `whoami`
      // for the nav. Unmocked that is a live fetch which rejects after the
      // jsdom environment is torn down, and vitest reports the rejection as
      // an unhandled error and exits 1 -- intermittently, on timing alone.
      whoami: async () => ({ identified: true, role: 'player', reader: 'kira' }),
      assetURL: (id: string) => `https://assets.test/${id}`,
    },
  }
})

import CastPage from '@/app/c/[campaign]/cast/page'

function member(over: Partial<CastMember>): CastMember {
  return {
    id: 'e-1',
    name: 'Enna',
    kind: 'npc',
    as_name: '',
    at_session: '',
    blurb: '',
    portrait: '',
    plane: 'canon',
    ...over,
  }
}

describe('Cast', () => {
  it('shows only the alias a member was met under, never the true name', async () => {
    // The payload itself never carries the true name -- `cast_for` resolves
    // it server-side -- so this pins the frontend half of that guarantee:
    // rendering `name` as given, never reconstructing it from `as_name` or
    // anything else.
    castRows = [
      member({ id: 'e-coachman', name: 'the coachman', as_name: 'the coachman' }),
    ]
    render(<CastPage />)
    expect(await screen.findByText('the coachman')).toBeTruthy()
    expect(screen.queryByText(/rictavio/i)).toBeNull()
  })

  it('marks a campaign-plane member YOURS and a canon one BOOK, from plane, not as_name', async () => {
    // Both rows carry the SAME `as_name` (aliased) so a regression back to
    // reading `as_name` for provenance -- the exact bug this round fixed --
    // would print the same mark on both instead of one of each.
    castRows = [
      member({ id: 'e-yours', name: 'Ireena', plane: 'campaign', as_name: 'the wanderer' }),
      member({ id: 'e-book', name: 'Ismark', plane: 'canon', as_name: 'the wanderer' }),
    ]
    render(<CastPage />)
    await screen.findByText('Ireena')
    expect(screen.getByText(/YOURS/)).toBeTruthy()
    expect(screen.getByText(/BOOK/)).toBeTruthy()
  })

  it('asserts nothing when the graph never recorded a plane', async () => {
    // `CAST_PLAYER` selects `coalesce(e.plane, '') AS plane`, so '' is a real
    // row the query author anticipated. Mapping it to BOOK stamps "a published
    // book says this" on a figure whose origin nobody knows -- and `Tonight`
    // already renders no mark for exactly this case, so the two rooms that
    // exist to agree would disagree.
    castRows = [member({ id: 'e-unknown', name: 'Nobody knows', plane: '' })]
    render(<CastPage />)
    await screen.findByText('Nobody knows')
    expect(screen.queryByText(/BOOK/)).toBeNull()
    expect(screen.queryByText(/YOURS/)).toBeNull()
  })

  it('renders a cast of one', async () => {
    castRows = [member({ id: 'e-solo', name: 'Solo' })]
    render(<CastPage />)
    expect(await screen.findByText('Solo')).toBeTruthy()
  })

  it('renders a cast of nine, wrapping rather than truncating', async () => {
    castRows = Array.from({ length: 9 }, (_, i) =>
      member({ id: `e-${i}`, name: `Member ${i}` }),
    )
    render(<CastPage />)
    for (const row of castRows) {
      expect(await screen.findByText(row.name)).toBeTruthy()
    }
  })
})

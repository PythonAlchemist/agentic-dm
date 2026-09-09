// @vitest-environment jsdom
/**
 * Which nav tab lights up under a map, sat in by a DM or a player.
 *
 * THIS FILE HAD NO ROLE AWARENESS AT ALL before this test -- `section="play"`
 * was hardcoded, a DM's own tab, so a player following a map link saw
 * nothing selected in their own nav. `useRuns` is gated on `runs === true`,
 * never truthiness, because the in-flight `null` while the seat is unknown
 * must land a reader on the narrower, player-safe tab -- not the DM's, and
 * not a flash of one followed by the other.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('next/navigation', () => ({
  useParams: () => ({ campaign: 'p13-home', id: 'm1' }),
}))

let runs: boolean | null = null
vi.mock('@/lib/role', () => ({ useRuns: () => runs }))

vi.mock('@/components/product/Shell', () => ({
  Shell: ({
    section,
    children,
  }: {
    section?: string
    children: React.ReactNode
  }) => (
    <div data-testid="shell" data-section={section}>
      {children}
    </div>
  ),
}))

vi.mock('@/lib/api', () => ({
  tableAPI: {
    maps: async () => ({ maps: [] }),
    pins: async () => ({ pins: [], as_player: false }),
    assetURL: (id: string) => `/asset/${id}`,
  },
}))

import MapPage from '@/app/c/[campaign]/m/[id]/page'

describe('the section a map page hands its own Shell', () => {
  it('keeps the DM on the play tab', async () => {
    runs = true
    render(<MapPage />)
    await waitFor(() =>
      expect(screen.getByTestId('shell').dataset.section).toBe('play'),
    )
  })

  it('gives a non-DM the maps tab', async () => {
    runs = false
    render(<MapPage />)
    await waitFor(() =>
      expect(screen.getByTestId('shell').dataset.section).toBe('maps'),
    )
  })

  it('lands an unresolved seat on the maps tab, not the DM one', async () => {
    // `null` is "not known yet", not "player" -- but the tab offered while it
    // resolves must be the narrower one, so failing closed here means the
    // player's view, never the DM's.
    runs = null
    render(<MapPage />)
    expect(screen.getByTestId('shell').dataset.section).toBe('maps')
  })
})

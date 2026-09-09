// @vitest-environment jsdom
/**
 * Which nav tab lights up under an entity, read from a DM's chair or a
 * player's.
 *
 * THIS ROUTE HARDCODED `section="library"` -- a tab a player's nav does not
 * contain -- so a player following any Cast card or any learned row in the
 * Journal landed on a page with nothing selected. That is not an edge: those
 * two rooms are where a player's clicks come from, so it is their most common
 * landing. `useRuns` is gated on `runs === true`, never truthiness, because
 * the in-flight `null` while the seat is unknown must land on the narrower,
 * player-safe tab -- the same idiom `m/[id]` follows.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('next/navigation', () => ({
  useParams: () => ({ campaign: 'p13-home', id: 'cos%3Aireena' }),
  useRouter: () => ({ push: vi.fn() }),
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

vi.mock('@/components/product/EntityProfile', () => ({
  EntityProfile: () => <div>the profile</div>,
}))

vi.mock('@/lib/api', () => ({
  labAPI: { entity: async () => ({ entity_id: 'cos:ireena', name: 'Ireena' }) },
}))

import EntityPage from '@/app/c/[campaign]/e/[id]/page'

describe('the section an entity page hands its own Shell', () => {
  it('keeps the DM on the Library tab', async () => {
    runs = true
    render(<EntityPage />)
    await waitFor(() =>
      expect(screen.getByTestId('shell').dataset.section).toBe('library'),
    )
  })

  it('gives a non-DM the Cast tab, which is the room they came from', async () => {
    runs = false
    render(<EntityPage />)
    await waitFor(() =>
      expect(screen.getByTestId('shell').dataset.section).toBe('cast'),
    )
  })

  it('lands an unresolved seat on Cast, not on the DM tab', () => {
    // `null` is "not known yet", not "player" -- but the tab offered while it
    // resolves must be the narrower one, so failing closed here means the
    // player's view, never the DM's.
    runs = null
    render(<EntityPage />)
    expect(screen.getByTestId('shell').dataset.section).toBe('cast')
  })
})

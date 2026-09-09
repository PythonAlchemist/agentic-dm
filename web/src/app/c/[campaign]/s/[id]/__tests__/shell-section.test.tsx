// @vitest-environment jsdom
/**
 * Which nav tab lights up under a scene, read from a DM's chair or a
 * player's.
 *
 * ITS OWN FILE, BESIDE `page.test.tsx`. That file mounts the real `Shell` on
 * purpose -- it is about the reading column and the DM's rail -- and this one
 * needs `Shell` replaced by a probe to read the prop it is handed. Two
 * different mock shapes for one module cannot live in one file, and the
 * cheaper of the two answers is the one that got its own.
 *
 * THIS ROUTE HARDCODED `section="library"` -- a DM tab a player's nav does not
 * contain -- so a player following a scene row out of the reshaped Journal
 * landed with nothing selected. `log` is the player's own name for the room
 * those links come from. `runs === true`, never truthiness: the in-flight
 * `null` must land on the narrower tab, the idiom `m/[id]` set.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('next/navigation', () => ({
  useParams: () => ({ campaign: 'p13-home', id: 'cos%3Athe-thing' }),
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

// THE SECTION FETCH FAILS ON PURPOSE. The tab is decided before any of the
// scene arrives, so the reading column is not what is under test here -- and
// a refusal renders the one paragraph this page draws with no section at all.
vi.mock('@/lib/api', async (orig) => {
  const real = await orig<typeof import('@/lib/api')>()
  return {
    ...real,
    labAPI: {
      ...real.labAPI,
      section: vi.fn().mockRejectedValue(new Error('404')),
    },
    tableAPI: {
      ...real.tableAPI,
      whoami: vi.fn().mockResolvedValue({ reader: '', role: '', identified: false }),
      revealed: vi.fn().mockResolvedValue({ revealed: [] }),
    },
  }
})

import SectionPage from '@/app/c/[campaign]/s/[id]/page'

describe('the section a scene page hands its own Shell', () => {
  it('keeps the DM on the Library tab', async () => {
    runs = true
    render(<SectionPage />)
    await waitFor(() =>
      expect(screen.getByTestId('shell').dataset.section).toBe('library'),
    )
  })

  it('gives a non-DM the Journal tab, which is the room they came from', async () => {
    runs = false
    render(<SectionPage />)
    await waitFor(() =>
      expect(screen.getByTestId('shell').dataset.section).toBe('log'),
    )
  })

  it('lands an unresolved seat on the Journal, not on the DM tab', () => {
    runs = null
    render(<SectionPage />)
    expect(screen.getByTestId('shell').dataset.section).toBe('log')
  })
})

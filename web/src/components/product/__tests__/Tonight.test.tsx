// @vitest-environment jsdom
/**
 * The room you open on a Thursday.
 *
 * Mocks below use the REAL shapes from `@/lib/api` (`Sitting`, `SessionRow`,
 * `LogNight`, `Held`, `MapRow`) rather than the brief's illustrative ones --
 * `tableAPI.inventory` rows carry `name`, not `item`, for one example, and a
 * mock built on the wrong field would pass by accident or fail for the wrong
 * reason.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/api', () => ({
  tableAPI: {
    sittings: async () => ({
      sittings: [
        {
          id: 's1',
          on: 'Thursday Sep 11, 7pm',
          note: 'Back aboard the Jolly Pelican.',
          yes: [],
          no: [],
          maybe: [],
          seated: 0,
          unanswered: 0,
        },
      ],
    }),
    sessions: async () => ({
      sessions: [
        {
          id: 'hb:p:session-5',
          number: 5,
          title: 'Ice and iron',
          status: 'played',
          held_on: '',
          planned: 0,
          covered: 0,
        },
        {
          id: 'hb:p:session-4',
          number: 4,
          title: 'The Silence breaks',
          status: 'played',
          held_on: '',
          planned: 0,
          covered: 0,
        },
      ],
    }),
    log: async () => ({
      log: [{ number: 5, title: 'Ice and iron', held_on: '', learned: [] }],
    }),
    inventory: async () => ({
      held: [
        {
          item_id: 'i1',
          name: 'wheel-lock key',
          plane: 'book',
          since_session: 's4',
          note: '',
          holder: 'the party',
        },
      ],
    }),
    maps: async () => ({
      maps: [{ id: 'm1', name: 'The Jolly Pelican', place_id: '', place: '', asset_id: '', origin: '' }],
    }),
  },
}))

import { Tonight } from '@/components/product/Tonight'

describe('Tonight', () => {
  it('shows an evening on the table', async () => {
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

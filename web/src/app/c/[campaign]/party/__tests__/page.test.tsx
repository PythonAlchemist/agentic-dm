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

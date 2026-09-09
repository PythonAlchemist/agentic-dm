// @vitest-environment jsdom
/**
 * What the table is carrying, and who is at it.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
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
    search: vi.fn(async () => ({ found: [] })),
  },
}))

import { tableAPI } from '@/lib/api'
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

  // FINDING 4: a button that merely EXISTS proved nothing -- the DM's own
  // "hand over" button matched this same `/give/i` regex before the role
  // fork existed at all. This exercises the actual write: click give, choose
  // the party (the one destination `search={false}` offers), and check what
  // `tableAPI.give` was actually called with.
  it('clicking give and choosing the party calls tableAPI.give with the party as the destination', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('wheel-lock key')).toBeTruthy())

    fireEvent.click(screen.getByRole('button', { name: 'give' }))
    const partyOption = await screen.findByRole('button', { name: /the party/i })
    fireEvent.click(partyOption)

    await waitFor(() =>
      expect(tableAPI.give).toHaveBeenCalledWith('p13-home', 'i1', 'hb:p13-home:the-party'),
    )
  })

  // The give picker offers exactly one destination, chosen by name, not by
  // typing a query that could surface something `_may_move` would refuse.
  it('the give picker has no search box to type a refusable destination into', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('wheel-lock key')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'give' }))
    await screen.findByRole('button', { name: /the party/i })
    expect(screen.queryByRole('textbox')).toBeNull()
  })
})

// FINDING 3: every test above hardcoded `useRuns: () => false`, so nothing
// ever exercised the fork itself -- `page.tsx:27` could have read
// `runs !== false` and every test above would still pass.
describe('the Party room, forking on the seat', () => {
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
})

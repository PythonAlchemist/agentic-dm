// @vitest-environment jsdom
/**
 * QA finding 3/14's family, on Told: "You have told them nothing yet."
 * rendered off `grants.length === 0` alone, so a failed `revealed()` load
 * asserted the DM had told their table nothing -- true or false, the load
 * never actually answered. This test fails against the pre-fix code because
 * that render was never gated on `!failed`.
 */
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('next/navigation', () => ({
  useParams: () => ({ campaign: 'p13-home' }),
}))

vi.mock('@/components/product/Shell', () => ({
  Shell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}))

vi.mock('@/lib/api', async (orig) => {
  const real = await orig<typeof import('@/lib/api')>()
  return {
    ...real,
    tableAPI: {
      ...real.tableAPI,
      revealed: vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
      search: vi.fn(async () => ({ found: [] })),
    },
  }
})

import ToldPage from '@/app/c/[campaign]/told/page'

describe('Told, when the load failed', () => {
  it('does not say nothing has been told -- it says the request failed', async () => {
    render(<ToldPage />)
    await screen.findByText(/couldn.t reach the table/i)
    expect(screen.queryByText('You have told them nothing yet.')).toBeNull()
    expect(screen.queryByText(/TypeError/)).toBeNull()
  })
})

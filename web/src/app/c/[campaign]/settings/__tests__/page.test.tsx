// @vitest-environment jsdom
/**
 * QA finding 3/14's family, on Setup: `seats` and the settings load shared
 * one `failed` string, but "Only you." rendered off `seats.length === 0`
 * alone -- so a settings-load failure (which also fails together with a
 * `seats` failure on a real outage) still asserted the table has nobody
 * seated. This test fails against the pre-fix code because that render was
 * never gated on `!failed`.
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
      settings: vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
      seats: vi.fn(async () => ({ seats: [] })),
      books: vi.fn(async () => ({ books: [] })),
    },
  }
})

import SettingsPage from '@/app/c/[campaign]/settings/page'

describe('Setup, when the load failed', () => {
  it('does not say only the DM is seated -- it says the request failed', async () => {
    render(<SettingsPage />)
    await screen.findByText(/couldn.t reach the table/i)
    expect(
      screen.queryByText('Only you. The owner of a table is its DM without being seated.'),
    ).toBeNull()
    expect(screen.queryByText(/TypeError/)).toBeNull()
  })
})

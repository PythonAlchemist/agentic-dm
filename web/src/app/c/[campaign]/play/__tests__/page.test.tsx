// @vitest-environment jsdom
/**
 * QA finding 3/14's family, on Play: the sidebar's "Nothing yet." rendered
 * off `sessions.length === 0` alone, so a failed `sessions()` load asserted a
 * DM had never opened a session -- true or false, the load never actually
 * answered. This test fails against the pre-fix code because that render was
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
    labAPI: {
      ...real.labAPI,
      runningOrder: vi.fn(async () => ({ sections: [] })),
    },
    tableAPI: {
      ...real.tableAPI,
      sessions: vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    },
  }
})

import PlayPage from '@/app/c/[campaign]/play/page'

describe('Play, when the load failed', () => {
  it('does not say there are no sessions -- it says the request failed', async () => {
    render(<PlayPage />)
    await screen.findByText(/couldn.t reach the table/i)
    expect(screen.queryByText('Nothing yet.')).toBeNull()
    expect(screen.queryByText(/TypeError/)).toBeNull()
  })
})

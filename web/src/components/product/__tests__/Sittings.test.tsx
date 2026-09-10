// @vitest-environment jsdom
/**
 * The RSVP buttons on a proposed evening.
 *
 * `mine` IS THE ONLY SOURCE OF TRUTH FOR WHICH BUTTON IS PRESSED. The server
 * reads the seat and never tells a player which button they clicked -- it
 * tells them what their own answer now is, and the buttons have to re-derive
 * "pressed" from that on every render rather than remembering a click. A
 * stale closure over the answer just given would make case 4 below fail
 * silently: the button that looks pressed would be the one last clicked, not
 * the one the server actually recorded.
 *
 * MOCKS ARE TYPED THROUGH A FACTORY, following `Tonight.test.tsx` -- a
 * `Partial<Sitting>` over the real type, so a field renamed in `api.ts`
 * breaks this suite instead of leaving it green over a payload that no
 * longer exists.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { Sitting, Whoami } from '@/lib/api'

// `vi.mock` is hoisted above this file's own top-level declarations, so the
// mutable state the factory closes over has to be created through
// `vi.hoisted` rather than an ordinary `let`/`const` above it.
const state = vi.hoisted(() => ({
  sittingRows: [] as Sitting[],
  sittingsFail: false,
  answerSitting: vi.fn(async (_campaign: string, id: string, answer: string) => {
    state.sittingRows = state.sittingRows.map((s) =>
      s.id === id ? { ...s, mine: answer as Sitting['mine'] } : s,
    )
    return { mine: answer }
  }),
}))

vi.mock('@/lib/api', async (orig) => {
  const real = await orig<typeof import('@/lib/api')>()
  return {
    ...real,
    tableAPI: {
      ...real.tableAPI,
      sittings: async () => {
        if (state.sittingsFail) throw new TypeError('Failed to fetch')
        return { sittings: state.sittingRows }
      },
      answerSitting: state.answerSitting,
      propose: vi.fn(),
      withdraw: vi.fn(),
    },
  }
})

import { Sittings } from '@/components/product/Sittings'

function setSittingRows(rows: Sitting[]) {
  state.sittingRows = rows
}
const answerSitting = state.answerSitting

function sitting(over: Partial<Sitting> = {}): Sitting {
  return {
    id: 's1',
    on: 'Thursday Sep 11, 7pm',
    note: '',
    yes: 0,
    no: 0,
    maybe: 0,
    mine: '',
    seated: 5,
    unanswered: 5,
    ...over,
  }
}

const PLAYER: Whoami = { identified: true, role: 'player', reader: 'kira' }
// NOT IDENTIFIED. `Sittings.tsx` hides the RSVP row entirely in this case --
// distinct from a seated player who simply has not answered (mine === '').
const ANONYMOUS: Whoami = { identified: false, role: 'player', reader: '' }

describe('Sittings', () => {
  beforeEach(() => {
    answerSitting.mockClear()
    state.sittingsFail = false
  })

  it('shows aria-pressed=true on the yes button, false on the others, and styles only yes as selected', async () => {
    setSittingRows([sitting({ mine: 'yes' })])
    render(<Sittings campaign="p13-home" who={PLAYER} />)
    const yes = await screen.findByRole('button', { name: 'yes' })
    const maybe = screen.getByRole('button', { name: 'maybe' })
    const no = screen.getByRole('button', { name: 'no' })

    expect(yes.getAttribute('aria-pressed')).toBe('true')
    expect(maybe.getAttribute('aria-pressed')).toBe('false')
    expect(no.getAttribute('aria-pressed')).toBe('false')

    expect(yes.className).toContain('chrome-selected')
    expect(maybe.className).not.toContain('chrome-selected')
    expect(no.className).not.toContain('chrome-selected')
  })

  it('presses none of the three buttons for a seated player who has not answered', async () => {
    setSittingRows([sitting({ mine: '' })])
    render(<Sittings campaign="p13-home" who={PLAYER} />)
    const yes = await screen.findByRole('button', { name: 'yes' })
    const maybe = screen.getByRole('button', { name: 'maybe' })
    const no = screen.getByRole('button', { name: 'no' })

    expect(yes.getAttribute('aria-pressed')).toBe('false')
    expect(maybe.getAttribute('aria-pressed')).toBe('false')
    expect(no.getAttribute('aria-pressed')).toBe('false')
  })

  it('draws no RSVP buttons at all for an unidentified reader -- not even unpressed ones', async () => {
    setSittingRows([sitting({ mine: '' })])
    render(<Sittings campaign="p13-home" who={ANONYMOUS} />)
    await screen.findByText('Thursday Sep 11, 7pm')
    expect(screen.queryByRole('button', { name: 'yes' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'maybe' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'no' })).toBeNull()
  })

  it('moves the pressed state when mine changes after a click, rather than caching the click', async () => {
    setSittingRows([sitting({ mine: 'yes' })])
    render(<Sittings campaign="p13-home" who={PLAYER} />)
    const yesBefore = await screen.findByRole('button', { name: 'yes' })
    expect(yesBefore.getAttribute('aria-pressed')).toBe('true')

    fireEvent.click(screen.getByRole('button', { name: 'no' }))
    expect(answerSitting).toHaveBeenCalledWith('p13-home', 's1', 'no')

    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'no' }).getAttribute('aria-pressed')).toBe('true'),
    )
    expect(screen.getByRole('button', { name: 'yes' }).getAttribute('aria-pressed')).toBe('false')
  })

  it('draws the count line and the Bar widths from the numeric fields, not from array lengths', async () => {
    // No `who_said` on this row at all -- the shape a player actually
    // receives -- so a regression back to reading `.who_said.yes.length`
    // would have nothing to read and would break this rather than pass by
    // accident.
    setSittingRows([sitting({ yes: 2, no: 1, maybe: 1, seated: 5, unanswered: 1 })])
    const { container } = render(<Sittings campaign="p13-home" who={PLAYER} />)
    await screen.findByText('2 of 5')

    const segments = container.querySelectorAll('.bg-chrome, .bg-ink-dim, .bg-overlay')
    expect(segments).toHaveLength(3)
    const [yesSeg, maybeSeg, noSeg] = Array.from(segments) as HTMLElement[]
    expect(yesSeg.style.width).toBe('40%')
    expect(maybeSeg.style.width).toBe('20%')
    expect(noSeg.style.width).toBe('20%')
  })

  // QA finding 3/14's family: the initial load used to swallow its own
  // failure (`.catch(() => undefined)`), so "No evenings on the table." rendered
  // as fact whenever the request never answered -- indistinguishable from a
  // table that genuinely proposed nothing. This test fails against the
  // pre-fix code because nothing there ever set `failed` from a read failure.
  it('does not claim no evenings are on the table when the load failed', async () => {
    setSittingRows([])
    state.sittingsFail = true
    render(<Sittings campaign="p13-home" who={PLAYER} />)
    await screen.findByText(/couldn.t reach the table/i)
    expect(screen.queryByText('No evenings on the table.')).toBeNull()
    expect(screen.queryByText(/TypeError/)).toBeNull()
  })
})

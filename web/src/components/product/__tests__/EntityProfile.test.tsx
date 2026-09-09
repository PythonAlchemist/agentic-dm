// @vitest-environment jsdom
/**
 * The dossier every Cast card opens, and the mark that may never appear on it.
 *
 * `◇ INVENTED` IS THE DM'S. `player/reader.py` sends `named_by_book` to a
 * player -- right beside the deliberate `null AS invented` -- so the payload
 * alone cannot stop this component saying "no section of the book says this
 * name" to the people least able to check it. The gate is `runs === true`, and
 * this file is what holds it there: Cast turned this page into an index of
 * doors, so one ungated branch is now reachable from a grid rather than one
 * name at a time.
 *
 * THE PROSE IS TESTED, NOT ONLY THE GLYPH. Both blocks read the same flag, and
 * a fix that gated the mark and forgot the paragraph would leak the identical
 * sentence in body text.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { EntityRead, Whoami } from '@/lib/api'

let seat: Whoami = { identified: true, role: 'player', reader: 'kira' }

vi.mock('@/lib/api', async (orig) => {
  const real = await orig<typeof import('@/lib/api')>()
  return {
    ...real,
    tableAPI: {
      ...real.tableAPI,
      whoami: async () => seat,
      portraits: async () => ({ portraits: [] }),
      revealed: async () => ({ revealed: [] }),
      assetURL: (id: string) => `https://assets.test/${id}`,
    },
  }
})

import { EntityProfile } from '@/components/product/EntityProfile'

/** A revealed, canon-plane figure the book never names -- the exact row that
 *  reached a player through the Cast grid. */
function entity(over: Partial<EntityRead> = {}): EntityRead {
  return {
    entity_id: 'e-side-room',
    name: 'Side Room 2',
    kind: 'place',
    plane: 'canon',
    named_by_book: false,
    role: null,
    invented: [],
    labels: ['Place'],
    own_section: null,
    named_in: [],
    connections: [],
    ...over,
  }
}

const PROSE = /No section of the book says this name/

describe('the invented mark on a dossier', () => {
  beforeEach(() => {
    seat = { identified: true, role: 'player', reader: 'kira' }
  })

  it('is never shown to a player, in either the mark or the prose', async () => {
    render(<EntityProfile entity={entity()} campaign="p13-home" />)
    // Waits for the seat to arrive, so this cannot pass merely by asserting
    // against the in-flight state.
    await waitFor(() => expect(screen.getByText(/BOOK/)).toBeTruthy())
    expect(screen.queryByText(/INVENTED/)).toBeNull()
    expect(screen.queryByText('◇', { exact: false })).toBeNull()
    expect(screen.queryByText(PROSE)).toBeNull()
    expect(screen.queryByText('not named in the book')).toBeNull()
  })

  it('is shown to the DM, who is who it is addressed to', async () => {
    seat = { identified: true, role: 'dm', reader: 'chris' }
    render(<EntityProfile entity={entity()} campaign="p13-home" />)
    await waitFor(() => expect(screen.getAllByText(/INVENTED/).length).toBe(2))
    expect(screen.getByText(PROSE)).toBeTruthy()
    expect(screen.getByText('not named in the book')).toBeTruthy()
  })

  it('shows a player nothing while the seat is still unknown', async () => {
    // `role.ts` documents `null` as "not known yet", and a mark that renders
    // for a frame and vanishes is the failure this gate is `=== true` for.
    let answer: (who: Whoami) => void = () => {}
    const held = new Promise<Whoami>((resolve) => {
      answer = resolve
    })
    const api = await import('@/lib/api')
    const whoami = vi
      .spyOn(api.tableAPI, 'whoami')
      .mockImplementation(() => held)

    render(<EntityProfile entity={entity()} campaign="p13-home" />)
    expect(screen.queryByText(/INVENTED/)).toBeNull()
    expect(screen.queryByText(PROSE)).toBeNull()

    answer({ identified: true, role: 'dm', reader: 'chris' })
    await waitFor(() => expect(screen.getAllByText(/INVENTED/).length).toBe(2))
    whoami.mockRestore()
  })
})

// @vitest-environment jsdom
/**
 * The name-popout inside the section reader, and the mark that may never
 * reach a player through it.
 *
 * `◇ INVENTED` IS THE DM'S. `player/reader.py` sends `named_by_book` to a
 * player -- right beside the deliberate `null AS invented` -- so the payload
 * alone does not stop `EntityCard` (in `SectionReader.tsx`) from saying "no
 * section of the book says this name" to the people least able to check it.
 * `/lab` is reached by a player too, token in hand, through the same `Door`
 * a DM uses. The gate is `runs === true`, and this file is what holds it
 * there.
 *
 * THE PROSE IS TESTED, NOT ONLY THE GLYPH. Both blocks read the same flag,
 * and a fix that gated the mark and forgot the paragraph would leak the
 * identical sentence in body text.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { SectionRead, Whoami } from '@/lib/api'

let seat: Whoami = { identified: true, role: 'player', reader: 'kira' }

// HOISTED, because `vi.mock`'s factory is itself hoisted above every other
// top-level statement in this file -- a `const` declared below it would still
// be in its temporal dead zone the first time the factory runs.
const { SECTION } = vi.hoisted(() => ({
  SECTION: {
    section_id: 'cos:the-thing',
    describes: null,
    heading: 'The Thing',
    text: 'They pass through Side Room 2 on the way down.',
    plane: 'canon',
    kind: null,
    chapter: 'Chapter One',
    from_canon: [],
    from_yours: [],
    from_context: [],
    invented: [],
    edited: null,
    cites: [],
    connections: [],
    mentions: [
      {
        entity_id: 'e-side-room',
        name: 'Side Room 2',
        kind: null,
        plane: 'canon',
        surface: 'Side Room 2',
      },
    ],
  } satisfies SectionRead,
}))

vi.mock('@/lib/api', async (orig) => {
  const real = await orig<typeof import('@/lib/api')>()
  return {
    ...real,
    tableAPI: {
      ...real.tableAPI,
      whoami: async () => seat,
    },
    labAPI: {
      ...real.labAPI,
      section: vi.fn().mockResolvedValue(SECTION),
      entity: vi.fn().mockResolvedValue({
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
      }),
    },
  }
})

import { SectionReader } from '@/components/SectionReader'

const PROSE = /No section of the book says this name/

async function openThePopout() {
  render(
    <SectionReader
      sectionId="cos:the-thing"
      campaign="p13-home"
      onClose={() => {}}
      onJump={() => {}}
      onFocus={() => {}}
    />,
  )
  const name = await screen.findByTitle('Side Room 2')
  fireEvent.click(name)
}

describe('the invented mark on the section reader popout', () => {
  beforeEach(() => {
    seat = { identified: true, role: 'player', reader: 'kira' }
  })

  it('is never shown to a player, in either the mark or the prose', async () => {
    await openThePopout()
    // Waits for the seat to arrive, so this cannot pass merely by asserting
    // against the in-flight state.
    await waitFor(() => expect(screen.getByText('The book.')).toBeTruthy())
    expect(screen.queryByText('Not named in the book.')).toBeNull()
    expect(screen.queryByText(PROSE)).toBeNull()
  })

  it('is shown to the DM, who is who it is addressed to', async () => {
    seat = { identified: true, role: 'dm', reader: 'chris' }
    await openThePopout()
    await waitFor(() => expect(screen.getByText('Not named in the book.')).toBeTruthy())
    expect(screen.getByText(PROSE)).toBeTruthy()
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

    render(
      <SectionReader
        sectionId="cos:the-thing"
        campaign="p13-home"
        onClose={() => {}}
        onJump={() => {}}
        onFocus={() => {}}
      />,
    )
    const name = await screen.findByTitle('Side Room 2')
    fireEvent.click(name)

    // The popout is open (its "back" control is present) but neither the
    // mark nor the prose has appeared while the seat is unresolved.
    await screen.findByText('back (esc)')
    expect(screen.queryByText('Not named in the book.')).toBeNull()
    expect(screen.queryByText(PROSE)).toBeNull()

    answer({ identified: true, role: 'dm', reader: 'chris' })
    await waitFor(() => expect(screen.getByText(PROSE)).toBeTruthy())
    whoami.mockRestore()
  })
})

// @vitest-environment jsdom
/**
 * The live state IS the room: what changes on a Thursday, plus who last
 * changed it when that was not you.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { CharacterOne, CharacterRow, Vitals } from '@/lib/api'

function vitals(over: Partial<Vitals> = {}): Vitals {
  return {
    hp_current: 20, hp_max: 27, temp: 0, hit_dice_left: 3,
    saves_ok: 0, saves_fail: 0, conditions: [], notes: '', ...over,
  }
}

function row(over: Partial<CharacterRow> = {}): CharacterRow {
  return {
    id: 'hb:p13-home:vex', name: 'Vex', player: 'kira',
    active: true, mine: true, vitals: vitals(), ...over,
  }
}

function full(over: Partial<CharacterOne> = {}): CharacterOne {
  return { ...row(), by: 'kira', at: '2026-09-10T01:00:00+00:00', by_me: true, ...over }
}

let rows: CharacterRow[] = []
let opened: CharacterOne = full()
let who: { reader: string; role: string; identified: boolean } = {
  reader: 'kira', role: 'player', identified: true,
}

vi.mock('next/navigation', () => ({ useParams: () => ({ campaign: 'p13-home' }) }))
vi.mock('@/components/product/Shell', () => ({
  Shell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}))
vi.mock('@/lib/api', () => ({
  tableAPI: {
    characters: async () => ({ characters: rows }),
    character: async () => opened,
    createCharacter: vi.fn(async () => ({ id: 'x', name: 'x', active: true })),
    chooseCharacter: vi.fn(async () => ({ id: 'x', name: 'x' })),
    writeVitals: vi.fn(async () => ({ vitals: vitals() })),
    whoami: async () => who,
  },
}))

import { tableAPI } from '@/lib/api'
import CharacterPage from '@/app/c/[campaign]/character/page'

describe('the Character room', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    rows = [row()]
    opened = full()
    who = { reader: 'kira', role: 'player', identified: true }
  })

  it('shows the active character and its hit points', async () => {
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(screen.getByText('20 / 27')).toBeTruthy()
  })

  it('offers a switcher only when the seat has more than one', async () => {
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(screen.queryByRole('button', { name: 'Vex' })).toBeNull()
  })

  it('switches the active character through the API', async () => {
    rows = [row(), row({ id: 'hb:p13-home:mira', name: 'Mira', active: false })]
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Mira' })).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Mira' }))
    await waitFor(() => expect(tableAPI.chooseCharacter).toHaveBeenCalledWith(
      'p13-home', 'hb:p13-home:mira'))
  })

  it('does not show characters that are not mine in the switcher', async () => {
    rows = [row(), row({ id: 'hb:p13-home:bran', name: 'Bran', player: 'brannock', mine: false })]
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(screen.queryByRole('button', { name: 'Bran' })).toBeNull()
  })

  it('says who last changed the numbers when it was not you', async () => {
    opened = full({ by: 'the-dm', by_me: false })
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByText(/last changed by the-dm/i)).toBeTruthy())
  })

  it('says nothing about the writer when it was you', async () => {
    const { container } = render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(container.textContent).not.toMatch(/last changed/i)
  })

  it('offers to make a character when the seat has none', async () => {
    rows = []
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /make your character/i })).toBeTruthy())
    fireEvent.change(screen.getByLabelText('name'), { target: { value: 'Mira' } })
    fireEvent.change(screen.getByLabelText('max HP'), { target: { value: '9' } })
    fireEvent.click(screen.getByRole('button', { name: /make your character/i }))
    await waitFor(() => expect(tableAPI.createCharacter).toHaveBeenCalledWith(
      'p13-home', 'Mira', 9))
  })

  // FINDING 17: conditions got a 24-char cap in an earlier batch and names
  // got nothing -- a 57-character name was accepted live. The mint form's
  // name input gets a generous cap to match.
  it('caps how long a character name can be typed when minting', async () => {
    rows = []
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /make your character/i })).toBeTruthy())
    expect(screen.getByLabelText('name').getAttribute('maxlength')).toBe('80')
  })

  it('tells an unseated DM the truth instead of a door that 400s', async () => {
    rows = []
    who = { reader: 'the-dm', role: 'dm', identified: true }
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByText(/you run this table/i)).toBeTruthy())
    expect(screen.queryByRole('button', { name: /make your character/i })).toBeNull()
    expect(screen.getByRole('link', { name: /party room/i })).toBeTruthy()
  })

  it('still offers the mint door to a DM who genuinely has a seat', async () => {
    rows = []
    who = { reader: 'the-dm', role: 'player', identified: true }
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /make your character/i })).toBeTruthy())
    expect(screen.queryByText(/you run this table/i)).toBeNull()
  })

  it('still offers the mint door to the open deployment\'s one unidentified reader', async () => {
    rows = []
    who = { reader: '', role: '', identified: false }
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /make your character/i })).toBeTruthy())
    expect(screen.queryByText(/you run this table/i)).toBeNull()
  })

  it('writes a vitals change through the API', async () => {
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    fireEvent.change(screen.getByLabelText('current HP'), { target: { value: '12' } })
    fireEvent.click(screen.getAllByRole('button', { name: 'save' })[0])
    await waitFor(() => expect(tableAPI.writeVitals).toHaveBeenCalledWith(
      'p13-home', 'hb:p13-home:vex', { hp_current: 12 }))
  })

  it('numeric fields get a number pad, not a QWERTY keyboard', async () => {
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    for (const label of ['current HP', 'max HP', 'temp HP', 'hit dice left',
                         'death saves ✓', 'death saves ✗']) {
      expect(screen.getByLabelText(label).getAttribute('inputmode')).toBe('numeric')
    }
  })

  // FINDING 7: the H1 said "Vex" and the switcher, one line over, said
  // "Vex" again beside it -- the same name twice within one line of sight.
  it('the switcher shows only the alternatives, not the active character again', async () => {
    rows = [row(), row({ id: 'hb:p13-home:mira', name: 'Mira', active: false })]
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Mira' })).toBeTruthy())
    // "Vex" appears once -- the H1 -- and never again as a plain span
    // beside the switcher's "Mira" button.
    expect(screen.getAllByText('Vex')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Vex' })).toBeNull()
  })

  // FINDING 5: after the DM marked damage, a player saw the raw stamp
  // ("2026-09-10T15:58:29.732743+00:00") in the one sentence the whole
  // DM-may-move-your-numbers decision obliges the room to show.
  it('says who last changed the numbers in words, not a raw ISO stamp', async () => {
    opened = full({ by: 'the-dm', by_me: false, at: '2026-09-10T15:58:29.732743+00:00' })
    render(<CharacterPage />)
    const line = await screen.findByText(/last changed by the-dm/i)
    expect(line.textContent).not.toMatch(/\d{4}-\d{2}-\d{2}T/)
    // The exact instant survives, one hover away.
    expect(line.getAttribute('title')).toBe('2026-09-10T15:58:29.732743+00:00')
  })

  describe('conditions', () => {
    it('adding a condition already present is a no-op, not a second row', async () => {
      opened = full({ vitals: vitals({ conditions: ['poisoned'] }) })
      render(<CharacterPage />)
      await waitFor(() => expect(screen.getByText('poisoned')).toBeTruthy())
      fireEvent.change(screen.getByLabelText('add condition'), { target: { value: 'poisoned' } })
      fireEvent.keyDown(screen.getByLabelText('add condition'), { key: 'Enter' })
      // Still exactly one chip, and no write was ever sent for the no-op.
      expect(screen.getAllByText('poisoned')).toHaveLength(1)
      expect(tableAPI.writeVitals).not.toHaveBeenCalled()
    })

    it('a differently-cased duplicate does not create a second row either', async () => {
      opened = full({ vitals: vitals({ conditions: ['poisoned'] }) })
      render(<CharacterPage />)
      await waitFor(() => expect(screen.getByText('poisoned')).toBeTruthy())
      fireEvent.change(screen.getByLabelText('add condition'), { target: { value: 'POISONED' } })
      fireEvent.keyDown(screen.getByLabelText('add condition'), { key: 'Enter' })
      expect(screen.getAllByText('poisoned')).toHaveLength(1)
      expect(tableAPI.writeVitals).not.toHaveBeenCalled()
    })

    it('adding a genuinely new condition writes the full list once', async () => {
      opened = full({ vitals: vitals({ conditions: ['poisoned'] }) })
      render(<CharacterPage />)
      await waitFor(() => expect(screen.getByText('poisoned')).toBeTruthy())
      fireEvent.change(screen.getByLabelText('add condition'), { target: { value: 'Prone' } })
      fireEvent.keyDown(screen.getByLabelText('add condition'), { key: 'Enter' })
      await waitFor(() => expect(tableAPI.writeVitals).toHaveBeenCalledWith(
        'p13-home', 'hb:p13-home:vex', { conditions: ['poisoned', 'prone'] }))
    })

    it('removing one condition removes exactly one, leaving the rest', async () => {
      opened = full({ vitals: vitals({ conditions: ['poisoned', 'prone', 'concentrating'] }) })
      render(<CharacterPage />)
      await waitFor(() => expect(screen.getByText('prone')).toBeTruthy())
      fireEvent.click(screen.getByLabelText('clear prone'))
      await waitFor(() => expect(tableAPI.writeVitals).toHaveBeenCalledWith(
        'p13-home', 'hb:p13-home:vex', { conditions: ['poisoned', 'concentrating'] }))
    })

    it('caps how long a condition can be typed', async () => {
      render(<CharacterPage />)
      await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
      expect(screen.getByLabelText('add condition').getAttribute('maxlength')).toBe('24')
    })
  })

  // FINDING 16: the DM marks damage from the Party room and this screen,
  // sitting untouched, keeps showing the old number indefinitely -- nothing
  // ever asks again. A focus event is the cheap fix for the ordinary case:
  // the reader looked away, not typed anything.
  describe('refetch on focus (finding 16)', () => {
    it('picks up a value the DM changed elsewhere when the window regains focus', async () => {
      render(<CharacterPage />)
      await waitFor(() => expect(screen.getByText('20 / 27')).toBeTruthy())

      // The DM marks damage from the Party room while this tab sat idle.
      opened = full({ vitals: vitals({ hp_current: 3 }), by: 'the-dm', by_me: false })
      fireEvent(window, new Event('focus'))

      await waitFor(() => expect(screen.getByText('3 / 27')).toBeTruthy())
      expect(screen.getByText(/last changed by the-dm/i)).toBeTruthy()
    })

    it('also refetches when the tab becomes visible again', async () => {
      render(<CharacterPage />)
      await waitFor(() => expect(screen.getByText('20 / 27')).toBeTruthy())

      opened = full({ vitals: vitals({ hp_current: 7 }) })
      Object.defineProperty(document, 'visibilityState', {
        value: 'visible', configurable: true,
      })
      fireEvent(document, new Event('visibilitychange'))

      await waitFor(() => expect(screen.getByText('7 / 27')).toBeTruthy())
    })

    // THE ONE MOST LIKELY TO BE SKIPPED, AND THE ONE THAT MATTERS MOST: a
    // refetch that clobbers a player's own in-progress edit is worse than
    // the staleness it is meant to fix -- it would silently throw away
    // keystrokes typed mid-fight. The current HP input's typed draft must
    // survive a focus refetch untouched, save button and all, even though
    // the server value underneath it just changed.
    it('does not clobber an unsaved edit when a focus refetch lands mid-type', async () => {
      render(<CharacterPage />)
      await waitFor(() => expect(screen.getByText('20 / 27')).toBeTruthy())

      // The player starts typing a new current-HP value but has not saved.
      fireEvent.change(screen.getByLabelText('current HP'), { target: { value: '4' } })
      expect(screen.getByRole('button', { name: 'save' })).toBeTruthy()

      // The DM marks a DIFFERENT number from the Party room in the meantime.
      opened = full({ vitals: vitals({ hp_current: 3 }), by: 'the-dm', by_me: false })
      fireEvent(window, new Event('focus'))

      // The fetch happened -- the truthful server value is visible elsewhere
      // on the screen -- but the player's own untouched keystrokes are not
      // wiped out by it.
      await waitFor(() => expect(screen.getByText(/last changed by the-dm/i)).toBeTruthy())
      expect((screen.getByLabelText('current HP') as HTMLInputElement).value).toBe('4')
      expect(screen.getByRole('button', { name: 'save' })).toBeTruthy()
      expect(tableAPI.writeVitals).not.toHaveBeenCalled()
    })
  })
})

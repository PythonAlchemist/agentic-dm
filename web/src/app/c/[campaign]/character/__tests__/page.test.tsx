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
})

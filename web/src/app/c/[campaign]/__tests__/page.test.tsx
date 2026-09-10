// @vitest-environment jsdom
/**
 * The one page two people open and see two products.
 *
 * IT HAD NO TEST AT ALL across the branch that rewrote it most. The fork
 * between "What's next" and `Tonight` lives here, as does the ruling that a
 * player keeps the RSVP buttons and the ask box -- a ruling made in a fix
 * round and, until this file, asserted nowhere.
 *
 * IT ALSO PINS WHAT IS NOT ASKED FOR. The running order and the DM's own cast
 * are refused to a player, and firing them anyway spent every player's first
 * load on two 403s printed to the console.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { Whoami } from '@/lib/api'

let seat: Whoami = { identified: true, role: 'player', reader: 'kira' }
let labCalls = 0

vi.mock('next/navigation', () => ({
  useParams: () => ({ campaign: 'p13-home' }),
}))

vi.mock('@/lib/api', async (orig) => {
  const real = await orig<typeof import('@/lib/api')>()
  return {
    ...real,
    tableAPI: {
      ...real.tableAPI,
      whoami: async () => seat,
      sittings: async () => ({
        sittings: [{
          id: 's1', on: 'Thursday Sep 11, 7pm', note: '',
          yes: 0, no: 0, maybe: 0, mine: '', seated: 5, unanswered: 5,
        }],
      }),
      sessions: async () => ({ sessions: [] }),
      log: async () => ({ log: [] }),
      inventory: async () => ({ held: [] }),
      maps: async () => ({ maps: [] }),
      // THE FIFTH LOAD, AND THE ONE THIS FILE FORGOT. Tonight's rail gained a
      // character tile, so `Tonight` now calls `characters` too. Without it the
      // spread above hands back the REAL function, which reaches the network in
      // jsdom -- and these three tests failed in isolation from that day on
      // while the full suite stayed green, because another file's timing hid
      // it. Adding three test files elsewhere was enough to stop hiding it.
      characters: async () => ({ characters: [] }),
    },
    labAPI: {
      ...real.labAPI,
      runningOrder: async () => {
        labCalls += 1
        return { sections: [{
          section_id: 'sec-1', heading: 'The Old Bonegrinder', chapter: 'Ch 6',
          origin: 'canon', skipped: false,
        }] }
      },
      elements: async () => {
        labCalls += 1
        return { elements: [{ entity_id: 'e-1', name: 'Ireena', role: 'burgomaster' }] }
      },
    },
  }
})

import CampaignHome from '@/app/c/[campaign]/page'

describe('a player at the table', () => {
  beforeEach(() => {
    labCalls = 0
    seat = { identified: true, role: 'player', reader: 'kira' }
  })

  it('opens on Tonight, not on the DM prep column', async () => {
    render(<CampaignHome />)
    // BY ROLE, not by text: 'Tonight' is also the player's nav tab, and a
    // heading query is what distinguishes the room from the door to it.
    expect(await screen.findByRole('heading', { name: 'Tonight' })).toBeTruthy()
    expect(screen.queryByText(/What.s next/)).toBeNull()
    expect(screen.queryByText(/your cast/)).toBeNull()
  })

  it('keeps the RSVP buttons -- the only way to answer a proposed evening', async () => {
    render(<CampaignHome />)
    await screen.findByText(/Thursday Sep 11/)
    for (const answer of ['yes', 'maybe', 'no']) {
      expect(screen.getByRole('button', { name: answer })).toBeTruthy()
    }
    // ONE LIST, NOT TWO. The room used to draw its own read-only copy of every
    // evening directly above this one.
    expect(screen.getAllByText(/Thursday Sep 11/).length).toBe(1)
  })

  it('keeps the ask box -- as a gesture now, not a panel on this page', async () => {
    // FINDING 4 (whole-branch review): this used to render inline here AND
    // over the page from `Shell`, so Tonight carried two independent copies.
    // The room keeps the box; it no longer keeps a second one.
    render(<CampaignHome />)
    await screen.findByRole('heading', { name: 'Tonight' })
    expect(screen.queryByPlaceholderText(/burgomaster/)).toBeNull()
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    expect(screen.getByPlaceholderText(/burgomaster/)).toBeTruthy()
    // Retrieval only, and no way to propose an evening: that is the DM's.
    expect(screen.queryByPlaceholderText('another evening')).toBeNull()
  })

  it('asks for none of the DM-only reads', async () => {
    render(<CampaignHome />)
    await screen.findByRole('heading', { name: 'Tonight' })
    await waitFor(() => expect(screen.getByText(/Thursday Sep 11/)).toBeTruthy())
    expect(labCalls).toBe(0)
  })
})

describe('the DM at the same address', () => {
  beforeEach(() => {
    labCalls = 0
    seat = { identified: true, role: 'dm', reader: 'chris' }
  })

  it('opens on the running order and their own cast', async () => {
    render(<CampaignHome />)
    expect(await screen.findByText(/What.s next/)).toBeTruthy()
    expect(await screen.findByText('The Old Bonegrinder')).toBeTruthy()
    expect(screen.getByText('Ireena')).toBeTruthy()
  })

  it('gets no Tonight room, and can propose an evening', async () => {
    render(<CampaignHome />)
    await screen.findByText(/What.s next/)
    expect(screen.queryByRole('heading', { name: 'Tonight' })).toBeNull()
    await waitFor(() =>
      expect(screen.getByPlaceholderText('another evening')).toBeTruthy())
  })
})

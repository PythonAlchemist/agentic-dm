// @vitest-environment jsdom
/**
 * Which chair you are in decides which product you see.
 *
 * BOTH CHAIRS ARE TESTED. This branch moved three tabs and the Lab into the
 * `runs` branch of one ternary and only ever rendered the other half, so a
 * fork that dropped or reordered a DM's doors would have shipped green. The
 * DM's nav is asserted in full and in order, hrefs included: a nav is a
 * promise about which door opens where.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { Whoami } from '@/lib/api'

let seat: Whoami = { identified: true, role: 'player', reader: 'kira' }

vi.mock('@/lib/api', () => ({
  auth: { load: () => {}, onRefused: () => {} },
  // `ask` IS THE OVERLAY'S, and it is never reached: `WhatWeKnow` only calls
  // it once a question has been submitted, and the tests below stop at the
  // box appearing. It is mocked so that a future test which does submit one
  // fails on its assertion rather than on an undefined function.
  tableAPI: {
    whoami: async () => seat,
    ask: async () => ({ passages: [], anchors: [], why: '' }),
  },
}))

import { Shell } from '@/components/product/Shell'

describe('the player nav', () => {
  beforeEach(() => {
    seat = { identified: true, role: 'player', reader: 'kira' }
  })

  it('is the six rooms', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    for (const room of ['Tonight', 'Character', 'Party', 'Cast', 'Journal', 'Maps']) {
      expect(screen.getByText(room)).toBeTruthy()
    }
  })

  it('offers the Character room, and it goes to the character route', async () => {
    // The withholding rationale died with the D&D Beyond dependency: the
    // live state IS the room (2026-09-10 spec), so the door exists.
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Character')).toBeTruthy())
    expect(screen.getByText('Character').getAttribute('href')).toBe(
      '/c/p13-home/character',
    )
  })

  it('shows a player none of the DM rooms and no Lab', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    for (const dmOnly of ['Prep', 'Library', 'Play', 'Told', 'Setup', 'Lab']) {
      expect(screen.queryByText(dmOnly)).toBeNull()
    }
  })

  // QA finding 11/1: a sixth room (Character) pushed "Maps" 47px past a
  // 390px phone screen, unreachable and with no hint it was there. jsdom does
  // no real layout -- `scrollWidth`/`clientWidth` are always 0 -- so the
  // measured proof of the fix lives in the QA session's own browser, not
  // here. What a unit test CAN pin is the shape the fix depends on: the tabs
  // sit inside their OWN scrolling container, not the header, so that
  // container -- never `document.documentElement` -- is the thing that
  // scrolls sideways.
  it('puts all six rooms inside one container that can scroll on its own, not the page', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    const nav = screen.getByText('Tonight').closest('nav')
    expect(nav).toBeTruthy()
    expect(nav?.className).toContain('overflow-x-auto')
    expect(nav?.className).toContain('min-w-0')
    for (const room of ['Tonight', 'Character', 'Party', 'Cast', 'Journal', 'Maps']) {
      expect(nav?.contains(screen.getByText(room))).toBe(true)
    }
  })
})

describe('the DM nav', () => {
  beforeEach(() => {
    seat = { identified: true, role: 'dm', reader: 'chris' }
  })

  it('is seven rooms and the Lab, in that order and at those addresses', async () => {
    render(<Shell campaign="p13-home" section="prep"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Prep')).toBeTruthy())

    const wanted: [string, string][] = [
      ['Prep', '/c/p13-home'],
      ['Log', '/c/p13-home/log'],
      ['Party', '/c/p13-home/party'],
      ['Library', '/c/p13-home/library'],
      ['Play', '/c/p13-home/play'],
      ['Told', '/c/p13-home/told'],
      ['Setup', '/c/p13-home/settings'],
      ['Lab', '/lab'],
    ]
    for (const [label, href] of wanted) {
      expect(screen.getByRole('link', { name: label }).getAttribute('href')).toBe(href)
    }

    // IN ORDER, not merely present. 'Table' is the masthead link home and
    // leads the row; everything after it is the nav this asserts.
    const order = screen
      .getAllByRole('link')
      .map((link) => link.textContent)
    expect(order).toEqual(['Table', ...wanted.map(([label]) => label)])
  })

  it('marks the room you are in, and only that one', async () => {
    render(<Shell campaign="p13-home" section="library"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Library')).toBeTruthy())
    // The selected tab gains weight as well as lightness -- `CHROME.selected`
    // -- so it stays legible with the colour removed.
    expect(screen.getByText('Library').className).toContain('chrome-selected')
    expect(screen.getByText('Prep').className).not.toContain('chrome-selected')
  })

  it('offers the DM none of the player-only labels', async () => {
    render(<Shell campaign="p13-home" section="prep"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Prep')).toBeTruthy())
    // 'Tonight' and 'Cast' are the player's names for rooms a DM reaches by
    // other doors; 'Journal' is the player's name for Log; 'Maps' is the
    // player's index onto rooms a DM reaches through Play.
    for (const playerOnly of ['Tonight', 'Cast', 'Journal', 'Maps']) {
      expect(screen.queryByText(playerOnly)).toBeNull()
    }
  })

  // QA finding 12: the DM's nine (Table, seven tabs, Lab) overflowed a 390px
  // phone by 59px before this branch touched anything. The fix is one nav for
  // both chairs, so the DM's seven room tabs get the same scrolling container
  // the player's six do -- 'Table' (the masthead link) and 'Lab' stay outside
  // it deliberately, always visible, never part of the scroll.
  it('puts the seven DM tabs in the same scrolling container the player gets', async () => {
    render(<Shell campaign="p13-home" section="prep"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Prep')).toBeTruthy())
    const nav = screen.getByText('Prep').closest('nav')
    expect(nav).toBeTruthy()
    expect(nav?.className).toContain('overflow-x-auto')
    for (const room of ['Prep', 'Log', 'Party', 'Library', 'Play', 'Told', 'Setup']) {
      expect(nav?.contains(screen.getByText(room))).toBe(true)
    }
    expect(nav?.contains(screen.getByText('Table'))).toBe(false)
    expect(nav?.contains(screen.getByText('Lab'))).toBe(false)
  })
})

// FINDING 5 (whole-branch review): `AskOverlay` was tested in isolation, with
// `WhatWeKnow` mocked out, and `Shell.test.tsx` was extended only for the Maps
// tab -- so deleting the one line in `Shell` that mounts the overlay left all
// 145 frontend tests green. That line IS the task: "a gesture, not a place"
// means the box is reachable from every screen this frame wraps, which is a
// claim about `Shell`, not about `AskOverlay`.
describe('the ask box, as a gesture over every room', () => {
  beforeEach(() => {
    seat = { identified: true, role: 'player', reader: 'kira' }
  })

  it('opens over whatever room is on screen when the gesture is made', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    // Not mounted until asked for -- the frame carries the listener, not a panel.
    expect(screen.queryByPlaceholderText(/burgomaster/)).toBeNull()

    fireEvent.keyDown(window, { key: 'k', metaKey: true })

    // The real `WhatWeKnow`, not a stand-in: the point of the assertion is
    // that `Shell` reaches the actual box.
    expect(screen.getByPlaceholderText(/burgomaster/)).toBeTruthy()
    expect(screen.getByText(/quoted, not generated/i)).toBeTruthy()
  })

  it('gives a DM the same gesture', async () => {
    seat = { identified: true, role: 'dm', reader: 'chris' }
    render(<Shell campaign="p13-home" section="prep"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Prep')).toBeTruthy())
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    expect(screen.getByPlaceholderText(/burgomaster/)).toBeTruthy()
  })

  it('mounts nothing without a campaign, because there is nothing to ask about', () => {
    // `/lab` and the campaign list sit in this frame with no slug; an ask box
    // there would have no table whose memory to search.
    render(<Shell section="prep"><div /></Shell>)
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    expect(screen.queryByPlaceholderText(/burgomaster/)).toBeNull()
  })
})

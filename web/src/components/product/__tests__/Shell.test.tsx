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
import { render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { Whoami } from '@/lib/api'

let seat: Whoami = { identified: true, role: 'player', reader: 'kira' }

vi.mock('@/lib/api', () => ({
  auth: { load: () => {}, onRefused: () => {} },
  tableAPI: { whoami: async () => seat },
}))

import { Shell } from '@/components/product/Shell'

describe('the player nav', () => {
  beforeEach(() => {
    seat = { identified: true, role: 'player', reader: 'kira' }
  })

  it('is the five rooms', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    for (const room of ['Tonight', 'Party', 'Cast', 'Journal', 'Maps']) {
      expect(screen.getByText(room)).toBeTruthy()
    }
  })

  it('offers no Character room while it cannot be read', async () => {
    // Character is blocked on ddb-mcp reading a full sheet: 4 of 5 of this
    // table's D&D Beyond characters are private, and the authenticated scrape
    // returns race, class and abilities only. A nav item leading to a room
    // that fails for most of the table is worse than none.
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    expect(screen.queryByText('Character')).toBeNull()
  })

  it('shows a player none of the DM rooms and no Lab', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    for (const dmOnly of ['Prep', 'Library', 'Play', 'Told', 'Setup', 'Lab']) {
      expect(screen.queryByText(dmOnly)).toBeNull()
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
})

// @vitest-environment jsdom
/**
 * Which chair you are in decides which product you see.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/api', () => ({
  auth: { load: () => {}, onRefused: () => {} },
  tableAPI: { whoami: async () => ({ identified: true, role: 'player', reader: 'kira' }) },
}))

import { Shell } from '@/components/product/Shell'

describe('the player nav', () => {
  it('is the four rooms', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    for (const room of ['Tonight', 'Party', 'Cast', 'Journal']) {
      expect(screen.getByText(room)).toBeTruthy()
    }
  })

  it('offers no Character or Maps room while they cannot be read', async () => {
    // Character is blocked on ddb-mcp reading a full sheet: 4 of 5 of this
    // table's D&D Beyond characters are private, and the authenticated scrape
    // returns race, class and abilities only. Maps has no index route yet.
    // A nav item leading to a room that fails or 404s is worse than none.
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    expect(screen.queryByText('Character')).toBeNull()
    expect(screen.queryByText('Maps')).toBeNull()
  })

  it('shows a player none of the DM rooms and no Lab', async () => {
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Tonight')).toBeTruthy())
    for (const dmOnly of ['Prep', 'Library', 'Play', 'Told', 'Setup', 'Lab']) {
      expect(screen.queryByText(dmOnly)).toBeNull()
    }
  })
})

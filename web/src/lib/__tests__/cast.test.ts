/**
 * The cast call. Thin, but the shape is the contract the rooms are written
 * against -- every field the Cast room reads, `plane` included -- so it is
 * worth pinning.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

function withStorage() {
  const store = new Map<string, string>()
  vi.stubGlobal('window', {
    location: { protocol: 'http:', hostname: 'localhost' },
    localStorage: {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
    },
  })
}

describe('the cast call', () => {
  beforeEach(() => {
    vi.resetModules()
    vi.unstubAllGlobals()
    withStorage()
  })
  afterEach(() => vi.unstubAllGlobals())

  it('asks for one campaign and returns its rows', async () => {
    const seen: string[] = []
    vi.stubGlobal('fetch', async (url: string) => {
      seen.push(url)
      return new Response(
        JSON.stringify({
          cast: [{
            id: 'e-1', name: 'the coachman', kind: 'npc',
            as_name: 'the coachman', at_session: 's1', blurb: '', portrait: '',
            // WHERE THE FIGURE CAME FROM. Not `as_name`: the Cast room draws
            // its provenance mark from this field, so a fixture without it
            // pins a payload the room cannot actually read.
            plane: 'canon',
          }],
        }),
        { status: 200 },
      )
    })
    const { tableAPI } = await import('@/lib/api')
    const got = await tableAPI.cast('p13-home')
    expect(seen[0]).toContain('/table/cast?campaign=p13-home')
    expect(got.cast[0].name).toBe('the coachman')
  })

  it('returns the plane the room marks provenance from', async () => {
    // `plane` joined the payload in the last fix round and this fixture did
    // not follow it. The Cast room reads exactly this field to decide YOURS,
    // BOOK or -- when it is empty -- no mark at all.
    vi.stubGlobal('fetch', async () =>
      new Response(
        JSON.stringify({
          cast: [{
            id: 'e-1', name: 'Ireena', kind: 'npc', as_name: '',
            at_session: 's1', blurb: '', portrait: '', plane: 'campaign',
          }],
        }),
        { status: 200 },
      ))
    const { tableAPI } = await import('@/lib/api')
    const got = await tableAPI.cast('p13-home')
    expect(got.cast[0].plane).toBe('campaign')
  })
})

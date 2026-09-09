/**
 * The two calls the rooms need. Thin, but the shape is the contract the rooms
 * are written against, so it is worth pinning.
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

  it('closes a session by naming it, not by guessing which is current', async () => {
    let body: unknown = null
    vi.stubGlobal('fetch', async (_url: string, init: RequestInit) => {
      body = JSON.parse(String(init.body))
      return new Response(JSON.stringify({ closed: 1 }), { status: 200 })
    })
    const { tableAPI } = await import('@/lib/api')
    await tableAPI.closeSession('p13-home', 'hb:p13-home:session-4')
    expect(body).toEqual({ campaign: 'p13-home', session: 'hb:p13-home:session-4' })
  })
})

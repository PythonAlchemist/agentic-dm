/**
 * QA findings 2/13: every room's `.catch` used to strip a leading "Error: "
 * off `String(error)` and print the rest, which does nothing for a
 * `TypeError` -- what a rejected `fetch` throws when the browser never
 * reached the server at all. So a dropped connection surfaced the literal
 * "TypeError: Failed to fetch" to a player, while a real server refusal (a
 * plain `Error` this codebase throws on purpose, with a message worth
 * reading) rendered correctly by accident. `describeFailure` is the one place
 * every room now asks this question.
 */
import { describe, expect, it } from 'vitest'

import { describeFailure } from '@/lib/api'

describe('describeFailure', () => {
  it('prints the message of a plain Error -- the shape every thrown, on-purpose failure takes', () => {
    expect(describeFailure(new Error('hb:p13-home:kira already exists in this campaign.')))
      .toBe('hb:p13-home:kira already exists in this campaign.')
  })

  it('does not print a TypeError verbatim -- fetch throws this when it never reached the server', () => {
    const message = describeFailure(new TypeError('Failed to fetch'))
    expect(message).not.toContain('TypeError')
    expect(message).not.toContain('Failed to fetch')
  })

  it('does not print any other native error type verbatim either', () => {
    // Safari's "Load failed" and Firefox's "NetworkError…" both throw as a
    // `TypeError` too, but this covers whatever else a browser's fetch throws
    // that is not this codebase's own `Error`.
    expect(describeFailure(new RangeError('boom'))).not.toContain('RangeError')
  })

  it('gives something a reader can act on for whatever is not an Error at all', () => {
    expect(describeFailure('a plain string')).not.toBe('a plain string')
    expect(describeFailure(undefined).length).toBeGreaterThan(0)
  })
})

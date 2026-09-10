/**
 * A timestamp, said the way somebody at the table would say it.
 *
 * THE ATTRIBUTION LINE IS THE MOST-READ SENTENCE THIS FEATURE WRITES. "last
 * changed by X · <when>" is the whole DM-may-move-your-numbers decision
 * (spec §4) made visible, every single time it fires -- and a raw ISO string
 * with microsecond precision and a UTC offset
 * ("2026-09-10T15:58:29.732743+00:00") reads like a log line, not a sentence
 * a person said out loud.
 *
 * NO DATE LIBRARY: this codebase carries none, and one relative-time
 * function does not earn one. `Date` and `Intl` already ship in the runtime.
 */
export function humanizeWhen(iso: string, now: Date = new Date()): string {
  const then = new Date(iso)
  if (Number.isNaN(then.getTime())) return iso

  // CLOCK SKEW CLAMPS TO "just now" RATHER THAN GOING NEGATIVE -- a write
  // stamped a second in the future by a server clock a hair ahead of the
  // reader's should never read as some nonsense like "-1 minutes ago".
  const seconds = Math.max(0, Math.round((now.getTime() - then.getTime()) / 1000))
  if (seconds < 60) return 'just now'

  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? '' : 's'} ago`

  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} hour${hours === 1 ? '' : 's'} ago`

  const days = Math.round(hours / 24)
  if (days < 7) return `${days} day${days === 1 ? '' : 's'} ago`

  // BEYOND A WEEK, A PLAIN LOCAL DATE -- "ago" stops being a useful unit,
  // and the exact instant is still one hover away in the `title` the caller
  // attaches this string beside.
  return then.toLocaleDateString(undefined, {
    month: 'short', day: 'numeric', year: 'numeric',
  })
}

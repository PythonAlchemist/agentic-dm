'use client'

import { useEffect } from 'react'

/**
 * Bring a stale room current the moment somebody looks at it again.
 *
 * THE ORDINARY WAY VITALS GO STALE IS NOT A RACE. Two writers -- a player and,
 * on this table, the DM -- can move the same character's numbers, and
 * nothing pushes a change to a screen that is not asking. QA found the
 * mundane path: the DM marks damage from the Party room, and a player's
 * Character room sitting untouched on their phone still shows the old
 * number eight seconds later, with nothing to make it look again. `focus`
 * covers the tab regaining the OS's attention; `visibilitychange` covers the
 * same reader switching back to this TAB among several, which on several
 * platforms fires without a `focus` event at all.
 *
 * WHAT THIS DELIBERATELY DOES NOT DO: send an `at`/version stamp with the
 * write, or refuse one that raced another. Two writers with no refetch
 * produce silent lost updates by construction; refetching on focus fixes the
 * common case -- the reader was looking away, not typing -- and leaves the
 * rarer one, two people editing at the same instant, exactly as open as it
 * was before. Closing that the rest of the way is a write-contract change
 * for the room's owner to choose, not this hook's to make unilaterally.
 *
 * NOT CLOBBERING A PENDING EDIT IS THE CALLER's PROPERTY TO KEEP, NOT
 * SOMETHING THIS HOOK CAN ENFORCE. It only calls `load` again; whether that
 * is safe to do while a reader is mid-keystroke depends on every field `load`
 * feeds keeping its own unsaved draft in local component state (this room's
 * `NumberTile`/`HpMark` `draft`) rather than deriving what the input shows
 * from the fetched value directly. As long as an untouched field's draft
 * stays `null`, refreshing it is exactly what a reader who has been looking
 * away wants; a field with something typed and not yet saved keeps showing
 * that draft regardless of what a refetch just brought in.
 */
export function useRefetchOnFocus(load: () => void) {
  useEffect(() => {
    function onFocus() {
      load()
    }
    function onVisible() {
      if (document.visibilityState === 'visible') load()
    }
    window.addEventListener('focus', onFocus)
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      window.removeEventListener('focus', onFocus)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [load])
}

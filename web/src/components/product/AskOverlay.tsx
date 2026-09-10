'use client'

import { useEffect, useRef, useState } from 'react'

import { WhatWeKnow } from '@/components/product/WhatWeKnow'

//: WHAT COUNTS AS "IN THE DIALOG" FOR TAB TO CYCLE THROUGH. Plain elements,
//: because the overlay's own contents (a close button, an input, a "look it
//: up" button, and whatever anchors `WhatWeKnow` renders once it has an
//: answer) are all ordinary focusable things -- nothing here needs a
//: `tabindex` audit to find.
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'

/**
 * The table's memory, one keystroke from wherever you are.
 *
 * A GESTURE, NOT A PLACE. Spec §5: reference used to live on one page, which
 * meant leaving Tonight, or Party, or the middle of the Journal, just to ask
 * who the burgomaster was. `WhatWeKnow` already answers that safely -- this
 * only changes where a player can reach it from, which is everywhere `Shell`
 * mounts it, once.
 *
 * NOT A NEW ANSWER. This wraps `WhatWeKnow` rather than reimplementing it, so
 * the retrieval-only promise -- `/api/table/ask` quotes what the table has
 * already been shown, with no model in the loop -- is made once and inherited
 * here, not restated and risked drifting.
 *
 * SAID ON ITS OWN FACE, because a player should not have to trust a docstring
 * they will never read. The line below is the same promise `WhatWeKnow`'s
 * comment makes, put where a reader of the SCREEN can see it.
 *
 * THE LISTENER IS CLEANED UP. It lives on `window` for the whole app, mounted
 * once in `Shell` -- a handler that outlives the component that added it is a
 * leak nothing in this suite would catch, so the effect below removes exactly
 * what it added.
 *
 * IT TAKES FOCUS, AND GIVES IT BACK. QA finding 15: `⌘K` opened the panel and
 * left focus on `<body>`, so the keyboard user who just used a keyboard
 * shortcut had to reach for the mouse anyway, and a screen reader never
 * announced that anything had opened at all -- no `role`, no `aria-modal`, no
 * label, Tab still walking the page behind it. The panel is a dialog now:
 * opening moves focus to the question input (the one control worth landing
 * on first), Tab loops within the panel while it is open rather than
 * escaping into the room behind it, and closing -- by Escape or the close
 * button -- returns focus to whatever had it before the gesture fired, so the
 * overlay is a detour, not a place a keyboard user gets stranded.
 */
export function AskOverlay({ campaign }: { campaign: string }) {
  const [open, setOpen] = useState(false)
  const panelRef = useRef<HTMLDivElement>(null)
  // WHERE FOCUS CAME FROM, so closing can put it back. A ref, not state --
  // this never needs to trigger a render, only to be read once on close.
  const returnFocusTo = useRef<HTMLElement | null>(null)

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      // BOTH MODIFIERS, because not every table is on a Mac -- Cmd on macOS,
      // Ctrl everywhere else that calls itself a "control" key.
      if (e.key === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        returnFocusTo.current = document.activeElement as HTMLElement | null
        setOpen(true)
        return
      }
      if (e.key === 'Escape') {
        setOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  // FOCUS MOVES IN, ONCE THE PANEL EXISTS TO RECEIVE IT -- and moves back OUT
  // the moment it stops existing. One effect covers both halves of the trip,
  // keyed on `open`, so opening and closing by ANY route (the shortcut, the
  // close button, or Escape) land the same way.
  useEffect(() => {
    if (open) {
      panelRef.current?.querySelector<HTMLElement>('input')?.focus()
      return
    }
    returnFocusTo.current?.focus()
    returnFocusTo.current = null
  }, [open])

  // A FOCUS TRAP, BECAUSE IT FELL OUT CLEANLY ALONGSIDE THE REST OF THIS
  // FIX -- not a separate undertaking. Tab and Shift+Tab cycle within the
  // panel's own focusable elements instead of walking off the front or back
  // edge into the 19 focusable elements of the room this overlay sits on top
  // of.
  function trapTab(e: React.KeyboardEvent) {
    if (e.key !== 'Tab' || !panelRef.current) return
    const focusable = panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)
    if (focusable.length === 0) return
    const first = focusable[0]
    const last = focusable[focusable.length - 1]
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault()
      first.focus()
    }
  }

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 pt-24">
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label="What we know"
        onKeyDown={trapTab}
        className="w-full max-w-xl rounded-lg border border-line bg-surface p-6 lit"
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-ui font-medium text-ink">What we know</h2>
            {/* THE PROMISE, ON ITS FACE. Matches `WhatWeKnow`'s own docstring:
                no model is in the loop, so nothing shown here was written by
                one. */}
            <p className="mt-0.5 text-meta text-ink-faint">
              Quoted, not generated -- this only repeats what your table has
              already been shown.
            </p>
          </div>
          <button
            onClick={() => setOpen(false)}
            className="shrink-0 text-meta text-ink-faint hover:text-ink-dim"
          >
            close
          </button>
        </div>

        <div className="mt-4">
          <WhatWeKnow campaign={campaign} />
        </div>
      </div>
    </div>
  )
}

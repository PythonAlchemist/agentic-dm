'use client'

import { useEffect, useState } from 'react'

import { WhatWeKnow } from '@/components/product/WhatWeKnow'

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
 */
export function AskOverlay({ campaign }: { campaign: string }) {
  const [open, setOpen] = useState(false)

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      // BOTH MODIFIERS, because not every table is on a Mac -- Cmd on macOS,
      // Ctrl everywhere else that calls itself a "control" key.
      if (e.key === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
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

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 pt-24">
      <div className="w-full max-w-xl rounded-lg border border-line bg-surface p-6 lit">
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

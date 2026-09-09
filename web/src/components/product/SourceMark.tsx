'use client'

import { SOURCE, SOURCE_GLYPH, SOURCE_WORD } from '@/lib/palette'

/**
 * Where one claim came from, said in three channels at once.
 *
 * HUE IS NEVER ALONE. `DESIGN.md` §6 gives four channels and the reason: the
 * pair most at risk under deuteranopia is book against table, so the glyph and
 * the word carry the distinction where the colour fails. A reader with the
 * colour removed still reads the source.
 *
 * THERE IS NO `invented` CASE, AND THAT IS THE POINT. `player/reader.py` nulls
 * that field for players deliberately -- which parts a model supplied is "a
 * fact about the AUTHORSHIP, useful to the person writing and corrosive to the
 * person playing". A payload should never carry it here; if one ever does,
 * this renders nothing rather than becoming the leak.
 */
export type PlayerSource = 'book' | 'yours' | 'table'

export function SourceMark({ source }: { source: PlayerSource }) {
  // A RUNTIME GUARD, NOT ONLY A TYPE. `PlayerSource` excludes 'invented', but
  // `palette.ts` rightly defines a word and glyph for it too -- it is the
  // contract for every source, including the DM's own. So `SOURCE_WORD` is
  // never falsy for 'invented', and a lookup-then-check-truthy guard would
  // silently render it. This checks the one value that must never reach a
  // player, explicitly, rather than trusting the type alone.
  if ((source as string) === 'invented') return null
  // THE WORD COMES FROM `palette.ts`, NOT FROM A SECOND MAP HERE. That file is
  // the contract for every provenance channel, and a local copy of the words
  // is the copy that disagrees the day one of them is reworded.
  const word = SOURCE_WORD[source]
  return (
    <span className={`text-label ${SOURCE[source]}`}>
      {SOURCE_GLYPH[source]}&nbsp;&nbsp;{word}
    </span>
  )
}

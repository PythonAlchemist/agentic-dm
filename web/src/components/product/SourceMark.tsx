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
 *
 * THE RUNTIME CHECK IS AN ALLOW-LIST, NOT A DENY-LIST OF 'invented'. This is
 * the untyped boundary -- payload data, which `PlayerSource` cannot guard --
 * so the question it must answer is "is this one of the three a player may
 * see", not "is this the one value we happen to have named". A deny-list only
 * excludes what someone remembered to name; the day `palette.ts` grows a
 * fifth source, a deny-list lets it straight through, rendered with whatever
 * glyph and hue that file assigns it -- the exact leak this component exists
 * to stop, reintroduced by an edit three files away. An allow-list excludes
 * everything not on it BY DEFAULT, including a value that is merely a typo.
 */
export type PlayerSource = 'book' | 'yours' | 'table'

/** The only sources a player may ever see. Checked against, not `!== 'invented'`
 *  -- see the ruling above. */
const PLAYER_SOURCES: readonly string[] = ['book', 'yours', 'table']

export function SourceMark({ source }: { source: PlayerSource }) {
  // FAILS CLOSED. Anything not in the allow-list -- 'invented', a future
  // fifth source, a typo, `undefined` -- renders nothing, rather than a span
  // full of `undefined  undefined` from a missed lookup.
  if (!PLAYER_SOURCES.includes(source)) return null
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

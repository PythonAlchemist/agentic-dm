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
 * WHERE IT GOES, AND THE ONE RULE THAT DECIDES THE GUARD AROUND IT. Four call
 * sites render this component with two different guard idioms, each citing the
 * other family as its precedent, so the rule is written here once rather than
 * argued a fifth time:
 *
 *   AN ENTITY ROW NAMES ALL THREE SOURCES. A card, a cast member, a learned
 *   row -- the reader's question is "where does this come from", and "the
 *   book" is as much of an answer as "your DM". So the guard is on the field
 *   being present at all:
 *     {plane && <SourceMark source={plane === 'campaign' ? 'yours' : 'book'} />}
 *   -- `cast/page.tsx` and `log/page.tsx`.
 *
 *   AN ITEM ROW MARKS ONLY WHAT THE DM WROTE. A haul is a list of things, and
 *   the reader's question is "which of these did our DM make up" -- marking
 *   every rope and ration "book" is a column of noise saying nothing, and a
 *   hue earns its place by distinguishing. So the guard is on the value:
 *     {plane === 'campaign' && <SourceMark source="yours" />}
 *   -- `party/page.tsx` and `Tonight.tsx`.
 *
 * Both are correct where they are. A fifth surface picks by what the row IS,
 * not by whichever neighbour it copied.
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

'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { useParams } from 'next/navigation'

import { Shell } from '@/components/product/Shell'
import { SourceMark } from '@/components/product/SourceMark'
import { describeFailure, tableAPI, type LogNight } from '@/lib/api'
import { CHROME } from '@/lib/palette'

/**
 * The adventure so far, by the night it happened.
 *
 * DERIVED, NEVER WRITTEN. Every row here already exists -- the sessions, and
 * the grants stamped with the session they were made in -- so the log is a
 * read. A stored log would be the copy that disagrees with the graph, and this
 * codebase has paid for that shape more than once.
 *
 * IT USES THE TABLE'S WORDS. A person revealed as "the coachman" is the
 * coachman here for as long as that is who they are; the log is what the
 * PLAYERS remember, not what the DM knows.
 *
 * NOTHING GENERATED. A model could write a nicer recap and it would be a recap
 * nobody could check, on the screen whose whole job is being the record.
 *
 * A SCRAPBOOK, NOT A LEDGER. Every night at the same weight read as thirty
 * identical entries the moment a campaign had thirty of them -- the opposite
 * of what a player opens this room to find. Only the most recent night is
 * spread out with what it taught; everything before it is a card small enough
 * that the whole table's history still fits without scrolling past its point.
 *
 * EVERY LEARNED ROW CARRIES `<SourceMark>`. This is the historical record --
 * the one screen with no other surface behind it that names where a thing
 * came from -- so its rows read `plane` off `player.log`'s `LOG` query
 * (`coalesce(t.plane, '')`) exactly as `cast/page.tsx` reads it off its own
 * members. `{one.plane && <SourceMark .../>}` is the guard, not a `!==`
 * check: an empty plane still renders nothing, the same "no plane, no mark"
 * rule `cast/page.tsx` and `Tonight.tsx` hold for THEIR rows. The `read`/`met`
 * label stays alongside it because it is a different claim -- what the party
 * DID with a thing, not where it CAME FROM.
 *
 * EVERY CARD KEEPS ITS ANCHOR. `Tonight`'s trail links to
 * `#session-{number}`; a night that is compact still needs the id a reader
 * was sent to, or the link that promised to land there goes nowhere.
 */
export default function LogPage() {
  const params = useParams<{ campaign: string }>()
  const campaign = decodeURIComponent(params.campaign)

  const [nights, setNights] = useState<LogNight[]>([])
  const [ready, setReady] = useState(false)
  const [failed, setFailed] = useState('')

  useEffect(() => {
    tableAPI
      .log(campaign)
      .then((r) => {
        setNights(r.log)
        setReady(true)
      })
      // SET, NOT SWALLOWED. `ready` alone told "in flight" from "done" apart,
      // but not "done because it answered" from "done because it gave up" --
      // so a dropped request rendered "Nothing yet. Your DM has not shown the
      // table anything," which is false, on the reader's own history (QA
      // finding 3/14's family; `maps/page.tsx` next door already drew this
      // line for the same reason).
      .catch((error) => {
        setReady(true)
        setFailed(describeFailure(error))
      })
  }, [campaign])

  // `nights[0]` IS THE LAST NIGHT PLAYED -- `player.log`'s `LOG` query orders
  // `DESC`, the same ruling `Tonight.tsx` leans on for its own `last`.
  const [latest, ...earlier] = nights

  return (
    <Shell campaign={campaign} section="log">
      <div className="mx-auto max-w-3xl px-6 py-12">
        <h1 className="text-title font-medium text-ink">The adventure so far</h1>
        <p className="mt-1 text-ui text-ink-dim">
          What your table has been told, and the night you were told it.
        </p>

        {latest && (
          <div className="mt-8" id={`session-${latest.number}`}>
            <NightHeading night={latest} />

            <ul className="mt-3 flex flex-col border-l border-line pl-4">
              {latest.learned.map((one) => (
                <li key={one.id} className="flex h-11 items-center gap-2">
                  <Link
                    href={
                      one.kind === 'scene'
                        ? `/c/${campaign}/s/${encodeURIComponent(one.id)}`
                        : `/c/${campaign}/e/${encodeURIComponent(one.id)}`
                    }
                    className="text-ui text-ink-dim hover:underline"
                  >
                    {one.name}
                  </Link>
                  {/* READ AND MET ARE NOT SOURCES. This mapped the book hue
                      onto "you read a scene" and the table hue onto "you met
                      somebody", so an NPC the DM invented and the party met
                      was marked as something said at the table. The hue names
                      where a thing CAME FROM; what the party did with it is
                      chrome. */}
                  <span className="label text-ink-faint">
                    {one.kind === 'scene' ? 'read' : 'met'}
                  </span>
                  {/* NO PLANE, NO MARK -- see the docstring above. */}
                  {one.plane && (
                    <SourceMark source={one.plane === 'campaign' ? 'yours' : 'book'} />
                  )}
                </li>
              ))}
              {latest.learned.length === 0 && (
                <li className="py-2 text-ui text-ink-faint">
                  Nothing was shown to the table this session.
                </li>
              )}
            </ul>
          </div>
        )}

        {/* EARLIER NIGHTS, AS CARDS -- the scrapbook the redesign asked for.
            Each keeps the anchor `Tonight`'s trail links to, but trades the
            expanded per-row list for a wrapped row of small links, so a
            thirty-session campaign is thirty small cards rather than thirty
            copies of the block above. */}
        {earlier.length > 0 && (
          <ol className="mt-8 flex flex-col gap-3">
            {earlier.map((night) => (
              <li
                key={night.number}
                id={`session-${night.number}`}
                className="rounded-md border border-line p-3"
              >
                <NightHeading night={night} compact />

                {night.learned.length > 0 && (
                  <ul className="mt-2 flex flex-wrap gap-x-1 gap-y-1">
                    {night.learned.map((one) => (
                      <li key={one.id}>
                        <Link
                          href={
                            one.kind === 'scene'
                              ? `/c/${campaign}/s/${encodeURIComponent(one.id)}`
                              : `/c/${campaign}/e/${encodeURIComponent(one.id)}`
                          }
                          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-meta text-ink-dim ${CHROME.row}`}
                        >
                          {one.name}
                          <span className="text-label text-ink-faint">
                            {one.kind === 'scene' ? 'read' : 'met'}
                          </span>
                          {/* NO PLANE, NO MARK -- see the docstring above. */}
                          {one.plane && (
                            <SourceMark source={one.plane === 'campaign' ? 'yours' : 'book'} />
                          )}
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ol>
        )}

        {failed && (
          <p className="mt-8 text-meta text-ink-dim">⚠ {failed}</p>
        )}

        {ready && !failed && nights.length === 0 && (
          <p className="mt-8 text-ui text-ink-faint">
            Nothing yet. Your DM has not shown the table anything.
          </p>
        )}

        {/* ASSURANCE COPY IS NOT A SOURCE CLAIM. This sentence is the app
            speaking about itself; setting it in the book's hue made green mean
            "trust us" on the one screen where it has to mean "the book said
            this". */}
        <p className="mt-10 text-meta text-ink-faint">
          Everything here is quoted from the book or written by your DM. None of
          it was made up by a machine.
        </p>
      </div>
    </Shell>
  )
}

/** The title/date row, shared by the expanded night and its compact cards --
 *  one place naming a night, so the two shapes never say it differently. */
function NightHeading({ night, compact }: { night: LogNight; compact?: boolean }) {
  return (
    <div className="flex items-baseline gap-3">
      <h2 className={compact ? 'text-ui text-ink' : 'text-ui font-medium text-ink'}>
        {night.number === 0 ? 'Before the first session' : `Session ${night.number}`}
      </h2>
      {night.title && <span className="text-ui text-ink-dim">{night.title}</span>}
      {night.held_on && (
        <span className="ml-auto text-label tabular-nums text-ink-faint">
          {night.held_on.slice(0, 10)}
        </span>
      )}
    </div>
  )
}

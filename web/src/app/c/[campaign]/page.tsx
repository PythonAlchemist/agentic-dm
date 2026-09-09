'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { useParams } from 'next/navigation'

import { Shell } from '@/components/product/Shell'
import { Sittings } from '@/components/product/Sittings'
import { Tonight } from '@/components/product/Tonight'
import {
  labAPI,
  tableAPI,
  type CampaignElement,
  type OrderRow,
  type Whoami,
} from '@/lib/api'
import { CHROME, SOURCE, SOURCE_EDGE, SOURCE_GLYPH } from '@/lib/palette'

/**
 * The table's own page: what is coming, and who is in it -- for a DM.
 *
 * PREP IS THE DEFAULT POSTURE, not the lab's canon-only bench. A DM opening
 * this app is working on their game, so their own material leads and the book
 * is what it draws on.
 *
 * A PLAYER GETS `Tonight` INSTEAD OF THE COLUMN ABOVE, not a fork inside this
 * grid. `Tonight` owns its own layout -- a main column plus its own rail --
 * and none of the DM's fetches: the running order and the DM's own cast are
 * both refused to a player outright, so firing them here for nothing would be
 * the same 403-on-load mistake the effect below already guards against for
 * `labAPI`. See `Tonight`'s own docstring for why it is shaped the way it is.
 *
 * `Sittings` STILL RUNS FOR A PLAYER. It predates this room and is not
 * reimplemented: it carries the RSVP buttons only an identified player can
 * press, and taking it away would delete their only way to answer a proposed
 * evening.
 *
 * THE ASK BOX IS NOT ON THIS PAGE AT ALL ANY MORE, FOR EITHER CHAIR. It used
 * to render inline here -- once in the player branch, once in the DM's rail --
 * and then `AskOverlay` mounted a second, independent copy over every screen
 * from `Shell`. Two boxes with two query states, one of them behind the other,
 * on the one page where both existed. `WhatWeKnow` is still exactly the
 * retrieval-only box a player must keep (no model in the loop, so the
 * no-generative-controls rule does not touch it); it is now reached by
 * `Cmd/Ctrl-K` from wherever you are, which is the whole point of spec §5's
 * "a gesture, not a place", and it is mounted once.
 *
 * `Sittings` NOW RENDERS INSIDE `Tonight`, WHICH IS WHY IT IS NOT HERE TWICE.
 * It used to sit below the room while the room drew its own read-only list of
 * the same evenings, so a player got every sitting twice over two independent
 * fetches of one endpoint -- the inert copy first, the answerable one below
 * it. `who` is handed down instead of fetched again for the same reason the
 * effects below are gated on it: this page already knows.
 */
export default function CampaignHome() {
  const params = useParams<{ campaign: string }>()
  const campaign = decodeURIComponent(params.campaign)

  const [order, setOrder] = useState<OrderRow[]>([])
  const [cast, setCast] = useState<CampaignElement[]>([])
  const [who, setWho] = useState<Whoami | null>(null)

  useEffect(() => {
    tableAPI.whoami(campaign).then(setWho).catch(() => undefined)
  }, [campaign])

  // ASKED FOR ONLY BY THE PERSON ALLOWED TO HAVE IT. Both of these are refused
  // to a player, and firing them anyway meant every player's first page load
  // spent two requests earning two 403s and printing them to the console.
  useEffect(() => {
    if (!who || (who.identified && who.role !== 'dm')) return
    labAPI.runningOrder(campaign).then((r) => setOrder(r.sections)).catch(() => undefined)
    labAPI.elements(campaign).then((r) => setCast(r.elements)).catch(() => undefined)
  }, [campaign, who])

  const yours = order.filter((row) => row.origin === 'campaign')
  const next = order.filter((row) => !row.skipped).slice(0, 8)
  // UNKNOWN IS NOT THE DM. While `whoami` is in flight nobody is either
  // column, which costs a moment of blank space and avoids showing a player
  // the DM's headings before the answer arrives.
  const runs = who !== null && (who.role === 'dm' || !who.identified)
  const plays = who !== null && !runs

  return (
    <Shell campaign={campaign} section={runs ? 'prep' : 'tonight'}>
      {plays && <Tonight campaign={campaign} who={who} />}

      {runs && (
      <div className="mx-auto grid max-w-5xl gap-8 px-6 py-12 md:grid-cols-[1fr_18rem]">
        <div>
          <h1 className="text-title font-medium text-ink">What&rsquo;s next</h1>
          <p className="mt-1 text-ui text-ink-dim">
            The book&rsquo;s order, with your scenes where you put them.
          </p>

          <ol className="mt-6 flex flex-col">
            {next.map((row) => (
              <li key={row.section_id}>
                <Link
                  href={`/c/${campaign}/s/${encodeURIComponent(row.section_id)}`}
                  className={`flex h-9 items-center gap-3 rounded-md px-2 ${CHROME.row} ${
                    row.origin === 'campaign' ? SOURCE_EDGE.yours : ''
                  }`}
                >
                  {/* ROW TEXT STAYS INK; the edge carries the hue and this
                      carries the glyph. A tinted sentence says the same thing
                      a third time and turns a list into confetti. */}
                  <span className="text-ui text-ink">{row.heading}</span>
                  {row.origin === 'campaign' && (
                    <span className={`shrink-0 text-label ${SOURCE.yours}`}>
                      {SOURCE_GLYPH.yours}
                    </span>
                  )}
                  <span className="ml-auto shrink-0 text-meta text-ink-faint">
                    {row.chapter}
                  </span>
                </Link>
              </li>
            ))}
            {order.length === 0 && (
              <li className="py-2 text-ui text-ink-faint">
                Nothing in the running order yet.
              </li>
            )}
          </ol>
        </div>

        <aside>
          {/* SAID ONCE, AT THE TOP. Every name in this list is the DM's own,
              so colouring all fourteen amber marked nothing and made the
              loudest thing on the screen the one carrying no information. A
              hue earns its place by distinguishing; where there is nothing to
              distinguish it is decoration, which is the one thing the rule
              forbids it from being. */}
          <h2 className={`label ${SOURCE.yours}`}>
            {SOURCE_GLYPH.yours} your cast
          </h2>
          <ul className="mt-3 flex flex-col gap-1">
            {cast.slice(0, 14).map((element) => (
              <li key={element.entity_id} className="leading-6">
                <Link
                  href={`/c/${campaign}/e/${encodeURIComponent(element.entity_id)}`}
                  className="text-ui text-ink hover:underline"
                >
                  {element.name}
                </Link>
                {element.role && (
                  <span className="ml-2 text-meta text-ink-faint">
                    {element.role}
                  </span>
                )}
              </li>
            ))}
            {cast.length === 0 && (
              <li className="text-ui text-ink-faint">Nobody yet.</li>
            )}
          </ul>
          <p className="mt-4 text-label text-ink-faint">
            {yours.length} of {order.length} scenes are yours
          </p>

          <div className="mt-8">
            <Sittings campaign={campaign} who={who} />
          </div>
        </aside>
      </div>
      )}
    </Shell>
  )
}

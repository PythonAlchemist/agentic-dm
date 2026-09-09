'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'

import { tableAPI, type Held, type LogNight, type MapRow, type SessionRow, type Whoami } from '@/lib/api'
import { CHROME } from '@/lib/palette'
import { Sittings } from '@/components/product/Sittings'
import { SourceMark } from '@/components/product/SourceMark'

/**
 * The room you open on a Thursday.
 *
 * NOT A CHRONICLE. An earlier version made the session timeline the spine and
 * it was rejected: a timeline makes the product a document about the past,
 * something you read once, alone. A player's anchor is the world as the table
 * currently knows it. The sessions are still here -- as a trail across the
 * top and as the Journal -- but nothing hangs off them.
 *
 * NO HIT POINTS. The mockups drew them; nothing in the repo mints a `:PC`, so
 * the data does not exist. A placeholder number here is a lie a player would
 * act on at a table.
 *
 * EVERY TILE IS A DOOR. A learned name goes to the thing itself, a trail row
 * to that night in the Journal, a map to the map. The home this room replaced
 * linked every learned name to `/e/{id}` and `/s/{id}`, and dropping those
 * links made the Cast grid the only route into an entity a player has met.
 * Worse, a row that carries `CHROME.row`'s hover and answers nothing is the
 * empty-versus-locked confusion `Shell` argues a reader must never be handed:
 * it lights up under the cursor and lies. Nothing here wears that hover
 * without going somewhere.
 *
 * FOUR INDEPENDENT LOADS, NOT ONE. The trail, last night's grants, what is
 * carried and where the party is are four different graph reads with no shared
 * shape; forcing them through one `Promise.all` would mean one slow or failing
 * call blanks a screen the other three are ready to show. The sittings are a
 * fifth read and this room no longer makes it -- see below.
 *
 * THE SITTINGS ARE `Sittings`, RENDERED HERE, NOT LISTED AGAIN. This room used
 * to draw its own read-only "On the table" list directly above the very same
 * evenings drawn by `Sittings` with their availability bars and their RSVP
 * buttons -- every sitting twice, over two independent fetches of one endpoint.
 * What a player read first was an inert list of evenings they could not answer,
 * with the answerable copy below it. One list, one fetch, and it is the one
 * that answers back; the DM's `note` moved into its row so nothing was lost.
 * `who` is threaded in rather than fetched again because the page that draws
 * this room already has it.
 *
 * NO SITTING IS PICKED AS "NEXT" -- a rule `Sittings` keeps too.
 * `scheduling.SITTINGS` orders by `s.on`, which is free text the module
 * explicitly refuses to parse -- "Thursday after next" is a documented accepted
 * value -- so `sittings[0]` is the lexicographically smallest string across
 * every proposed evening, played or not, never a chronological "next". Only
 * `nights[0]` gets to claim an order, because `player.log` really is
 * `ORDER BY number DESC`.
 *
 * THE ASK BOX IS A KEYSTROKE AWAY, NOT A PANEL BELOW. `WhatWeKnow` is the
 * retrieval-only `/ask` box, already shipped and already correct; `Shell`
 * mounts it once behind `Cmd/Ctrl-K` for every room, so it is not duplicated
 * here and no longer sits under this one either.
 */
export function Tonight({ campaign, who }: { campaign: string; who: Whoami | null }) {
  const [sessions, setSessions] = useState<SessionRow[]>([])
  const [nights, setNights] = useState<LogNight[]>([])
  const [held, setHeld] = useState<Held[]>([])
  const [maps, setMaps] = useState<MapRow[]>([])

  const loadSessions = useCallback(() => {
    tableAPI
      .sessions(campaign)
      .then((r) => setSessions(r.sessions))
      .catch(() => undefined)
  }, [campaign])

  const loadLog = useCallback(() => {
    tableAPI
      .log(campaign)
      .then((r) => setNights(r.log))
      .catch(() => undefined)
  }, [campaign])

  const loadInventory = useCallback(() => {
    tableAPI
      .inventory(campaign)
      .then((r) => setHeld(r.held))
      .catch(() => undefined)
  }, [campaign])

  const loadMaps = useCallback(() => {
    tableAPI
      .maps(campaign)
      .then((r) => setMaps(r.maps))
      .catch(() => undefined)
  }, [campaign])

  useEffect(loadSessions, [loadSessions])
  useEffect(loadLog, [loadLog])
  useEffect(loadInventory, [loadInventory])
  useEffect(loadMaps, [loadMaps])

  // `nights[0]` IS THE LAST NIGHT PLAYED -- see the docstring's ruling on why
  // there is no equivalent single pick for the sittings.
  const last = nights[0]

  return (
    <div className="mx-auto grid max-w-5xl gap-8 px-6 py-12 md:grid-cols-[1fr_18rem]">
      <div>
        <h1 className="text-title font-medium text-ink">Tonight</h1>

        {/* THE EVENING AND ITS ANSWER, IN ONE BLOCK. `Sittings` brings its own
            heading, its availability bar and the yes/maybe/no buttons; this
            room adds nothing to it and above all does not list it twice. */}
        <div className="mt-4">
          <Sittings campaign={campaign} who={who} />
        </div>

        <section className="mt-8">
          <h2 className="label text-ink-faint">Last time</h2>
          {last ? (
            <div className="mt-1">
              <p className="text-ui text-ink">
                {last.title || `Session ${last.number}`}
              </p>
              {last.learned.length > 0 && (
                <ul className="mt-2 flex flex-col gap-1">
                  {last.learned.map((one) => (
                    <li key={one.id}>
                      {/* THE NAME GOES TO THE THING, exactly as the player
                          home this room replaced did it, and as the Journal
                          still does: a scene to the scene, anybody else to
                          their profile. */}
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
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : (
            <p className="mt-1 text-ui text-ink-faint">Nothing played yet.</p>
          )}
        </section>

        {/* THE TRAIL, NOT THE SPINE. Every session your table has held, in
            one line each -- enough to find one again, nothing to read as a
            document about the past. Each row opens that night in the Journal,
            which is where the full record of it lives. */}
        <section className="mt-8">
          <h2 className="label text-ink-faint">The trail so far</h2>
          <ol className="mt-2 flex flex-col">
            {sessions.map((session) => (
              <li key={session.id}>
                <Link
                  href={`/c/${campaign}/log#session-${session.number}`}
                  className={`flex h-9 items-center gap-3 rounded-md px-2 ${CHROME.row}`}
                >
                  <span className="text-ui text-ink">
                    {session.title || `Session ${session.number}`}
                  </span>
                  <span className="ml-auto shrink-0 text-meta text-ink-faint">
                    #{session.number}
                  </span>
                </Link>
              </li>
            ))}
            {sessions.length === 0 && (
              <li className="py-2 text-ui text-ink-faint">No sessions logged yet.</li>
            )}
          </ol>
        </section>
      </div>

      <aside>
        <h2 className="label text-ink-faint">What the party carries</h2>
        <ul className="mt-3 flex flex-col gap-1">
          {held.map((one) => (
            <li key={one.item_id} className="flex items-baseline gap-2">
              <span className="text-ui text-ink">{one.name}</span>
              {/* MATCHES `party/page.tsx`: only a campaign-plane item earns a
                  mark. A book item needs no attribution -- it is the default
                  assumption -- so the allow-list guard here only ever fires
                  for 'yours'. */}
              {one.plane === 'campaign' && <SourceMark source="yours" />}
              {one.holder && (
                <span className="ml-auto shrink-0 text-label text-ink-faint">
                  {one.holder}
                </span>
              )}
            </li>
          ))}
          {held.length === 0 && (
            <li className="text-ui text-ink-faint">Nobody is carrying anything.</li>
          )}
        </ul>

        <h2 className="mt-8 label text-ink-faint">Where we are</h2>
        <ul className="mt-3 flex flex-col gap-1">
          {maps.map((map) => (
            <li key={map.id}>
              {/* `m/[id]` IS THE ROUTE THAT EXISTS; there is no map index, so
                  each map is named as its own door and none of them promises
                  an atlas that has not been built. */}
              <Link
                href={`/c/${campaign}/m/${encodeURIComponent(map.id)}`}
                className="text-ui text-ink hover:underline"
              >
                {map.name}
              </Link>
            </li>
          ))}
          {maps.length === 0 && (
            <li className="text-ui text-ink-faint">No maps seen yet.</li>
          )}
        </ul>
      </aside>
    </div>
  )
}

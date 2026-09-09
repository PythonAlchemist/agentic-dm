'use client'

import { useCallback, useEffect, useState } from 'react'

import { tableAPI, type Held, type LogNight, type MapRow, type SessionRow, type Sitting } from '@/lib/api'
import { CHROME } from '@/lib/palette'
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
 * FIVE INDEPENDENT LOADS, NOT ONE. The sittings on the table, the trail, last
 * night's grants, what is carried and where the party is are five different
 * graph reads with no shared shape; forcing them through one `Promise.all`
 * would mean one slow or failing call blanks a screen the other four are
 * ready to show.
 *
 * NO SITTING IS PICKED AS "NEXT". `scheduling.SITTINGS` orders by `s.on`,
 * which is free text the module explicitly refuses to parse -- "Thursday
 * after next" is a documented accepted value -- so `sittings[0]` is the
 * lexicographically smallest string across every proposed evening, played or
 * not, never a chronological "next". Every sitting is shown instead, in
 * whatever order the graph returns them; only `nights[0]` gets to claim an
 * order, because `player.log` really is `ORDER BY number DESC`.
 *
 * RSVP AND THE ASK BOX LIVE NEXT TO THIS ROOM, NOT INSIDE IT. `Sittings` (the
 * yes/maybe/no buttons) and `WhatWeKnow` (the retrieval-only `/ask` box) are
 * both already-shipped, already-correct components with their own state and
 * their own tests; re-implementing either one here, read-only, would be a
 * second copy of a working control that a player could act on believing it
 * does something.
 */
export function Tonight({ campaign }: { campaign: string }) {
  const [sittings, setSittings] = useState<Sitting[]>([])
  const [sessions, setSessions] = useState<SessionRow[]>([])
  const [nights, setNights] = useState<LogNight[]>([])
  const [held, setHeld] = useState<Held[]>([])
  const [maps, setMaps] = useState<MapRow[]>([])

  const loadSittings = useCallback(() => {
    tableAPI
      .sittings(campaign)
      .then((r) => setSittings(r.sittings))
      .catch(() => undefined)
  }, [campaign])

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

  useEffect(loadSittings, [loadSittings])
  useEffect(loadSessions, [loadSessions])
  useEffect(loadLog, [loadLog])
  useEffect(loadInventory, [loadInventory])
  useEffect(loadMaps, [loadMaps])

  // `nights[0]` IS THE LAST NIGHT PLAYED -- see the docstring's ruling on why
  // there is no equivalent single pick for `sittings`.
  const last = nights[0]

  return (
    <div className="mx-auto grid max-w-5xl gap-8 px-6 py-12 md:grid-cols-[1fr_18rem]">
      <div>
        <h1 className="text-title font-medium text-ink">Tonight</h1>

        <section className="mt-4">
          <h2 className="label text-ink-faint">On the table</h2>
          {/* EVERY SITTING, NOT "THE NEXT ONE" -- see the docstring. `on` is
              free text a DM typed ("Thursday after next"), so the table's own
              words are the only honest ordering this room can offer; picking
              a single row to lead with would be a guess dressed as a fact.
              RSVP lives in `Sittings`, alongside this room. */}
          {sittings.length > 0 ? (
            <ul className="mt-1 flex flex-col gap-3">
              {sittings.map((sitting) => (
                <li key={sitting.id}>
                  <p className="text-ui text-ink">{sitting.on}</p>
                  {sitting.note && (
                    <p className="mt-1 text-ui text-ink-dim">{sitting.note}</p>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-ui text-ink-faint">No evening on the table yet.</p>
          )}
        </section>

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
                    <li key={one.id} className="text-ui text-ink-dim">
                      {one.name}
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
            document about the past. */}
        <section className="mt-8">
          <h2 className="label text-ink-faint">The trail so far</h2>
          <ol className="mt-2 flex flex-col">
            {sessions.map((session) => (
              <li
                key={session.id}
                className={`flex h-9 items-center gap-3 rounded-md px-2 ${CHROME.row}`}
              >
                <span className="text-ui text-ink">
                  {session.title || `Session ${session.number}`}
                </span>
                <span className="ml-auto shrink-0 text-meta text-ink-faint">
                  #{session.number}
                </span>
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
            <li key={map.id} className="text-ui text-ink">
              {map.name}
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

'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { useParams } from 'next/navigation'

import { Shell } from '@/components/product/Shell'
import { describeFailure, tableAPI, type MapRow } from '@/lib/api'

/**
 * Everywhere the table has been shown.
 *
 * THE LIST IS ALREADY THE PLAYER'S. `MAPS_PLAYER` scopes it by seat, so this
 * room needs no filter of its own -- and a filter here would be a second
 * visibility rule for the first to disagree with.
 *
 * AN EMPTY ROOM SAYS SO -- BUT NOT BEFORE IT KNOWS IT IS EMPTY. A blank page
 * and a broken page are the two states a reader must never confuse; `Shell`
 * makes the same argument about the Door. Without `ready` this room flashed
 * "No maps yet." on every load, because `maps` starts as `[]` and the fetch
 * has not answered -- telling a reader the exact thing the sentence exists to
 * prevent them believing, and then correcting it. `log/page.tsx` gates on the
 * same flag, set in BOTH arms of the promise so a refusal is a state too.
 */
export default function MapsPage() {
  const params = useParams<{ campaign: string }>()
  const campaign = decodeURIComponent(params.campaign)

  const [maps, setMaps] = useState<MapRow[]>([])
  const [ready, setReady] = useState(false)
  const [failed, setFailed] = useState('')

  const load = useCallback(() => {
    tableAPI
      .maps(campaign)
      .then((r) => {
        setMaps(r.maps)
        setReady(true)
      })
      .catch((error) => {
        setFailed(describeFailure(error))
        setReady(true)
      })
  }, [campaign])

  useEffect(load, [load])

  return (
    <Shell campaign={campaign} section="maps">
      <div className="mx-auto max-w-3xl px-6 py-12">
        <h1 className="text-title font-medium text-ink">Maps</h1>

        {failed && <p className="mt-3 text-meta text-ink-dim">⚠ {failed}</p>}

        {ready && maps.length === 0 && !failed && (
          <p className="mt-6 text-ui text-ink-faint">No maps yet.</p>
        )}

        <ul className="mt-6 flex flex-col gap-1">
          {maps.map((m) => (
            <li key={m.id}>
              {/* ENCODED LIKE EVERY OTHER ID LINK IN THIS PRODUCT --
                  `log/page.tsx` and `party/page.tsx` both do. A map id is a
                  slug today, but the one that grows a colon or a space should
                  not silently produce a broken href. */}
              <Link
                href={`/c/${campaign}/m/${encodeURIComponent(m.id)}`}
                className="flex items-baseline gap-3 rounded-md px-2 py-2 text-ui text-ink hover:underline"
              >
                {m.name}
                <span className="text-label text-ink-faint">{m.place}</span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </Shell>
  )
}

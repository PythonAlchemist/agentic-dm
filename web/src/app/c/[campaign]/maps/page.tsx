'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { useParams } from 'next/navigation'

import { Shell } from '@/components/product/Shell'
import { tableAPI, type MapRow } from '@/lib/api'

/**
 * Everywhere the table has been shown.
 *
 * THE LIST IS ALREADY THE PLAYER'S. `MAPS_PLAYER` scopes it by seat, so this
 * room needs no filter of its own -- and a filter here would be a second
 * visibility rule for the first to disagree with.
 *
 * AN EMPTY ROOM SAYS SO. A blank page and a broken page are the two states a
 * reader must never confuse; `Shell` makes the same argument about the Door.
 */
export default function MapsPage() {
  const params = useParams<{ campaign: string }>()
  const campaign = decodeURIComponent(params.campaign)

  const [maps, setMaps] = useState<MapRow[]>([])
  const [failed, setFailed] = useState('')

  const load = useCallback(() => {
    tableAPI
      .maps(campaign)
      .then((r) => setMaps(r.maps))
      .catch((error) => setFailed(String(error)))
  }, [campaign])

  useEffect(load, [load])

  return (
    <Shell campaign={campaign} section="maps">
      <div className="mx-auto max-w-3xl px-6 py-12">
        <h1 className="text-title font-medium text-ink">Maps</h1>

        {failed && <p className="mt-3 text-meta text-ink-dim">⚠ {failed}</p>}

        {maps.length === 0 && !failed && (
          <p className="mt-6 text-ui text-ink-faint">No maps yet.</p>
        )}

        <ul className="mt-6 flex flex-col gap-1">
          {maps.map((m) => (
            <li key={m.id}>
              <Link
                href={`/c/${campaign}/m/${m.id}`}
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

'use client'

import { useEffect, useState } from 'react'
import { useParams, useRouter } from 'next/navigation'

import { Shell } from '@/components/product/Shell'
import { EntityProfile } from '@/components/product/EntityProfile'
import { describeFailure, labAPI, type EntityRead } from '@/lib/api'
import { useRuns } from '@/lib/role'

/**
 * One entity, at its own address.
 *
 * A URL IS THE POINT. This is the first thing in the product a DM can bookmark,
 * send to a player, or reopen tomorrow -- the app had exactly one route and
 * kept everything in React state, so none of that was possible.
 *
 * THE SHELL SECTION FOLLOWS THE SEAT, the same fix `m/[id]` took and for the
 * same reason. `section="library"` was hardcoded -- a DM tab a player's nav
 * does not contain -- so a player landing here saw nothing lit at all. That is
 * not a rare landing: every Cast card and every learned row in the Journal
 * points at this route, so it is a player's most common click. `runs === true`,
 * never `!== false`: `useRuns` answers `null` while the seat resolves, and the
 * in-flight moment has to land on the narrower, player-safe tab rather than
 * flash the DM's and correct.
 */
export default function EntityPage() {
  const params = useParams<{ campaign: string; id: string }>()
  const router = useRouter()
  // DECODED HERE BECAUSE `useParams` DOES NOT. Entity and section ids carry a
  // colon (`cos:strahd-von-zarovich`), so every link encodes them -- and Next
  // 16 hands the raw `cos%3Astrahd-von-zarovich` back. Verified against a dev
  // server rather than assumed; removing this decode breaks every link in the
  // product.
  const campaign = decodeURIComponent(params.campaign)
  const entityId = decodeURIComponent(params.id)

  const runs = useRuns(campaign)

  const [entity, setEntity] = useState<EntityRead | null>(null)
  const [failed, setFailed] = useState('')

  useEffect(() => {
    let cancelled = false
    labAPI
      .entity(entityId, campaign)
      .then((found) => !cancelled && setEntity(found))
      .catch((error) => !cancelled && setFailed(describeFailure(error)))
    return () => {
      cancelled = true
    }
  }, [entityId, campaign])

  return (
    <Shell campaign={campaign} section={runs === true ? 'library' : 'cast'}>
      {failed && (
        <p className="mx-auto max-w-3xl px-6 py-12 text-ui text-ink-dim">
          {failed.includes('404')
            ? `This table holds nothing called ${entityId}.`
            : 'Could not reach the API.'}
        </p>
      )}
      {entity && (
        <EntityProfile
          entity={entity}
          campaign={campaign}
          onOpenSection={(id) =>
            router.push(`/c/${campaign}/s/${encodeURIComponent(id)}`)
          }
        />
      )}
    </Shell>
  )
}

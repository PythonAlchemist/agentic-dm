'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { useParams } from 'next/navigation'

import { Shell } from '@/components/product/Shell'
import { SourceMark } from '@/components/product/SourceMark'
import { tableAPI, type CastMember } from '@/lib/api'

/**
 * Everyone the table has met, under the names the table learned.
 *
 * IT DID NOT EXIST BEFORE. A player had no way to browse who they had met
 * without opening a session and following a name through it -- this room is
 * the index that was missing.
 *
 * `name` IS ALREADY THE ALIAS, AND IS NEVER RECONSTRUCTED. `cast_for` resolves
 * `as_name` server-side, so a member met under a false name shows only that
 * name here -- the true one is not even in the payload. Rendering anything
 * else, or building a display name out of other fields, is how a leak like
 * that gets reintroduced three files away from the query that prevents it.
 *
 * THE MARK READS `plane`, NOT `as_name`. `as_name` is a property of the
 * REVEALED edge -- what the DM chose to call this figure at reveal time -- and
 * says nothing about whether the figure itself is canon or homebrew. A canon
 * NPC met under a false name still has `as_name` set; a DM-authored NPC met
 * under their own name still has it empty. Reading `as_name` for provenance
 * printed BOOK on homebrew and TABLE on canon, both confidently wrong, and
 * could never print YOURS at all. `plane` is the field the rest of this
 * product already reads for exactly this question (`ENTITY_PLAYER` in
 * `reader.py`, `EntityProfile.tsx`), so the Cast room reads the same one:
 * `'campaign'` is YOURS, any other NON-EMPTY plane is BOOK.
 *
 * AN UNKNOWN PLANE ASSERTS NOTHING. `CAST_PLAYER` selects
 * `coalesce(e.plane, '') AS plane`, so a node the graph never recorded a plane
 * for arrives as `''` -- and mapping that to BOOK stamps "a published book
 * says this" on a figure whose origin nobody knows. `Tonight.tsx` already
 * renders no mark for exactly this case; two rooms that exist to agree may not
 * disagree about the one thing they both draw. No plane, no mark.
 *
 * N-SAFE GRID. `auto-fill`/`minmax` wraps at whatever width the viewport and
 * the cast size allow; nothing here counts to four.
 */
export default function CastPage() {
  const params = useParams<{ campaign: string }>()
  const campaign = decodeURIComponent(params.campaign)

  const [cast, setCast] = useState<CastMember[]>([])

  const load = useCallback(() => {
    tableAPI
      .cast(campaign)
      .then((r) => setCast(r.cast))
      .catch(() => undefined)
  }, [campaign])

  useEffect(load, [load])

  return (
    <Shell campaign={campaign} section="cast">
      <div className="mx-auto max-w-5xl px-6 py-12">
        <h1 className="text-title font-medium text-ink">Cast</h1>
        <p className="mt-1 text-ui text-ink-dim">Everyone your table has met.</p>

        <div
          className="mt-8 grid gap-4"
          style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(14rem, 1fr))' }}
        >
          {cast.map((member) => (
            <Link
              key={member.id}
              href={`/c/${campaign}/e/${encodeURIComponent(member.id)}`}
              className="flex flex-col gap-2 rounded-md border border-line bg-surface/40 p-3 chrome-row"
            >
              <div className="flex items-center gap-3">
                <Face name={member.name} portrait={member.portrait} />
                <div className="min-w-0">
                  <p className="truncate text-ui text-ink">{member.name}</p>
                  {member.kind && (
                    <p className="text-label uppercase text-ink-faint">{member.kind}</p>
                  )}
                </div>
              </div>

              {member.blurb && (
                <p className="text-ui text-ink-dim">{member.blurb}</p>
              )}

              <div className="mt-auto flex items-center gap-3 pt-1">
                {member.plane && (
                  <SourceMark source={member.plane === 'campaign' ? 'yours' : 'book'} />
                )}
                {member.at_session && (
                  <span className="text-label text-ink-faint">
                    met session {member.at_session.split('-').pop()}
                  </span>
                )}
              </div>
            </Link>
          ))}
        </div>

        {cast.length === 0 && (
          <p className="mt-8 text-ui text-ink-faint">Nobody has been revealed to the table yet.</p>
        )}
      </div>
    </Shell>
  )
}

/** The portrait, or initials in a circle when there is none. NEVER FETCHES
 *  FOR THE EMPTY CASE -- `tableAPI.cast` already joined the portrait id, so
 *  there is nothing to ask for and nothing to show a broken-image icon for. */
function Face({ name, portrait }: { name: string; portrait: string }) {
  if (portrait) {
    return (
      // A PLAIN <img>: the bytes are content-addressed at our own API, which
      // is already immutable and already cached forever.
      /* eslint-disable-next-line @next/next/no-img-element */
      <img
        src={tableAPI.assetURL(portrait)}
        alt=""
        className="h-11 w-11 shrink-0 rounded-full object-cover"
      />
    )
  }
  return (
    <span
      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-overlay text-ui text-ink-dim"
      aria-hidden
    >
      {initials(name)}
    </span>
  )
}

function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) return '?'
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase()
  return (words[0][0] + words[words.length - 1][0]).toUpperCase()
}

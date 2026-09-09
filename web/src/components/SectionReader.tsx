'use client'

import { useEffect, useState } from 'react'
import type { EntityRead, SectionRead } from '@/lib/api'
import { SOURCE } from '@/lib/palette'
import { labAPI } from '@/lib/api'
import { useRuns } from '@/lib/role'
import { PaneHeader } from './ui'

/**
 * The prose behind a heading, for a person to read at a table.
 *
 * THE THING A DM ACTUALLY DOES. The running order listed 547 headings and the
 * material panel listed a cast, and clicking either did nothing -- so "show me
 * the scene I wrote" meant asking the chat and hoping retrieval surfaced it,
 * for text sitting one query away.
 *
 * A DRAWER RATHER THAN A ROUTE. Reading a section is a glance mid-conversation,
 * not a place to navigate to and come back from, and the chat it interrupts is
 * still on screen behind it.
 */
export function SectionReader({
  sectionId,
  campaign,
  onClose,
  onEdited,
  onJump,
  onFocus,
}: {
  sectionId: string | null
  campaign: string | null
  onClose: () => void
  onEdited?: () => void
  /** Follow a name to another section, without closing the drawer. */
  onJump: (sectionId: string) => void
  /** What the DM is now looking at, so the chat can lean on it. FOLLOWS THE
   *  ENTITY: clicking a name in the prose moves the focus onto that name,
   *  because "give me a crew for this" then means his crew. */
  onFocus: (focus: { id: string; label: string }) => void
}) {
  const [section, setSection] = useState<SectionRead | null>(null)
  const [failed, setFailed] = useState('')
  //: What `section` is ABOUT. Compared against the requested id rather than
  //  clearing state synchronously in the effect, which cascades renders --
  //  and which would flash the previous section's prose under the new
  //  heading for a frame, the one thing a provenance-first panel must not do.
  const [loadedFor, setLoadedFor] = useState<string | null>(null)
  //: An entity the reader clicked a NAME to reach. Shown over the section
  //  rather than instead of it: they were reading something, and a name is a
  //  glance away from it and back — so the section stays underneath and the
  //  back arrow returns to exactly where they were.
  const [entity, setEntity] = useState<EntityRead | null>(null)
  //: The edge being rejected, so its own control can say so and the rest of
  //  the list stays clickable.
  const [rejecting, setRejecting] = useState('')

  const openEntity = async (entityId: string) => {
    try {
      const found = await labAPI.entity(entityId, campaign)
      setEntity(found)
      onFocus({ id: found.entity_id, label: found.name })
    } catch (error) {
      setFailed(error instanceof Error ? error.message : String(error))
    }
  }
  //: The draft, while a DM is rewriting. `null` means they are reading --
  //  which is the state to be in by default, because this drawer is opened
  //  mid-session to look something up far more often than to change it.
  const [draft, setDraft] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!sectionId) return
    let cancelled = false
    labAPI
      .section(sectionId, campaign)
      .then((found) => {
        if (cancelled) return
        setSection(found)
        setLoadedFor(sectionId)
        setDraft(null)
        setEntity(null)
        onFocus({ id: found.section_id, label: found.heading })
        setFailed('')
      })
      .catch((error) => {
        if (!cancelled) setFailed(error instanceof Error ? error.message : String(error))
      })
    return () => {
      cancelled = true
    }
  }, [sectionId, campaign, onFocus])

  // Escape closes it, because a drawer that traps you is worse than no
  // drawer. It backs out of EDITING first rather than out of the drawer: a
  // reflex keystroke should not throw away a paragraph somebody just typed.
  useEffect(() => {
    if (!sectionId) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      if (draft !== null) setDraft(null)
      else if (entity) setEntity(null)
      else onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [sectionId, onClose, draft, entity])

  const save = async () => {
    if (draft === null || !campaign || !sectionId || saving) return
    setSaving(true)
    setFailed('')
    try {
      await labAPI.editSection(campaign, sectionId, draft)
      // THE PROSE CHANGED, SO WHAT IT SAYS ABOUT RELATIONSHIPS MAY HAVE. Read
      // back after the write, never inside it. Failure here is not failure of
      // the edit -- the words are saved either way -- so it is caught
      // separately rather than surfacing as "your edit did not go through".
      try {
        await labAPI.deriveEdges(campaign, sectionId)
      } catch {
        /* the edit stands; the guesses can be re-derived later */
      }
      // Re-read rather than patching state locally: `edited` is DERIVED on the
      // server from whether the text still matches what the model wrote, and
      // guessing at it here is how the two come to disagree.
      setSection(await labAPI.section(sectionId, campaign))
      setDraft(null)
      onEdited?.()
    } catch (error) {
      setFailed(error instanceof Error ? error.message : String(error))
    } finally {
      setSaving(false)
    }
  }

  const reject = async (fromId: string, rel: string, toId: string) => {
    if (!campaign || rejecting) return
    setRejecting(toId + rel)
    try {
      await labAPI.rejectEdge(campaign, fromId, rel, toId)
      // RE-READ RATHER THAN SPLICING IT OUT HERE. The server decides what a
      // reader may see -- an `authored` edge is refused rather than rejected --
      // so dropping the row locally would show a verdict that was not reached.
      setSection(await labAPI.section(sectionId!, campaign))
    } catch (error) {
      setFailed(error instanceof Error ? error.message : String(error))
    } finally {
      setRejecting('')
    }
  }

  // Only shown once it is the CURRENT section's content.
  const shown = loadedFor === sectionId ? section : null
  const yours = shown?.plane === 'campaign'
  // Everything the prose names EXCEPT what the section is about. Derived
  // rather than stored, so it cannot fall out of step with `shown.mentions`,
  // which the underlining still needs whole.
  const connected = (shown?.mentions ?? []).filter(
    (named) => named.entity_id !== shown?.describes
  )

  // A PANE NOW, NOT A DRAWER. It was an overlay because the screen had one
  // column to spare; with three it is the middle one, and reading no longer
  // covers up the list you found it in or the conversation about it.
  if (!sectionId) {
    return (
      <div className="flex h-full items-center justify-center rounded-md border border-line/60 bg-surface/20">
        <p className="max-w-xs px-6 text-center text-meta leading-relaxed text-ink-faint">
          Pick a section or something you have made. It opens here, and the
          chat leans on whatever is open.
        </p>
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-md border border-line bg-surface/20">
      <PaneHeader title="Viewer" subtitle={shown?.heading ?? 'Loading…'}>
            {/* ONLY YOUR OWN. The book is not editable and the server refuses
                it either way; offering the button would be a lie the backend
                then has to tell you about. */}
            {yours && draft === null && (
              <button
                onClick={() => setDraft(shown?.text ?? '')}
                className="text-ink-dim hover:text-ink"
              >
                edit
              </button>
            )}
        <button
          onClick={onClose}
          className="text-ink-faint hover:text-ink-dim"
        >
          close
        </button>
      </PaneHeader>

      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        <h2
          className={`mb-2 text-body font-medium ${
            yours ? 'text-yours' : 'text-ink'
          }`}
        >
          {shown?.heading ?? 'Loading…'}
        </h2>

        {/* WHOSE WORD IT IS, said before the prose rather than after it. The
            whole project rests on a DM being able to tell, and a drawer that
            showed the book and their own invention in the same typeface would
            undo that at the moment it matters most. */}
        <p className="mb-4 text-meta text-ink-dim">
          {yours ? (
            <>
              <span className="text-yours">Yours.</span> Written for this
              campaign — the published book does not say this.
            </>
          ) : (
            <>
              <span className="text-book">The book.</span>{' '}
              {shown?.chapter}
            </>
          )}
        </p>

        {failed && <p className="text-ui text-ink-dim">{failed}</p>}

        {entity && (
          <EntityCard
            entity={entity}
            campaign={campaign}
            onBack={() => setEntity(null)}
            onRead={(sectionId) => {
              setEntity(null)
              onJump(sectionId)
            }}
          />
        )}

        {shown && (
          <>
            {draft === null ? (
              <div className="whitespace-pre-wrap text-ui leading-relaxed text-ink">
                <Named
                  text={forReading(shown.text, shown.heading)}
                  mentions={shown.mentions}
                  onOpen={openEntity}
                />
              </div>
            ) : (
              <div>
                {/* THE RAW STORED TEXT, not what `forReading` renders. Editing
                    a tidied copy would save the tidying over the original and
                    quietly lose whatever it dropped. */}
                <textarea
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  rows={16}
                  className="w-full rounded-md border border-line bg-surface/60 p-2 text-ui leading-relaxed focus:border-line"
                />
                <div className="mt-2 flex items-center gap-3 text-meta">
                  <button
                    onClick={save}
                    disabled={saving}
                    className="rounded-md bg-chrome px-3 py-1 font-medium text-ground transition-colors hover:bg-white disabled:opacity-40"
                  >
                    {saving ? 'Saving…' : 'Save'}
                  </button>
                  <button
                    onClick={() => setDraft(null)}
                    className="text-ink-dim hover:text-ink"
                  >
                    cancel (esc)
                  </button>
                  <span className="text-ink-faint">
                    The citations below were made about the original and are
                    not re-checked.
                  </span>
                </div>
              </div>
            )}

            {shown.edited && (
              <p className="mt-3 text-meta text-ink-dim">
                You edited this after it was drafted. The provenance below
                describes the original text and was not re-checked.
              </p>
            )}

            {(shown.from_canon.length > 0 ||
              shown.from_yours.length > 0 ||
              shown.from_context.length > 0 ||
              shown.invented.length > 0) && (
              <div className="mt-6 space-y-3 border-t border-line pt-4 text-meta">
                <Split
                  label="From the book"
                  items={shown.from_canon.map((c) => `${c.claim} ${c.cite}`)}
                  tone="text-book"
                />
                {/* BETWEEN the book and the conversation, because that is
                    where it sits: sourced, checkable, and not canon. A model
                    shown one numbered list of passages files a campaign
                    passage under the book, so this is derived from the cite's
                    plane rather than taken from what the model called it. */}
                <Split
                  label="From your own material"
                  items={shown.from_yours.map((c) => `${c.claim} ${c.cite}`)}
                  tone="text-yours"
                />
                <Split
                  label="From the table"
                  items={shown.from_context}
                  tone="text-table"
                />
                <Split
                  label="Invented"
                  items={shown.invented}
                  tone="text-invented"
                />
              </div>
            )}

            {/* NOT THE SUBJECT ITSELF. A write-up of Captain Saltmarrow names
                her, so she is among its mentions -- correct for underlining
                her in her own prose, and wrong here: her page showed her name
                three times, as the heading, in the text, and as something she
                is connected to. The graph knows which entity a section is
                about, so the reader does not have to infer it from the id.

                ONE HOP FROM THIS SECTION, for reference while reading.
                What a section is connected to IS the set of things it names --
                that is the edge the graph actually holds from a section -- so
                those are the list, with the relationships among them
                underneath when there are any.

                IT USED TO BE THE EDGES OF EVERYTHING NAMED, one hop further
                out, and reading `The Corsair Ambush` that gave "Revel's End
                contains Stables" and two more like it: true of Revel's End,
                which the prose mentions in passing, and nothing to do with the
                scene. */}
            {connected.length > 0 && (
              <div className="mt-6 border-t border-line pt-4">
                <div className="text-label font-medium uppercase tracking-wide text-ink-dim">
                  Connected ({connected.length})
                </div>
                <ul className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-meta">
                  {connected.map((named) => (
                    <li key={named.entity_id}>
                      <button
                        onClick={() => openEntity(named.entity_id)}
                        className={`hover:underline ${
                          named.plane === 'campaign'
                            ? 'text-yours/90'
                            : 'text-ink-dim'
                        }`}
                      >
                        {named.name}
                      </button>
                      {named.kind && (
                        <span className="text-ink-faint"> {named.kind}</span>
                      )}
                    </li>
                  ))}
                </ul>

                {/* Guessed edges dimmed rather than hidden: the extractor is
                    wrong about roughly a third, and a DM deciding whether to
                    lean on one needs to see which kind it is. */}
                {shown.connections.length > 0 && (
                  <ul className="mt-2 space-y-0.5 text-meta">
                    {shown.connections.map((edge, index) => (
                      <li
                        key={`${edge.from}-${edge.rel}-${edge.to_id}-${index}`}
                        className={`group/edge ${
                          edge.status === 'accepted' ? '' : 'opacity-60'
                        }`}
                      >
                        <span className="text-ink-dim">{edge.from}</span>{' '}
                        <span className="text-ink-faint">
                          {edge.rel.toLowerCase().replace(/_/g, ' ')}
                        </span>{' '}
                        <button
                          onClick={() => openEntity(edge.to_id)}
                          className={`hover:underline ${
                            edge.plane === 'campaign'
                              ? 'text-yours/90'
                              : 'text-ink'
                          }`}
                        >
                          {edge.to}
                        </button>
                        {edge.status !== 'accepted' && (
                          <span className="text-ink-faint"> · guessed</span>
                        )}
                        {/* SAY NO, AND HAVE IT STAY SAID. Deleting a guess only
                            removed it until the next read-back proposed the same
                            thing again, so the review loop never closed. An
                            `authored` or `accepted` edge is not a guess and the
                            backend refuses to reject one, so no button is offered
                            for it. */}
                        {edge.status !== 'accepted' && (
                          <button
                            onClick={() => reject(edge.from_id, edge.rel, edge.to_id)}
                            disabled={rejecting === edge.to_id + edge.rel}
                            className="ml-1 text-label text-ink-faint opacity-0 transition-opacity group-hover/edge:opacity-100 hover:text-invented"
                          >
                            {rejecting === edge.to_id + edge.rel ? '…' : 'no'}
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            {shown.cites.length > 0 && (
              <p className="mt-4 border-t border-line pt-3 text-meta text-ink-faint">
                Built on: {shown.cites.join(', ')}
              </p>
            )}
          </>
        )}
      </div>
    </div>
  )
}

/**
 * The stored text as a person reads it, not as the harvester stored it.
 *
 * A section's body is the markdown the book was harvested from, and two parts
 * of it are noise HERE rather than in the graph: the H1 repeats the heading
 * printed two lines above it, and an image is a D&D Beyond URL this app does
 * not display. Both stay in the graph -- retrieval and citation want the text
 * exactly as harvested. This is a rendering decision, so it lives at the
 * rendering edge.
 */
export function forReading(text: string, heading: string) {
  const lines = text.split('\n')
  // Only a FIRST heading, and only when it says what the drawer already says.
  // A mid-section H1 is structure the reader should keep.
  const first = lines.findIndex((line) => line.trim() !== '')
  if (first >= 0 && lines[first].replace(/^#+\s*/, '').trim() === heading.trim()) {
    lines.splice(0, first + 1)
  }
  return lines
    .map((line) => {
      // The alt text the harvester carries is the literal word "image", so
      // there is nothing to repeat -- the book's caption is the next line.
      return /^!\[.*?\]\(.*?\)\s*$/.test(line) ? '[illustration]' : line
    })
    .join('\n')
    .trim()
}

/**
 * The prose, with the names the GRAPH says are in it made clickable.
 *
 * WHICH names is not decided here. The mention triangle already records that
 * this section refers to this entity, so the surfaces arrive with the section
 * and this only has to locate them; a reader scanning for names of its own
 * would disagree with retrieval the first time two things shared a spelling,
 * and would light up every "guard" in the book.
 *
 * MATCHED IN THE RENDERED TEXT, not by stored offset. `forReading` drops the
 * H1 and rewrites image lines, so an offset into the raw body points somewhere
 * else by the time a person sees it. Searching for a surface the graph has
 * already vouched for is exact enough: the only thing being guessed is WHERE a
 * confirmed name sits, and a surface that fell inside a dropped line simply
 * is not found, which is the right answer.
 *
 * LONGEST FIRST, so `Captain Saltmarrow` wins over `Saltmarrow` and the short
 * match cannot eat the start of the long one.
 */
function Named({
  text,
  mentions,
  onOpen,
}: {
  text: string
  mentions: SectionRead['mentions']
  onOpen: (entityId: string) => void
}) {
  if (!text) return <span className="text-ink-faint">No prose.</span>
  const surfaces = [...mentions]
    .filter((m) => m.surface)
    .sort((a, b) => b.surface.length - a.surface.length)
  if (surfaces.length === 0) return <>{text}</>

  const pattern = new RegExp(
    `(${surfaces.map((m) => escapeRegExp(m.surface)).join('|')})`,
    'g',
  )
  const bySurface = new Map(surfaces.map((m) => [m.surface, m]))

  return (
    <>
      {text.split(pattern).map((piece, index) => {
        const hit = bySurface.get(piece)
        if (!hit) return <span key={index}>{piece}</span>
        return (
          <button
            key={index}
            onClick={() => onOpen(hit.entity_id)}
            title={`${hit.name}${hit.kind ? ` · ${hit.kind}` : ''}`}
            className={`underline decoration-dotted underline-offset-2 hover:decoration-solid ${
              hit.plane === 'campaign' ? 'text-yours/90' : 'text-ink'
            }`}
          >
            {piece}
          </button>
        )
      })}
    </>
  )
}

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function Split({
  label,
  items,
  tone,
}: {
  label: string
  items: string[]
  tone: string
}) {
  if (items.length === 0) return null
  return (
    <div>
      <div className={`font-medium ${tone}`}>
        {label} <span className="text-ink-faint">({items.length})</span>
      </div>
      <ul className="mt-1 space-y-0.5 text-ink-dim">
        {items.map((item, index) => (
          <li key={index}>· {item}</li>
        ))}
      </ul>
    </div>
  )
}

/**
 * What the graph holds about a name somebody clicked.
 *
 * NOT PROSE, and it says so. Most entities have no write-up — a canon place
 * exists because the book named it, and the honest answer is the record: what
 * it is, whose it is, and every section that names it. That last list is the
 * useful half: a name on its own is a dictionary entry, and the sections are
 * what let a DM follow a thread through the book and their own material at
 * once.
 *
 * `◇ INVENTED` IS THE DM'S NOTE TO THEMSELVES, per `reader.py`, and this
 * popout is opened by clicking a NAME in a section -- reachable from `/lab`,
 * which a player reaches too, token in hand, through the same `Door`. Nothing
 * in the payload stops it: `named_by_book` IS sent to a player, right beside
 * the deliberate `null AS invented`, so a card built only from what it
 * received would tell a player "no section of the book says this name" --
 * the DM's own note, verbatim, about the one figure a player can least
 * afford to doubt. The gate is `runs === true`, never `!== false`: `role.ts`
 * documents `null` as "not known yet", so the in-flight state fails closed
 * and a player never sees the mark blink in and out. No campaign selected
 * (`canon only`, in the lab's own words) means there is no table to ask, so
 * that fails closed too -- `useRuns` is handed `''` and never resolves.
 */
function EntityCard({
  entity,
  campaign,
  onBack,
  onRead,
}: {
  entity: EntityRead
  campaign: string | null
  onBack: () => void
  onRead: (sectionId: string) => void
}) {
  const runs = useRuns(campaign ?? '')
  const yours = entity.plane === 'campaign'
  // THE ONE THING A DM MUST BE ABLE TO TELL. A canon entity that no section
  // names reads exactly like one the book prints, and the card used to assert
  // "The book." over both. 154 of them are kept on purpose -- the extractor
  // title-cased common nouns and described things the book never named -- so
  // the card says which it is rather than the graph quietly deciding. NEVER
  // to a player, which is the `runs === true` clause doing the same job it
  // does on `EntityProfile.tsx` and `Portraits.tsx`: one gate, so the mark
  // above and the paragraph below cannot disagree about who is looking.
  const unnamed = !yours && !entity.named_by_book && runs === true
  return (
    <div className="mb-5 rounded-md border border-line bg-surface/60 p-4">
      <div className="mb-2 flex items-baseline justify-between gap-4">
        <h3
          className={`text-ui font-medium ${
            yours ? 'text-yours' : 'text-ink'
          }`}
        >
          {entity.name}
          {entity.kind && (
            <span className="ml-2 label text-ink-faint">
              {entity.kind}
            </span>
          )}
        </h3>
        <button
          onClick={onBack}
          className="shrink-0 text-meta text-ink-dim hover:text-ink"
        >
          back (esc)
        </button>
      </div>

      <p className="text-meta text-ink-dim">
        {yours ? (
          <>
            <span className="text-yours">Yours.</span> Written for this
            campaign.
          </>
        ) : unnamed ? (
          <>
            {/* INVENTED, per `palette.SOURCE`: the model supplied this name and
                nothing stands behind it. It borrowed `sky`, which names the
                TABLE -- something said in conversation -- and no one said
                these. */}
            <span className={SOURCE.invented}>Not named in the book.</span>{' '}
            {entity.labels.join(' · ').toLowerCase() || 'from extraction'}
          </>
        ) : (
          <>
            <span className="text-book">The book.</span>{' '}
            {entity.labels.join(' · ').toLowerCase() || 'named in the text'}
          </>
        )}
        {entity.role && <> — {entity.role}</>}
      </p>

      {unnamed && (
        <p className="mt-2 rounded-md border border-line bg-surface p-2 text-meta text-invented">
          No section of the book says this name. It was derived when the book
          was read, so what it connects to may well be right — but do not quote
          it as the book&apos;s wording at the table.
        </p>
      )}

      {entity.invented.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-meta text-invented">
          {entity.invented.map((line, index) => (
            <li key={index}>· {line}</li>
          ))}
        </ul>
      )}

      {entity.own_section && (
        <button
          onClick={() => onRead(entity.own_section!)}
          className="mt-3 text-meta text-ink-dim underline hover:text-ink"
        >
          read its write-up
        </button>
      )}

      {/* WHAT EACH PLACE SAYS, not just that it says something. A list of
          headings tells a DM where to go looking; the sentences tell them what
          the thing IS, and they were one hop away the whole time.

          THE BOOK FIRST. Canon is the part they cannot change, and a DM
          checking what is established wants that before what they invented on
          top of it. */}
      {entity.named_in.length > 0 && (
        <div className="mt-3 space-y-3 border-t border-line pt-2">
          {[...entity.named_in]
            .sort((a, b) => Number(a.plane === 'campaign') - Number(b.plane === 'campaign'))
            .map((where) => (
              <div key={where.section_id}>
                <button
                  onClick={() => onRead(where.section_id)}
                  className={`label hover:underline ${
                    where.plane === 'campaign'
                      ? 'text-yours/70'
                      : 'text-book'
                  }`}
                >
                  {where.heading}
                </button>
                <ul className="mt-1 space-y-0.5">
                  {where.says.map((line, index) => (
                    <li key={index} className="text-meta leading-relaxed text-ink-dim">
                      {line}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
        </div>
      )}
    </div>
  )
}

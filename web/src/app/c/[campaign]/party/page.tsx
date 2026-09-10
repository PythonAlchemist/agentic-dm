'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { useParams } from 'next/navigation'

import { Shell } from '@/components/product/Shell'
import { SourceMark } from '@/components/product/SourceMark'
import {
  describeFailure,
  tableAPI,
  type CharacterRow,
  type Found,
  type Held,
  type HeldBefore,
  type Seat,
} from '@/lib/api'
import { CHROME, SOURCE, SOURCE_EDGE, SOURCE_GLYPH } from '@/lib/palette'
import { useRefetchOnFocus } from '@/lib/refetch'
import { useRuns } from '@/lib/role'

/**
 * Whose ledger this page shows depends on whose chair asked.
 *
 * `runs === true`, NEVER `!== false`. `useRuns` returns `null` while the seat
 * is still being resolved, and the in-flight moment has to land on the
 * narrower room -- see `role.ts`. `DmParty` below is the page exactly as it
 * was before this fork existed; `TableParty` is the one built for a chair
 * that isn't the DM's.
 */
export default function PartyPage() {
  const params = useParams<{ campaign: string }>()
  const campaign = decodeURIComponent(params.campaign)
  const runs = useRuns(campaign)

  if (runs === true) {
    return <DmParty campaign={campaign} />
  }
  return <TableParty campaign={campaign} />
}

/**
 * What the table is carrying, and what it was carrying before. The DM's
 * ledger, unchanged by the fork above.
 *
 * GROUPED BY HOLDER, BECAUSE THAT IS THE QUESTION. "What has Ireena got" comes
 * up at a table roughly a hundred times more often than "where is the
 * Sunsword" -- and the second is one click away on any row, which is the right
 * ratio.
 *
 * HANDING OVER IS ONE ACTION, NOT TWO. The graph closes the old holding and
 * opens the new one in a single transaction; a screen offering "take away"
 * and then "give" would let a DM stop halfway and leave the item nowhere.
 *
 * HISTORY IS NEVER DELETED. Dropping an item closes the holding -- that the
 * party carried the Sunsword for six sessions is true whether or not they
 * still do, and it is the only interesting question about an item.
 *
 * THE TABLE LEADS, THE LEDGER FOLLOWS. Spec §4 grants the DM the pen on any
 * character's hit points and obliges a surface for it -- a write reachable
 * only by hand-crafting an HTTP request is not a granted power. One number
 * per row, editable in place; see `HpMark` for why it is deliberately
 * narrower than the player's own room.
 */
function DmParty({ campaign }: { campaign: string }) {
  const [held, setHeld] = useState<Held[]>([])
  const [past, setPast] = useState<{ item: string; rows: HeldBefore[] } | null>(null)
  const [giving, setGiving] = useState<Held | null>(null)
  const [adding, setAdding] = useState(false)
  const [chars, setChars] = useState<CharacterRow[]>([])
  const [failed, setFailed] = useState('')

  const load = useCallback(() => {
    tableAPI
      .inventory(campaign)
      .then((r) => setHeld(r.held))
      .catch((error) => setFailed(describeFailure(error)))
    tableAPI
      .characters(campaign)
      .then((r) => setChars(r.characters))
      .catch((error) => setFailed(describeFailure(error)))
  }, [campaign])

  useEffect(load, [load])

  // QA FINDING 16 -- the DM's own mark is the write this room's "The table"
  // section exists to make; the same staleness applies to the DM's screen,
  // not only the player's. See `character/page.tsx`'s identical call and
  // `useRefetchOnFocus`'s docstring for what a refetch here does and does
  // not fix, and `HpMark`'s own `draft` state for why this does not clobber
  // a mark the DM is mid-typing.
  useRefetchOnFocus(load)

  const byHolder = new Map<string, Held[]>()
  for (const one of held) {
    const key = one.holder ?? 'somebody'
    byHolder.set(key, [...(byHolder.get(key) ?? []), one])
  }

  const hand = (item: string, holder: string) => {
    tableAPI
      .give(campaign, item, holder)
      .then(() => {
        setGiving(null)
        setAdding(false)
        load()
      })
      .catch((error) => setFailed(describeFailure(error)))
  }

  const mark = (pc: string, hp: number) => {
    tableAPI
      .writeVitals(campaign, pc, { hp_current: hp })
      .then(load)
      .catch((error) => setFailed(describeFailure(error)))
  }

  return (
    <Shell campaign={campaign} section="party">
      <div className="mx-auto max-w-3xl px-6 py-12">
        <section className="mb-8">
          <h2 className="label text-ink-faint">The table</h2>
          <ul className="mt-2 flex flex-col">
            {chars.map((c) => (
              <li
                key={c.id}
                className={`flex h-11 items-center gap-3 rounded-md px-2 ${CHROME.row}`}
              >
                <span className="text-ui text-ink">{c.name}</span>
                {/* RAW, NOT `atTable` -- the DM's own roster. The server
                    deliberately hands the DM (`as_dm` in `_shaped`) the real
                    `c.player`, unlike a non-DM's shaped-down local part, so
                    the DM can tell two people apart who happen to share a
                    local part at different domains. Truncating it here threw
                    that fact away -- see `atTable`'s own docstring below,
                    which is why it is never called from this fork. */}
                <span className="text-label text-ink-faint">{c.player}</span>
                <span className="ml-auto flex shrink-0 items-center gap-2">
                  <HpMark
                    value={c.vitals.hp_current}
                    max={c.vitals.hp_max}
                    onSave={(n) => mark(c.id, n)}
                  />
                </span>
              </li>
            ))}
            {chars.length === 0 && !failed && (
              <li className="py-2 text-ui text-ink-faint">No characters yet.</li>
            )}
          </ul>
        </section>

        <div className="flex items-baseline gap-3">
          <h1 className="text-title font-medium text-ink">Carried</h1>
          <button
            onClick={() => setAdding((was) => !was)}
            className="text-label text-ink-dim hover:text-ink"
          >
            {adding ? 'cancel' : 'give the party something'}
          </button>
        </div>

        {adding && (
          <Picker
            campaign={campaign}
            label="which item?"
            kind="ITEM"
            onPick={(item) => hand(item.entity_id, tableAPI.partyId(campaign))}
          />
        )}

        {failed && <p className="mt-3 text-meta text-ink-dim">⚠ {failed}</p>}

        {[...byHolder.entries()].map(([holder, items]) => (
          <section key={holder} className="mt-8">
            <h2 className="label text-ink-faint">
              {holder}
            </h2>
            <ul className="mt-2 flex flex-col">
              {items.map((one) => (
                <li
                  key={one.item_id}
                  className={`flex h-11 items-center gap-3 rounded-md px-2 ${CHROME.row} ${
                    one.plane === 'campaign' ? SOURCE_EDGE.yours : ''
                  }`}
                >
                  <Link
                    href={`/c/${campaign}/e/${encodeURIComponent(one.item_id)}`}
                    className="text-ui text-ink hover:underline"
                  >
                    {one.name}
                  </Link>
                  {one.plane === 'campaign' && (
                    <span className={`shrink-0 text-label ${SOURCE.yours}`}>
                      {SOURCE_GLYPH.yours}
                    </span>
                  )}
                  {one.since_session && (
                    <span className="text-label text-ink-faint">
                      since session {one.since_session}
                    </span>
                  )}
                  <span className="ml-auto flex shrink-0 gap-3">
                    <button
                      onClick={() =>
                        tableAPI
                          .provenance(campaign, one.item_id)
                          .then((r) => setPast({ item: one.name, rows: r.held_by }))
                          .catch(() => undefined)
                      }
                      className="text-label text-ink-faint hover:text-ink-dim"
                    >
                      before this
                    </button>
                    <button
                      onClick={() => setGiving(one)}
                      className="text-label text-ink-dim hover:text-ink"
                    >
                      hand over
                    </button>
                    <button
                      onClick={() =>
                        tableAPI
                          .drop(campaign, one.item_id, one.holder_id ?? '')
                          .then(load)
                          .catch(() => undefined)
                      }
                      className="text-label text-ink-faint hover:text-ink-dim"
                    >
                      drop
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ))}

        {held.length === 0 && !failed && (
          <p className="mt-6 text-ui text-ink-faint">Nobody is carrying anything.</p>
        )}

        {giving && (
          <div className="mt-6">
            <p className="text-ui text-ink-dim">
              Hand {giving.name} to&hellip;{' '}
              <button
                onClick={() => setGiving(null)}
                className="text-label text-ink-faint hover:text-ink-dim"
              >
                cancel
              </button>
            </p>
            <Picker
              campaign={campaign}
              label="who takes it?"
              kind=""
              onPick={(who) => hand(giving.item_id, who.entity_id)}
              extra={{
                entity_id: tableAPI.partyId(campaign),
                name: 'The party',
                plane: 'campaign',
                labels: ['FACTION'],
                named_by_book: false,
              }}
            />
          </div>
        )}

        {past && (
          <section className="mt-8 rounded-md border border-line bg-surface/40 p-3">
            <h2 className="label text-ink-faint">
              {past.item} — every hand it passed through
            </h2>
            <ul className="mt-2 flex flex-col gap-1">
              {past.rows.map((row, i) => (
                <li key={i} className="text-ui text-ink-dim">
                  {row.holder}
                  <span className="ml-2 text-label text-ink-faint">
                    {row.until_session === null
                      ? 'has it now'
                      : row.until_session === ''
                        ? 'gave it up — nobody wrote down when'
                        : `until session ${row.until_session}`}
                  </span>
                </li>
              ))}
            </ul>
            <button
              onClick={() => setPast(null)}
              className="mt-2 text-label text-ink-faint hover:text-ink-dim"
            >
              close
            </button>
          </section>
        )}
      </div>
    </Shell>
  )
}

/**
 * The table's own view: who is seated, what the party carries, and the
 * give/drop a seat-holder is actually permitted to do about it.
 *
 * THE ROSTER IS CHARACTERS UNDER SEATS. `:Entity:PC` is minted now
 * (2026-09-10 spec), so the mockups' hit points stopped being a lie: every
 * character at the table renders under the chair that plays it, with the
 * numbers from its `:Vitals`. A table wants to see all five characters, not
 * five seats -- and a seat with none still renders bare, because a person
 * without a character is still at the table.
 *
 * THE GIVE-BACK IS REAL IN `_may_move`, AND UNREACHABLE FROM HERE. The
 * predicate admits a seat-holder moving what the party or a PC of this
 * campaign holds INTO the party or a PC of this campaign, so on paper
 * returning a thing to the pile works. But `read_inventory` (`table.py`)
 * hands anybody who isn't the DM `party_ledger` and nothing else, so every
 * row this room can ever show is ALREADY the party's -- there is no PC-held
 * row to click "give" on, because a player's only read never returns one.
 * The one destination `of_this_table` admits with no graph lookup at all is
 * the party itself, and giving a party-held row to the party is not a
 * round trip: `inventory.give`'s `CLOSE` stamps the row's own open holding
 * `until_session = ''`, and its `OPEN` creates a fresh edge with
 * `since_session: None` (`CREATE` simply omits an unset property) -- so one
 * click would erase the "since session N" cue this room exists to show and
 * write a phantom "party ... until ''" row into the very history
 * `campaign/inventory.py`'s header ruling says is never destroyed. The
 * round trip this predicate makes possible needs a read a player does not
 * have (a PC-held row to give FROM); until one exists, give is suppressed
 * per-row whenever the holder is already the party -- today, every row --
 * leaving `drop` as this room's only move.
 *
 * THERE IS NO HOLDER TO GROUP BY. `read_inventory` in `table.py` hands anybody
 * who isn't the DM `party_ledger` alone, whatever holder this page asks for --
 * so every row this room ever sees already belongs to the party. Grouping by
 * holder, the DM room's whole premise, would draw one group of one every time.
 *
 * THE GIVE MECHANISM STAYS, DORMANT ON PURPOSE. `Picker`'s `search={false}`
 * mode, `hand()`, and the party-as-`extra` destination are kept rather than
 * deleted: the per-row suppression above means they simply never render
 * today, and the day a player's read widens to include a PC-held row (the
 * missing half of the round trip), the same condition correctly re-enables
 * giving it back -- to the one destination `of_this_table` permits with no
 * lookup, offered by name rather than by a search box that could surface
 * something `_may_move` would then 403 on submission.
 *
 * SIZED FOR N, NOT FOUR. The roster and the haul are plain lists with no
 * fixed row count; a table of one and a table of nine render the same markup.
 *
 * THE ROSTER NAMES PEOPLE, IT DOES NOT PUBLISH THEIR EMAIL. `seat.reader` is
 * whatever `auth.identify` resolved, and for an account-seated player that
 * falls through to `identity.who_holds` -- "the email behind this token
 * fingerprint". `/seats` now shapes this away from the server itself:
 * `_seat_name` in `table.py` hands a non-DM seat the local part only, in the
 * same `reader` field, so this room shows every teammate a name rather than
 * an address. `atTable` below is defence in depth on top of that, a no-op on
 * the local part it now receives. The precedent is one component away:
 * `Sittings` says "3 of 5" rather than naming who answered.
 *
 * DROP ASKS TWICE, BECAUSE THE GRAPH CANNOT ASK AGAIN. From this chair the
 * click is irreversible: `DROP` stamps `until_session = ''`, `PARTY_LEDGER`
 * filters `until_session IS NULL` so the row leaves the only inventory read a
 * player has, and `party_holds` then goes false while `pc_holds` was never
 * true -- so handing it back falls to `guard` and 403s. The item is gone until
 * the DM re-gives it, with an undated close in its history. Round 2 suppressed
 * `give` for the smaller sin of stamping over one `since_session`; the same
 * reasoning refuses to let one unconfirmed click close the holding outright.
 * A confirm, not a disabled control: dropping a thing is a real move a table
 * makes, and this room has no other.
 */
function TableParty({ campaign }: { campaign: string }) {
  const [seats, setSeats] = useState<Seat[]>([])
  const [held, setHeld] = useState<Held[]>([])
  const [chars, setChars] = useState<CharacterRow[]>([])
  const [giving, setGiving] = useState<Held | null>(null)
  const [dropping, setDropping] = useState<Held | null>(null)
  const [failed, setFailed] = useState('')

  const load = useCallback(() => {
    // BOTH FAILURES GO TO `failed`, NEITHER SWALLOWED. A dropped seats fetch
    // used to render "Nobody else is seated yet." on a request that never
    // answered -- an error dressed up as a fact about the table, the same
    // class of lie this room's own docstring objects to for hit points.
    tableAPI.seats(campaign).then((r) => setSeats(r.seats)).catch((error) => setFailed(describeFailure(error)))
    tableAPI
      .inventory(campaign)
      .then((r) => setHeld(r.held))
      .catch((error) => setFailed(describeFailure(error)))
    tableAPI
      .characters(campaign)
      .then((r) => setChars(r.characters))
      .catch((error) => setFailed(describeFailure(error)))
  }, [campaign])

  useEffect(load, [load])

  const hand = (item: string, holder: string) => {
    tableAPI
      .give(campaign, item, holder)
      .then(() => {
        setGiving(null)
        load()
      })
      .catch((error) => setFailed(describeFailure(error)))
  }

  const drop = (one: Held) => {
    tableAPI
      .drop(campaign, one.item_id, one.holder_id ?? tableAPI.partyId(campaign))
      .then(() => {
        setDropping(null)
        load()
      })
      .catch((error) => setFailed(describeFailure(error)))
  }

  return (
    <Shell campaign={campaign} section="party">
      <div className="mx-auto max-w-3xl px-6 py-12">
        <h1 className="text-title font-medium text-ink">Party</h1>

        {failed && <p className="mt-3 text-meta text-ink-dim">⚠ {failed}</p>}

        <section className="mt-8">
          <h2 className="label text-ink-faint">At the table</h2>
          <ul className="mt-2 flex flex-col">
            {seats.map((seat, index) => {
              // BOTH SIDES OF THE MATCH ARE DISPLAY-SHAPED THE SAME WAY:
              // `/seats` and `/characters` each hand a non-DM the local part
              // (`_seat_name`), so `atTable` on both is a no-op for a player
              // and makes the DM's exact strings match too.
              const played = chars.filter(
                (c) => atTable(c.player) === atTable(seat.reader),
              )
              return (
                // INDEX, NOT `seat.reader`. The server now truncates `reader`
                // to a display name for non-DM viewers, so two players sharing
                // a local part (kira@a.com, kira@b.com) collide on the same
                // key. The list is server-ordered and static within a render,
                // so the index is stable where the name no longer is.
                <li key={index} className="py-1">
                  <div className={`flex h-9 items-center gap-3 rounded-md px-2 ${CHROME.row}`}>
                    {/* THE LOCAL PART, NOT THE WHOLE ADDRESS -- see `atTable`
                        below. */}
                    <span className="text-ui text-ink">{atTable(seat.reader)}</span>
                    <span className="label text-ink-faint">{seat.role}</span>
                  </div>
                  {played.map((c) => (
                    <div key={c.id} className="flex h-8 items-center gap-3 rounded-md px-2 pl-6">
                      <span className="text-ui text-ink-dim">{c.name}</span>
                      {c.active && played.length > 1 && (
                        <span className="text-label text-ink-faint">playing</span>
                      )}
                      <span className="ml-auto shrink-0 text-label text-ink-faint">
                        {c.vitals.hp_current} / {c.vitals.hp_max} HP
                      </span>
                    </div>
                  ))}
                </li>
              )
            })}
            {seats.length === 0 && !failed && (
              <li className="py-2 text-ui text-ink-faint">Nobody has a seat at this table yet.</li>
            )}
          </ul>
        </section>

        <section className="mt-8">
          <h2 className="label text-ink-faint">What the party carries</h2>

          <ul className="mt-2 flex flex-col">
            {held.map((one) => (
              <li
                key={one.item_id}
                className={`flex h-11 items-center gap-3 rounded-md px-2 ${CHROME.row} ${
                  one.plane === 'campaign' ? SOURCE_EDGE.yours : ''
                }`}
              >
                <Link
                  href={`/c/${campaign}/e/${encodeURIComponent(one.item_id)}`}
                  className="text-ui text-ink hover:underline"
                >
                  {one.name}
                </Link>
                {one.plane === 'campaign' && <SourceMark source="yours" />}
                {one.since_session && (
                  <span className="text-label text-ink-faint">
                    since session {one.since_session}
                  </span>
                )}
                <span className="ml-auto flex shrink-0 gap-3">
                  {/* SUPPRESSED WHEN THE ROW IS ALREADY THE PARTY'S -- see
                      the docstring above. That is every row today, since a
                      player's read never returns anything else; giving a
                      party-held row to the party would only stamp over its
                      own `since_session` for nothing. */}
                  {one.holder_id !== tableAPI.partyId(campaign) && (
                    <button
                      onClick={() => setGiving(one)}
                      className="text-label text-ink-dim hover:text-ink"
                    >
                      give
                    </button>
                  )}
                  {/* ASKED FOR TWICE, BECAUSE IT CANNOT BE ASKED FOR AGAIN
                      -- see the docstring above. The confirm replaces the
                      button in the row it belongs to, so there is never a
                      question about which item is about to go. */}
                  {dropping?.item_id === one.item_id ? (
                    <span className="flex shrink-0 items-baseline gap-2">
                      <span className="text-label text-ink-dim">
                        drop {one.name}?
                      </span>
                      <button
                        onClick={() => drop(one)}
                        className="text-label text-ink-dim hover:text-ink"
                      >
                        yes
                      </button>
                      <span className="text-label text-ink-faint">&middot;</span>
                      <button
                        onClick={() => setDropping(null)}
                        className="text-label text-ink-faint hover:text-ink-dim"
                      >
                        cancel
                      </button>
                    </span>
                  ) : (
                    <button
                      onClick={() => setDropping(one)}
                      className="text-label text-ink-faint hover:text-ink-dim"
                    >
                      drop
                    </button>
                  )}
                </span>
              </li>
            ))}
          </ul>

          {held.length === 0 && !failed && (
            <p className="mt-6 text-ui text-ink-faint">The party is carrying nothing.</p>
          )}
        </section>

        {giving && (
          <div className="mt-6">
            <p className="text-ui text-ink-dim">
              Give {giving.name} back to&hellip;{' '}
              <button
                onClick={() => setGiving(null)}
                className="text-label text-ink-faint hover:text-ink-dim"
              >
                cancel
              </button>
            </p>
            {/* `search={false}`: THE PARTY IS THE ONLY DESTINATION THIS ROOM
                OFFERS, AND IT IS FIXED, NOT TYPED -- see the docstring above.
                A free-text box here could surface some other revealed entity
                that `_may_move` would then refuse on submission, which is
                exactly the control this project's rooms do not get to offer. */}
            <Picker
              campaign={campaign}
              search={false}
              onPick={(who) => hand(giving.item_id, who.entity_id)}
              extra={{
                entity_id: tableAPI.partyId(campaign),
                name: 'The party',
                plane: 'campaign',
                labels: ['FACTION'],
                named_by_book: false,
              }}
            />
          </div>
        )}
      </div>
    </Shell>
  )
}

/** Search this table's cast. `extra` prepends a row the graph has no id for
 *  yet -- the party, before anything has been given to it.
 *
 *  `search`, DEFAULTED TRUE, IS FALSE FOR A PICKER WITH EXACTLY ONE VALID
 *  CHOICE. A text box that can query the whole graph is right for the DM,
 *  who may hand an item to anyone; it is wrong for a picker whose only
 *  admissible answer is `extra`, because typing into it could surface some
 *  other entity that the caller is not actually permitted to choose. With
 *  `search={false}` neither the input nor the network call exists -- there
 *  is nothing to type into and nothing it could return. */
function Picker({
  campaign,
  label = '',
  kind = '',
  onPick,
  extra,
  search = true,
}: {
  campaign: string
  label?: string
  kind?: string
  onPick: (entity: Found) => void
  extra?: Found
  search?: boolean
}) {
  const [q, setQ] = useState('')
  const [found, setFound] = useState<Found[]>([])

  useEffect(() => {
    if (!search || !q.trim()) return
    let cancelled = false
    tableAPI
      .search(campaign, q, kind)
      .then((r) => !cancelled && setFound(r.found))
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [search, q, campaign, kind])

  const shown = search && q.trim() ? found : []
  const rows = extra ? [extra, ...shown] : shown

  return (
    <div className="mt-3 max-w-sm rounded-md border border-line bg-surface/50 p-2">
      {search && (
        <input
          autoFocus
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={label}
          className={`w-full rounded-md bg-overlay px-2 py-1 text-ui text-ink`}
        />
      )}
      <ul className="mt-1 flex max-h-48 flex-col overflow-y-auto">
        {rows.map((entity) => (
          <li key={entity.entity_id}>
            <button
              onClick={() => onPick(entity)}
              className="flex w-full items-baseline gap-2 rounded-md px-1.5 py-1 text-left text-ui hover:bg-overlay"
            >
              <span className="text-ink">{entity.name}</span>
              {entity.plane === 'campaign' && (
                <span className={`text-label ${SOURCE.yours}`}>
                  {SOURCE_GLYPH.yours}
                </span>
              )}
              <span className="ml-auto label text-ink-faint">
                {entity.labels.join(' ').toLowerCase()}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** THE DM'S SURFACE IS ONE NUMBER, DELIBERATELY NARROWER than the player's
 *  own Character room. Spec §4: "take twelve damage" is what a DM marks, and
 *  this is the screen showing everyone at once, which is what that needs.
 *  Conditions, death saves and notes are the player's own bookkeeping and
 *  live in their room. The write is the same `POST /character/state` either
 *  way, so the `by`/`at` stamp lands here too and the player's room says who
 *  moved their numbers. */
function HpMark({
  value,
  max,
  onSave,
}: {
  value: number
  max: number
  onSave: (n: number) => void
}) {
  const [draft, setDraft] = useState<string | null>(null)
  return (
    <>
      <input
        aria-label="hit points"
        value={draft ?? String(value)}
        onChange={(e) => setDraft(e.target.value)}
        // See `character/page.tsx`'s `NumberTile`: a number pad, not a
        // QWERTY keyboard, for the DM marking damage on a phone mid-fight.
        inputMode="numeric"
        pattern="[0-9]*"
        className="w-12 rounded-md bg-overlay px-1 py-0.5 text-right text-ui text-ink"
      />
      <span className="text-label text-ink-faint">/ {max} HP</span>
      {draft !== null &&
        draft.trim() !== String(value) &&
        Number.isInteger(Number(draft)) && (
          <button
            onClick={() => {
              onSave(Number(draft))
              setDraft(null)
            }}
            className="text-label text-ink-dim hover:text-ink"
          >
            save
          </button>
        )}
    </>
  )
}

/** The name to put on a chair.
 *
 *  THE LOCAL PART, AND THE WHOLE STRING WHEN THERE IS NO `@`. A seat's
 *  `reader` is whatever identified the token: on an env-key deployment that is
 *  a name somebody chose (`alice`), and on an account deployment it is an
 *  email address, because `auth.identify` falls through to
 *  `identity.who_holds`. A roster needs to tell six people apart, which the
 *  part before the `@` does; the domain after it is contact information they
 *  did not publish to each other by sitting down. Truncating rather than
 *  hashing keeps the row readable -- "kira" is who they are at this table.
 *
 *  `/seats` NOW DERIVES THE DISPLAY NAME SERVER-SIDE for non-DM seats
 *  (`_seat_name` in `table.py`), so the address never reaches this screen in
 *  the first place. `atTable` remains as defence in depth -- and is a no-op
 *  on the local part it now receives.
 *
 *  CALLED ONLY FROM `TableParty`, NEVER FROM `DmParty`. That "no-op" claim is
 *  true for a player, because the server shapes their value first -- it was
 *  NOT true of `DmParty`'s own roster, which the server deliberately hands
 *  the real, unshaped address (`as_dm` in `_shaped`), because the DM is the
 *  one person entitled to tell two same-local-part players apart. Calling
 *  this function there truncated that real address right back down to a
 *  local part, live: `qa.mail@example.com` rendered as `qa.mail` on the DM's
 *  own screen (QA finding 4) -- a no-op for the reader this function was
 *  written for, and silent data loss for the one caller that fed it
 *  something else. `DmParty` renders `c.player` raw instead. */
function atTable(reader: string): string {
  const at = reader.indexOf('@')
  return at === -1 ? reader : reader.slice(0, at)
}

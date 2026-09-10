'use client'

import { useCallback, useEffect, useState } from 'react'
import { useParams } from 'next/navigation'

import { Shell } from '@/components/product/Shell'
import { tableAPI, type CharacterOne, type CharacterRow } from '@/lib/api'
import { CHROME } from '@/lib/palette'

/**
 * The live state IS the room. The sheet stays on D&D Beyond, where the
 * players already keep it; this room holds what changes on a Thursday --
 * hit points, temp, hit dice, death saves, conditions, your own notes --
 * and nothing that changes at level-up.
 *
 * THE ATTRIBUTION LINE IS THE PRICE OF THE DM's PEN. The DM may write these
 * numbers ("take twelve damage" is a thing a table does), so whenever the
 * last writer was not the reader looking, the room says who it was --
 * otherwise a player finds their HP different with no explanation and no
 * way to ask. `by_me` is computed server-side, because the name handed to a
 * player is display-shaped and cannot be compared to a reader string here.
 *
 * THE SWITCHER APPEARS ONLY WITH SOMETHING TO SWITCH. One person at this
 * table plays two characters; everyone else would get a one-button control
 * that does nothing. Switching is own-seat-only on the server, so only
 * `mine` rows are offered.
 */
export default function CharacterPage() {
  const params = useParams<{ campaign: string }>()
  const campaign = decodeURIComponent(params.campaign)

  const [mine, setMine] = useState<CharacterRow[] | null>(null)
  const [one, setOne] = useState<CharacterOne | null>(null)
  const [failed, setFailed] = useState('')

  const load = useCallback(() => {
    tableAPI
      .characters(campaign)
      .then((r) => {
        const own = r.characters.filter((c) => c.mine)
        setMine(own)
        const active = own.find((c) => c.active) ?? own[0]
        if (active) {
          tableAPI.character(campaign, active.id).then(setOne).catch(() => undefined)
        } else {
          setOne(null)
        }
      })
      .catch((error) => setFailed(String(error)))
  }, [campaign])

  useEffect(load, [load])

  const write = (patch: Record<string, number | string[] | string>) => {
    if (!one) return
    tableAPI
      .writeVitals(campaign, one.id, patch)
      .then(load)
      .catch((error) => setFailed(String(error).replace(/^Error:\s*/, '')))
  }

  const choose = (pc: string) => {
    tableAPI
      .chooseCharacter(campaign, pc)
      .then(load)
      .catch((error) => setFailed(String(error).replace(/^Error:\s*/, '')))
  }

  return (
    <Shell campaign={campaign} section="character">
      <div className="mx-auto max-w-3xl px-6 py-12">
        {failed && <p className="mb-3 text-meta text-ink-dim">⚠ {failed}</p>}

        {mine !== null && mine.length === 0 && <Mint campaign={campaign} onMade={load} />}

        {one && (
          <>
            <div className="flex items-baseline gap-3">
              <h1 className="text-title font-medium text-ink">{one.name}</h1>
              {mine !== null && mine.length > 1 && (
                <span className="flex gap-2">
                  {mine.map((c) =>
                    c.id === one.id ? (
                      <span key={c.id} className="text-label text-ink">{c.name}</span>
                    ) : (
                      <button
                        key={c.id}
                        onClick={() => choose(c.id)}
                        className="text-label text-ink-faint hover:text-ink-dim"
                      >
                        {c.name}
                      </button>
                    ),
                  )}
                </span>
              )}
            </div>

            {/* WHO MOVED MY NUMBERS. Only when it was not you. */}
            {one.by && !one.by_me && (
              <p className="mt-1 text-meta text-ink-faint">
                last changed by {one.by}
                {one.at ? ` · ${one.at}` : ''}
              </p>
            )}

            <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-3">
              <NumberTile
                label="current HP"
                shown={`${one.vitals.hp_current} / ${one.vitals.hp_max}`}
                value={one.vitals.hp_current}
                onSave={(n) => write({ hp_current: n })}
              />
              <NumberTile
                label="max HP"
                value={one.vitals.hp_max}
                onSave={(n) => write({ hp_max: n })}
              />
              <NumberTile
                label="temp HP"
                value={one.vitals.temp}
                onSave={(n) => write({ temp: n })}
              />
              <NumberTile
                label="hit dice left"
                value={one.vitals.hit_dice_left}
                onSave={(n) => write({ hit_dice_left: n })}
              />
              <NumberTile
                label="death saves ✓"
                value={one.vitals.saves_ok}
                onSave={(n) => write({ saves_ok: n })}
              />
              <NumberTile
                label="death saves ✗"
                value={one.vitals.saves_fail}
                onSave={(n) => write({ saves_fail: n })}
              />
            </div>

            <Conditions
              conditions={one.vitals.conditions}
              onChange={(next) => write({ conditions: next })}
            />

            <Notes notes={one.vitals.notes} onSave={(text) => write({ notes: text })} />
          </>
        )}
      </div>
    </Shell>
  )
}

/** One number, edited in place. The save button appears only once the draft
 *  is a whole number that differs from what the graph holds. */
function NumberTile({
  label,
  value,
  shown,
  onSave,
}: {
  label: string
  value: number
  shown?: string
  onSave: (n: number) => void
}) {
  const [draft, setDraft] = useState<string | null>(null)
  return (
    <div className="rounded-md border border-line bg-surface/40 p-3">
      <p className="label text-ink-faint">{label}</p>
      {shown && <p className="mt-1 text-ui text-ink">{shown}</p>}
      <div className="mt-1 flex items-center gap-2">
        <input
          aria-label={label}
          value={draft ?? String(value)}
          onChange={(e) => setDraft(e.target.value)}
          className="w-16 rounded-md bg-overlay px-2 py-1 text-ui text-ink"
        />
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
      </div>
    </div>
  )
}

function Conditions({
  conditions,
  onChange,
}: {
  conditions: string[]
  onChange: (next: string[]) => void
}) {
  const [adding, setAdding] = useState('')
  return (
    <section className="mt-6">
      <h2 className="label text-ink-faint">Conditions</h2>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {conditions.map((c) => (
          <span
            key={c}
            className={`flex items-center gap-1 rounded-md px-2 py-1 text-ui text-ink ${CHROME.row}`}
          >
            {c}
            <button
              aria-label={`clear ${c}`}
              onClick={() => onChange(conditions.filter((x) => x !== c))}
              className="text-label text-ink-faint hover:text-ink-dim"
            >
              ×
            </button>
          </span>
        ))}
        <input
          aria-label="add condition"
          value={adding}
          placeholder="add…"
          onChange={(e) => setAdding(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && adding.trim()) {
              onChange([...conditions, adding.trim().toLowerCase()])
              setAdding('')
            }
          }}
          className="w-24 rounded-md bg-overlay px-2 py-1 text-ui text-ink"
        />
      </div>
    </section>
  )
}

function Notes({ notes, onSave }: { notes: string; onSave: (text: string) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  return (
    <section className="mt-6">
      <h2 className="label text-ink-faint">Notes</h2>
      <textarea
        aria-label="notes"
        value={draft ?? notes}
        onChange={(e) => setDraft(e.target.value)}
        rows={4}
        className="mt-2 w-full rounded-md bg-overlay px-2 py-1 text-ui text-ink"
      />
      {draft !== null && draft !== notes && (
        <button
          onClick={() => {
            onSave(draft)
            setDraft(null)
          }}
          className="text-label text-ink-dim hover:text-ink"
        >
          save
        </button>
      )}
    </section>
  )
}

/** The empty state is a door, not a wall: the seat's first character is made
 *  right here, and the server makes it active. */
function Mint({ campaign, onMade }: { campaign: string; onMade: () => void }) {
  const [name, setName] = useState('')
  const [hpMax, setHpMax] = useState('')
  const [failed, setFailed] = useState('')
  return (
    <div className="max-w-sm">
      <h1 className="text-title font-medium text-ink">Your character</h1>
      <p className="mt-1 text-ui text-ink-dim">
        Nobody yet. The sheet stays on D&amp;D Beyond — this room keeps what
        changes at the table.
      </p>
      {failed && <p className="mt-2 text-meta text-ink-dim">⚠ {failed}</p>}
      <label className="mt-4 block text-label text-ink-faint" htmlFor="pc-name">
        name
      </label>
      <input
        id="pc-name"
        aria-label="name"
        value={name}
        onChange={(e) => setName(e.target.value)}
        className="mt-1 w-full rounded-md bg-overlay px-2 py-1 text-ui text-ink"
      />
      <label className="mt-3 block text-label text-ink-faint" htmlFor="pc-hp">
        max HP
      </label>
      <input
        id="pc-hp"
        aria-label="max HP"
        value={hpMax}
        onChange={(e) => setHpMax(e.target.value)}
        className="mt-1 w-24 rounded-md bg-overlay px-2 py-1 text-ui text-ink"
      />
      <button
        onClick={() =>
          tableAPI
            .createCharacter(campaign, name.trim(), Number(hpMax))
            .then(onMade)
            .catch((error) => setFailed(String(error).replace(/^Error:\s*/, '')))
        }
        disabled={!name.trim() || !Number.isInteger(Number(hpMax)) || Number(hpMax) < 1}
        className="mt-4 rounded-md border border-line px-3 py-1 text-ui text-ink hover:bg-overlay disabled:opacity-40"
      >
        Make your character
      </button>
    </div>
  )
}

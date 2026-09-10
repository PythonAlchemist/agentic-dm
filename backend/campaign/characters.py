"""Who a seat plays, and the numbers a Thursday moves.

YOU `PLAYS_IN` A TABLE; YOU `PLAYS` A CHARACTER. `roles.py` states the first
half: a `:Player` is a seat, apparatus, not the character they play. This
module supplies the second half -- the `:Entity:PC` in the campaign plane that
`inventory.py`'s `IS_PC` has matched against since before one existed.

IDENTITY IS PLANED; VITALS ARE NOT. A character existing in this campaign is a
claim about the world (`plane:'campaign'`, id `hb:<slug>:<name-slug>`, the
shape every campaign mint wears). Its current hit points are table
bookkeeping, so they live on a separate `:Vitals` apparatus node with no
`plane` -- the same rule `:Player`, `:Session` and `:Asset` follow, recorded
in `schema.APPARATUS_LABELS`. Mixing both on one node would make every
plane-scoped query know which half it meant. `:Vitals` carries `campaign` so
`delete_campaign` sweeps it from `CAMPAIGN_OWNED_LABELS` like everything else
a table mints.

EXACTLY ONE ACTIVE PER (PLAYER, CAMPAIGN), ENFORCED IN THE WRITE. Setting one
active clears the others in the same statement, so the invariant cannot
drift; creating a seat's first character makes it active, because a seat with
characters and no active one is a bug, not a state.

ONE STAMP PER NODE, PER WRITE. `by`/`at` answer "who just changed this?", not
"show me the history" -- the spec records the append-only upgrade path if the
finer question ever matters.
"""

from __future__ import annotations

from backend.campaign.homebrew import slugify
from backend.campaign.model import mint_id

#: The whole surface a state write may touch. A key outside this set is
#: refused, not ignored -- silently dropping a typo'd field would make "my
#: heal didn't land" a bug that looks like a rules disagreement.
WRITABLE = frozenset({
    "hp_current", "hp_max", "temp", "hit_dice_left",
    "saves_ok", "saves_fail", "conditions", "notes",
})

#: A condition renders as an inline chip beside its siblings. Unbounded text
#: was accepted and persisted (a 60-character run was seen live) and breaks
#: that row on a phone, which is the players' device -- the same reasoning
#: that ranges death saves and floors `hp_max` applies here.
CONDITION_MAX_LEN = 24

#: A NAME BECOMES A URL PATH SEGMENT AND A GRAPH ID (`mint_id(slug,
#: slugify(name))`), never a good place for unbounded free text -- and
#: `CONDITION_MAX_LEN` above already bounds the OTHER free text this module
#: accepts, which left the name as the one validator with nothing at all (a
#: 57-character name was accepted live and minted without complaint).
#: Generous rather than tight: a name is prose a player chose for themselves,
#: not a chip that has to fit beside its siblings in one row the way a
#: condition does, and the Party roster renders it today with room to spare.
NAME_MAX_LEN = 80

#: SCOPED BY `campaign`, to agree with what `create`'s message claims. The
#: id is a `mint_id(slug, ...)`, so today it already encodes the campaign and
#: no id could collide across two tables -- but a check that reads narrower
#: than its own words describe is the defect class this project is strict
#: about, and this makes the query say exactly what the message says rather
#: than trusting the id scheme to keep them in agreement.
EXISTS = """
MATCH (pc:Entity {id:$id, campaign:$slug}) RETURN count(pc) AS n
"""

#: A `MATCH` on the campaign AND the seat, never a `MERGE` -- the ruling
#: `ownership.claim`, `roles.seat` and `inventory.ensure_party` all make: a
#: typo must not conjure a table, and a character must hang under a chair
#: that exists. `actives` is counted BEFORE the create, so the first
#: character a seat ever gets is born active and later ones are not.
CREATE = """
MATCH (c:Campaign {slug:$slug})
MATCH (p:Player {reader:$player, campaign:$slug})
OPTIONAL MATCH (p)-[o:PLAYS]->(:Entity:PC) WHERE o.active
WITH p, count(o) AS actives
CREATE (pc:Entity:PC {id:$id, name:$name, campaign:$slug, plane:'campaign',
                      status:'authored', kind:'pc'})
CREATE (v:Vitals {campaign:$slug, hp_current:$hp_max, hp_max:$hp_max, temp:0,
                  hit_dice_left:0, saves_ok:0, saves_fail:0, conditions:[],
                  notes:'', by:$by, at:$at})
CREATE (pc)-[:VITALS]->(v)
CREATE (p)-[:PLAYS {active: actives = 0}]->(pc)
RETURN pc.id AS id, pc.name AS name, actives = 0 AS active
"""

#: THE CHECK AND THE CLEAR ARE ONE QUERY. The first MATCH proves the reader
#: plays the target; if it fails, the SET never runs, so a refused switch
#: cannot strip the caller's own active edge on its way to refusing.
SET_ACTIVE = """
MATCH (p:Player {reader:$reader, campaign:$slug})
      -[:PLAYS]->(target:Entity:PC {id:$pc, campaign:$slug})
WITH p, target
MATCH (p)-[r:PLAYS]->(pc:Entity:PC)
SET r.active = (pc.id = $pc)
WITH DISTINCT target
RETURN target.id AS id, target.name AS name
"""

WRITE_STATE = """
MATCH (:Entity:PC {id:$pc, campaign:$slug})-[:VITALS]->(v:Vitals)
SET v += $fields, v.by = $by, v.at = $at
RETURN v{.hp_current, .hp_max, .temp, .hit_dice_left, .saves_ok,
         .saves_fail, .conditions, .notes} AS vitals
"""

ROSTER = """
MATCH (p:Player {campaign:$slug})-[r:PLAYS]->(pc:Entity:PC {campaign:$slug})
MATCH (pc)-[:VITALS]->(v:Vitals)
RETURN p.reader AS player, coalesce(r.active, false) AS active,
       pc.id AS id, pc.name AS name,
       v{.hp_current, .hp_max, .temp, .hit_dice_left, .saves_ok,
         .saves_fail, .conditions, .notes} AS vitals
ORDER BY p.reader, pc.name
"""

ONE = """
MATCH (p:Player {campaign:$slug})-[r:PLAYS]->(pc:Entity:PC {id:$pc, campaign:$slug})
MATCH (pc)-[:VITALS]->(v:Vitals)
RETURN p.reader AS player, coalesce(r.active, false) AS active,
       pc.id AS id, pc.name AS name,
       v{.hp_current, .hp_max, .temp, .hit_dice_left, .saves_ok,
         .saves_fail, .conditions, .notes} AS vitals,
       v.by AS by, v.at AS at
"""

PLAYER_OF = """
MATCH (p:Player {campaign:$slug})-[:PLAYS]->(:Entity:PC {id:$pc, campaign:$slug})
RETURN p.reader AS player
"""


def create(tx, *, slug: str, player: str, name: str, hp_max: int,
           by: str, at: str) -> dict:
    """Mint a character under a seat. The seat's first one is born active."""
    if not name.strip():
        raise ValueError("a character needs a name")
    if len(name) > NAME_MAX_LEN:
        raise ValueError(f"a character's name is at most {NAME_MAX_LEN} characters")
    if hp_max < 1:
        raise ValueError("a character needs at least 1 hit point to exist")
    pc_id = mint_id(slug, slugify(name))
    if tx.run(EXISTS, {"id": pc_id, "slug": slug}).single()["n"]:
        # SPEAKS IN NAMES, NOT IN `pc_id` -- a player typed a NAME, never the
        # `hb:<slug>:<name-slug>` minting scheme, and has no use for it. Nor
        # does it offer "delete the existing one first": `homebrew.py`'s
        # `AlreadyStored` says that correctly for the DM's homebrew content,
        # which really can be deleted, but a player character never can be
        # (no route, no button, by design) -- so the same sentence copied
        # onto this path told a player to go looking for a control that does
        # not exist. The only actionable advice left is the one that is
        # actually true: pick a different name.
        raise ValueError(
            f"{name!r} is already a character in this campaign -- "
            "try a different name.")
    row = tx.run(CREATE, {"slug": slug, "player": player, "id": pc_id,
                          "name": name, "hp_max": hp_max,
                          "by": by, "at": at}).single()
    if row is None:
        raise ValueError(f"no seat for {player!r} at table {slug!r}")
    return dict(row)


def set_active(tx, *, slug: str, reader: str, pc: str) -> dict:
    """Choose which of THIS reader's characters is the one they are playing.

    Clears the siblings in the same write, so exactly-one-active cannot
    drift; refuses -- without clearing anything -- when the reader does not
    play the named character. Which character a person is playing is not the
    DM's call, so there is deliberately no DM override here.
    """
    row = tx.run(SET_ACTIVE, {"slug": slug, "reader": reader, "pc": pc}).single()
    if row is None:
        raise ValueError(f"{reader!r} does not play {pc!r} at table {slug!r}")
    return dict(row)


def _clean(fields: dict) -> dict:
    """Refuse anything a vitals write may not say, loudly."""
    unknown = set(fields) - WRITABLE
    if unknown:
        raise ValueError(f"not vitals fields: {sorted(unknown)}")
    if not fields:
        raise ValueError("nothing to write")
    for key in ("hp_current", "hp_max", "temp", "hit_dice_left",
                "saves_ok", "saves_fail"):
        if key in fields and not isinstance(fields[key], int):
            raise ValueError(f"{key} must be a whole number")
    for key in ("saves_ok", "saves_fail"):
        if key in fields and not 0 <= fields[key] <= 3:
            raise ValueError(f"{key} is death saves: 0 to 3")
    #: AGREEING WITH `create`, which refuses to mint a character with fewer
    #: than 1 hit point "to exist" -- a state write that let `hp_max` fall to
    #: 0 or below would grant on an existing character the exact state
    #: minting itself refuses to create, which is the same fact checked in
    #: two places and enforced in only one.
    if "hp_max" in fields and fields["hp_max"] < 1:
        raise ValueError("a character needs at least 1 hit point to exist")
    if "conditions" in fields:
        if not (isinstance(fields["conditions"], list)
                and all(isinstance(c, str) for c in fields["conditions"])):
            raise ValueError("conditions is a list of words")
        too_long = [c for c in fields["conditions"] if len(c) > CONDITION_MAX_LEN]
        if too_long:
            raise ValueError(
                f"a condition is at most {CONDITION_MAX_LEN} characters: "
                f"{too_long[0]!r}")
        # DEDUPE HERE, NOT ONLY IN THE CLIENT. The room sends the whole list
        # on every write (`[...conditions, added]`, never an append), so this
        # is the one place that sees exactly what is about to be stored --
        # whether it came from that room, a second client, or a hand-built
        # request. Case-INSENSITIVE, because the bug this closes was never
        # "identical strings twice": the UI already lowercases on add, so
        # every duplicate seen live was already byte-identical, and a client
        # that skipped that step would produce "POISONED" beside "poisoned"
        # -- two spellings of one fact. First occurrence wins, order kept,
        # so re-sending an existing list is a true no-op.
        seen: set[str] = set()
        deduped = []
        for c in fields["conditions"]:
            key = c.strip().lower()
            if key and key not in seen:
                seen.add(key)
                deduped.append(c)
        fields["conditions"] = deduped
    if "notes" in fields and not isinstance(fields["notes"], str):
        raise ValueError("notes is text")
    return fields


def write_state(tx, *, slug: str, pc: str, fields: dict, by: str,
                at: str) -> dict:
    """Write vitals, stamping who and when -- the obligation §4 attaches to
    letting a DM move somebody else's numbers."""
    row = tx.run(WRITE_STATE, {"slug": slug, "pc": pc,
                               "fields": _clean(dict(fields)),
                               "by": by, "at": at}).single()
    if row is None:
        # NOT "no character" -- the route's own 404 (`_may_write_vitals`,
        # via `player_of`) already cleared that case before this ever runs:
        # a PC with no `PLAYS` edge at all is refused there, not here. A
        # `None` row here means `WRITE_STATE`'s `(pc)-[:VITALS]->(v:Vitals)`
        # found no `:Vitals` under a PC that DOES exist -- a broken
        # apparatus, not a missing character -- and the route turns a
        # `ValueError` here into a 400, so the words must say something a
        # 400 means rather than reusing the 404's own sentence.
        raise ValueError(
            f"{pc!r} at table {slug!r} exists but has no vitals to write")
    return dict(row)


def roster(tx, *, slug: str) -> list[dict]:
    """Every character at the table, under the seat that plays it."""
    return [dict(r) for r in tx.run(ROSTER, {"slug": slug})]


def one(tx, *, slug: str, pc: str) -> dict | None:
    """One character with vitals and the attribution stamp."""
    row = tx.run(ONE, {"slug": slug, "pc": pc}).single()
    return dict(row) if row else None


def player_of(tx, *, slug: str, pc: str) -> str:
    """Whose seat this character hangs under -- the write-authority anchor."""
    row = tx.run(PLAYER_OF, {"slug": slug, "pc": pc}).single()
    return str(row["player"]) if row else ""

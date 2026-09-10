# Player characters — design

**Date:** 2026-09-10
**Status:** approved in conversation, ready for an implementation plan
**Supersedes:** the character subsystem in
`docs/superpowers/specs/2026-09-08-player-app-design.md` §6, whose premise no
longer holds.

## 1. Why the earlier design cannot be built

The player-app spec calls the Character room "the D&D Beyond mirror" and splits
the screen by mutability: hit points, temp, conditions, hit dice, death saves,
carried items and notes are editable tiles; everything else is a dense
read-only mirror of the sheet, with the rule stated once and then carried by
the box — **boxed fields change here; everything else is mirrored from D&D
Beyond.**

D&D Beyond serves only *public* characters to an unauthenticated fetch. Four of
this table's five are private, and an authenticated scrape returns race, class
and abilities only. So the mirrored half — the majority of that screen — cannot
be filled for most of the table.

**The ruling: the live state IS the room.** The sheet stays on D&D Beyond,
where the players already keep it. This room holds what changes on a Thursday.
That removes the D&D Beyond dependency from the critical path entirely: nothing
in this design needs `ddb-mcp`, and the mirror can be added later as an
enrichment without reshaping anything here.

## 2. What already exists, and what it dictates

Three decisions are already made by code in the tree, and this design conforms
rather than re-litigating them.

**`:Player` is apparatus; a character is a claim.** `backend/campaign/roles.py`
states it: *"`:Player` IS APPARATUS. It is not a claim about the world -- it is
a seat -- so it carries no `plane` ... It is NOT the character they play: that
is an `:Entity:PC` in the campaign plane, and a person is not their
character."*

**The node shape is already specified.** `backend/campaign/inventory.py`'s
`IS_PC` matches `(:Entity:PC {id:$holder, campaign:$slug})`, and `pc_holds` is
scoped by campaign for a stated reason: the graph holds two published books and
every table's characters at once. So a PC carries BOTH a campaign-prefixed id
and a `campaign` property. This design mints exactly that node — the inventory
code was written against a PC that has never existed, and it gets one.

**Campaign entities mint as `hb:<campaign>:<name-slug>`** via
`campaign.model.mint_id`.

## 3. The shape

    (:Player {reader, campaign})                     apparatus — the person
      -[:PLAYS_IN {role}]->(:Campaign)               existing — the chair
      -[:PLAYS {active}]->(:Entity:PC)               NEW — the character

    (:Entity:PC {id, name, campaign, plane:'campaign'})   NEW — a claim
      -[:VITALS]->(:Vitals)                          NEW — apparatus, no plane

**You `PLAYS_IN` a table; you `PLAYS` a character.** Three names for this idea
exist today — `PLAYS_IN` (the seat, live), `PLAYS_AS` (dead code, see §7), and
the earlier spec's `PLAYS`. This design keeps `PLAYS_IN`, adopts `PLAYS`, and
deletes `PLAYS_AS`.

**Identity is planed; vitals are not.** A character existing in this campaign
is a claim about the world and carries `plane:'campaign'`. Current hit points
are table bookkeeping, not a claim about the fiction, so they live on a
separate apparatus node with no `plane` — the same rule `:Player`, `:Session`
and `:Asset` already follow. Mixing both on one node would make `:Entity:PC`
half claim and half scratchpad, and every plane-scoped query would then have to
know which half it meant.

### `:Vitals`

| Field | Meaning |
|---|---|
| `hp_current`, `hp_max`, `temp` | the numbers a fight moves |
| `hit_dice_left` | between rests |
| `saves_ok`, `saves_fail` | death saves, 0-3 each |
| `conditions` | list of strings; poisoned, prone, and so on |
| `notes` | the player's own scratch |
| `by`, `at` | who last wrote this node, and when |

## 4. Who may write, and why it must say so

**Both the character's own player and the campaign's DM may write vitals.**
This is the decision that departs furthest from how the rest of the app works —
every other write in this codebase is reader-scoped, and `/sitting/answer` is
explicit that *"the answerer comes from the seat, not the body."* A DM writing
another person's numbers is the first exception.

It is the right exception, because it is what a table does: the DM says "take
twelve damage" and marks it.

**It carries an obligation.** If a DM can move a player's hit points, the app
must show WHO moved them, or a player finds their HP different with no
explanation and no way to ask. That is what `by`/`at` on `:Vitals` are for, and
the Character room renders them whenever the last writer was not the reader
looking.

**The limitation, stated rather than hidden:** one stamp per node, per write.
If the DM changes a condition and the player then changes HP, only the later
write is attributed. This answers the question players actually ask — *"who
just changed this?"* — and not *"show me the history of my hit points."* If the
finer question turns out to matter, §8 records the upgrade path.

**THE DM NEEDS SOMEWHERE TO DO IT.** The write authority is only half the
decision; a DM who can change hit points solely by hand-crafting an HTTP request
has not been given the thing this section grants. The DM's Party room already
lists the table — that is where damage gets marked, because it is the screen
showing everyone at once, which is what "take twelve damage" needs. Inline, on
each character's row. Nothing elaborate: the number, editable, stamped like any
other write.

**Nobody else, ever.** Another player at the same table may READ a character's
vitals — the party knows each other's hit points, and the earlier spec's Party
room shows exactly that — but may not write them. A reader with no seat at this
table gets nothing, through the membership predicate `roles.tables_for` that
already exists.

## 5. Two characters, one person

One person at this table plays two characters, and a seat binds a person to a
campaign rather than to a character. So `PLAYS` is one-to-many from the first
commit, with `active` on the edge.

**Exactly one active per (player, campaign).** Setting one active clears the
others in the same write, so the invariant cannot drift. A seat with characters
and no active one is a bug, not a state: creating the first character makes it
active.

The Character room shows the active character with a switcher when there is
more than one. The Party roster lists every character, grouped under the seat
that plays them — a table wants to see all five characters, not five seats.

## 6. Routes

All under `/api/table`, all taking a `Request` — the sweep in
`tests/test_api/test_campaign_ownership.py` now fails the build otherwise.

| Route | Who | Does |
|---|---|---|
| `POST /character` | own seat, or the DM | mints an `:Entity:PC` and its `:Vitals`, links it to the seat, makes it active if it is the first |
| `GET /characters` | any seat at this table | every character at the table, with its seat and active flag |
| `GET /character` | any seat at this table | one character with vitals and attribution |
| `POST /character/active` | own seat only | chooses which of this reader's characters is active |
| `POST /character/state` | own seat, or the DM | writes vitals, stamps `by`/`at` |

`POST /character/active` is own-seat-only deliberately: which character a person
is currently playing is not the DM's call, even though their hit points are.

## 7. Dead apparatus to remove

`backend/graph/operations.py` carries an older, property-based player/character
subsystem built on `(:Entity {entity_type: 'PC'})` and
`(:Entity {entity_type: 'PLAYER'})` rather than on labels. **Eleven functions**,
in two groups:

*On the `PLAYS_AS` character shape, which this design replaces —* `get_player`,
`get_campaign_players`, `link_player_character`, `get_player_characters`,
`set_active_character`, `create_player_character`, `record_session_attendance`,
`get_session_attendees`.

*On the old `PLAYER` entity shape, dead but not this design's business —*
`create_player`, `list_players`, `add_player_to_campaign`. Leave them; note them.

**All eleven have zero callers outside `operations.py`.** The functions in the
first group cross-reference each other internally, which is not the same claim
as being used. The single external hit is a DOCSTRING at
`backend/agents/tools.py:535` — *"session_attendees: List of players from
get_session_attendees()"* — describing a parameter's provenance in prose. It is
not a call, and correcting it is part of the deletion or the prose is left
pointing at nothing.

A CORRECTION WORTH RECORDING, because the method matters more than the fact:
an earlier draft of this section named the function `link_player_to_character`
and claimed zero call sites "verified by grep". The function is called
`link_player_character`. Grepping the wrong name returns zero hits and reads
exactly like confirmation — a check that cannot fail, of the same family as a
test that passes on an empty list. The counts above were re-derived by
enumerating the actual `def` lines first and grepping each name found, rather
than grepping names assumed.

This apparatus predates the `:Entity:PC` label convention this design uses. Left
in place it would mislead the next reader into building against the wrong
shape — the inventory code's `IS_PC` and this dead code disagree about what a
PC even is.

Delete the first group and the `PLAYS_AS` enum entry
(`backend/graph/schema.py:109,161`). Add `PLAYS` to `RelationshipType` and to
`backend/agents/generator.py`'s denylist for the reason already recorded there:
`ATTENDED`, `PLAYS_AS` and their kind are runtime state, not authored world, and
a generator must not invent them. `tests/test_agents/test_generator.py` names
`PLAYS_AS` in four places — a docstring, a set-membership assertion, a fixture
edge and a dropped-edge assertion (lines 418, 422, 437, 439) — and all four move
with it.

## 8. Out of scope, deliberately

**Per-character inventory.** The machinery is already waiting — `pc_holds`,
`IS_PC` and `_may_move` all handle PC holders — but a player's inventory read
is `PARTY_LEDGER`, which hard-binds `holder.id = $party`. Minting characters
does not widen it, so no PC-held row reaches a player and no give destination
appears. Widening that read reopens the give/drop design that took two review
rounds to settle on the player-rooms branch, and it deserves its own pass
rather than riding along here.

**The D&D Beyond mirror.** Additive later: a `ddb_id` on `:Entity:PC` and a
sync route. Nothing in this design blocks it.

**Full vitals history.** The `by`/`at` stamps are the seed. If per-field
history is wanted, the upgrade is an append-only change log with current state
derived — the shape `HOLDS` already uses with `since_session`/`until_session`,
and the shape the adventure log uses. That would be additive: the stamps become
the newest row.

## 9. Testing

- A minted PC has the id shape `hb:<campaign>:<name-slug>`, carries `campaign`,
  and carries `plane:'campaign'`; its `:Vitals` carries no `plane`.
- `IS_PC` and `pc_holds` return true for a real minted PC. Both have only ever
  been exercised against fixtures; this is the first real node they see.
- Exactly one active character per (player, campaign), asserted after creating
  a second and after switching.
- Write authority, all four cases: own player writes, DM writes, ANOTHER
  SEATED PLAYER IS REFUSED, a reader with no seat is refused.
- The attribution stamp names the DM after a DM write, and the room shows it.
- Two characters under one seat both appear in the Party roster.
- A character's vitals are readable by another player at the same table and by
  nobody outside it.

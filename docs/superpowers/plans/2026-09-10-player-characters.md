# Player Characters Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mint real `:Entity:PC` nodes with live-state `:Vitals`, expose the five `/api/table/character*` routes with the seat/DM write-authority rule, and surface the Character room, the character-aware Party roster, and Tonight's "your character" tile — while deleting the dead property-based player/character apparatus.

**Architecture:** Identity is a planed claim (`:Entity:PC {plane:'campaign'}`) minted exactly to the shape `inventory.py`'s `IS_PC` already matches; live numbers are a separate apparatus node (`:Vitals`, no plane) hanging off it by a `VITALS` edge. A `(:Player)-[:PLAYS {active}]->(:Entity:PC)` edge binds seat to character, one-to-many with exactly one active per (player, campaign), enforced inside the write. Routes live in `backend/api/routes/table.py`, gated by the existing `roles.tables_for` / `player.audience` predicates and registered with the ownership/caller sweeps in `tests/test_api/test_campaign_ownership.py`. The frontend adds a sixth player room at `/c/{campaign}/character`, regroups the Party roster under seats with hit points, and wires Tonight's rail tile.

**Tech Stack:** FastAPI + blocking Neo4j driver (sync `def` handlers), pytest against the throwaway Neo4j on 7688; Next.js 16 App Router, React 19, TypeScript strict, vitest + `@testing-library/react`.

**Spec:** `docs/superpowers/specs/2026-09-10-player-characters-design.md` (the authority). Room context: `docs/superpowers/specs/2026-09-08-player-app-design.md` §5, §7.

## Global Constraints

- Python 3.12; `ruff` line-length 100, `select = ["E","F","I","UP"]`.
- Neo4j driver is BLOCKING/sync. Match neighbouring handlers on threadpool usage — every neighbouring handler in `table.py` is a plain sync `def` (FastAPI runs it in its threadpool); the two `async def`s there are the image routes only. Every new route here is a sync `def`.
- Frontend: Next.js 16 App Router, React 19, TypeScript strict, vitest + `@testing-library/react`. `@testing-library/user-event` is NOT a dependency — use `fireEvent`.
- The role gate idiom is `runs === true`, NEVER `!== false` — an in-flight or unknown role fails closed to the player view.
- Backend tests: `.venv/bin/python -m pytest tests/ -q`. Frontend: `cd web && npm test`. **NEVER run the two concurrently — they share a Neo4j instance and a parallel run corrupts fixture state, producing failures that look like code breakage.**
- Neo4j-backed tests run against a throwaway instance on port 7688 (`docker compose up -d neo4j-test`), guarded by a fixture that refuses to run if it finds real campaign material.
- Every new route takes a `Request` and calls a gate — `tests/test_api/test_campaign_ownership.py`'s `TestEveryRouteKnowsItsCaller` and `TestEveryRouteThatCanAskActuallyDoes` fail the build otherwise.

## Decisions this plan does not re-litigate (from the spec)

- The live state IS the room. NO D&D Beyond dependency: no scraper, no `ddb_id`, no sync route.
- `:Entity:PC` (campaign plane) holds identity; `:Vitals` (apparatus, no `plane`) holds live state.
- `(:Player)-[:PLAYS {active}]->(:Entity:PC)`, one-to-many, exactly one active per (player, campaign), the clear-and-set in one write.
- Both the character's own player AND the campaign's DM may write vitals; every write stamps `by`/`at`. `POST /character/active` is own-seat-only.
- Per-character inventory and the DDB mirror are OUT OF SCOPE.

## File structure

| File | Responsibility |
|---|---|
| `backend/graph/operations.py` | loses the dead property-based player/character functions (Task 1) |
| `backend/graph/schema.py` | `PLAYS_AS` → `PLAYS` in `RelationshipType` and `LAYER_MAP`; `Vitals` joins `APPARATUS_LABELS` and `CAMPAIGN_OWNED_LABELS` (Tasks 1, 2) |
| `backend/agents/tools.py`, `backend/agents/generator.py` | prose corrections only (Task 1) |
| `backend/campaign/characters.py` | NEW — mint, roster, one, player_of, set_active, write_state; all Cypher for the shape (Task 2) |
| `backend/api/routes/table.py` | the five routes + `_at_this_table` + `_shaped` (Tasks 3, 4) |
| `tests/test_api/test_campaign_ownership.py` | new sweep registrations, each argued (Tasks 3, 4) |
| `web/src/lib/api.ts` | `Vitals`/`CharacterRow`/`CharacterOne` types and five `tableAPI` calls (Task 5) |
| `web/src/components/product/Shell.tsx` | `'character'` in the section union; sixth player tab; DM branch untouched (Task 5) |
| `web/src/app/c/[campaign]/character/page.tsx` | NEW — the Character room (Task 5) |
| `web/src/app/c/[campaign]/party/page.tsx` | `TableParty` roster: characters under seats with HP; `DmParty`: inline HP marking per character row (Task 6) |
| `web/src/components/product/Tonight.tsx` | "Your character" rail tile (Task 7) |

---

### Task 1: Remove the dead player/character apparatus

The old subsystem in `backend/graph/operations.py` is built on `(:Entity {entity_type:'PC'})` / `(:Entity {entity_type:'PLAYER'})` — the wrong shape, and the trap the spec (§7) nearly fell into. Nothing outside `operations.py` calls any of it; the one textual reference is a docstring in `backend/agents/tools.py`.

Spec §7 (as corrected in commit `d078823`) records **eleven** dead functions in two groups, all with zero callers outside `operations.py` (the first group cross-references itself internally, which is not the same claim as being used):

- **Delete** (the `PLAYS_AS` character shape this design replaces): `get_player`, `get_campaign_players`, `link_player_character`, `get_player_characters`, `set_active_character`, `create_player_character`, `record_session_attendance`, `get_session_attendees`.
- **LEAVE, deliberately** (the old `PLAYER` entity shape — dead too, but a separate cleanup and not this plan's business): `create_player`, `list_players`, `add_player_to_campaign`. Step 2 marks them seen-and-left in the code so the next reader knows they were a decision, not an oversight.

**Files:**
- Modify: `backend/graph/operations.py` (functions between the `# Player Operations` header and `create_campaign`)
- Modify: `backend/agents/tools.py:533-536` (docstring)
- Modify: `backend/graph/schema.py:109` and `:161`
- Modify: `backend/agents/generator.py:279` (docstring)
- Modify: `tests/test_agents/test_generator.py:418,422,437,439`

**Interfaces:**
- Consumes: nothing from other tasks.
- Produces: `RelationshipType.PLAYS = "PLAYS"` mapped to `None` in `LAYER_MAP` — the enum entry Task 2's docstrings point at. `PLAYS_AS` no longer exists anywhere in the tree.

- [ ] **Step 1: Verify the call-site claim before deleting**

Run:
```bash
cd /Users/csinger/projects/agentic-dm
grep -rn "link_player_character\|get_player_characters\|set_active_character\|record_session_attendance\|get_session_attendees\|create_player_character\|get_campaign_players\|\.get_player(" backend/ tests/ web/src | grep -v "backend/graph/operations.py"
```
Expected: exactly one line — the `backend/agents/tools.py:535` docstring. If anything else appears, STOP and report; the premise of this task is wrong.

- [ ] **Step 2: Delete the eight dead methods from `backend/graph/operations.py`**

Delete each of these methods in full — from its `def` line through the end of its body (the blank lines before the next `def`):

- `get_player` (calls `get_player_characters`)
- `get_campaign_players` (Cypher matches `[:PLAYS_AS]`)
- `link_player_character`
- `get_player_characters`
- `set_active_character`
- `create_player_character` (calls three of the above)
- `record_session_attendance`
- `get_session_attendees`

Keep `create_player`, `list_players`, `add_player_to_campaign`, the `# Player Operations` section header, and `create_campaign` onward untouched — and mark the survivors seen-and-left by adding this comment directly under the `# Player Operations` header block:

```python
    # THE THREE FUNCTIONS BELOW ARE DEAD AND LEFT ON PURPOSE (spec
    # 2026-09-10-player-characters-design.md §7): they sit on the old
    # `entity_type:'PLAYER'` entity shape, a separate cleanup from the
    # PLAYS_AS character apparatus deleted alongside them. Zero callers
    # outside this file. Do not build against them -- seats are
    # `(:Player)-[:PLAYS_IN]->(:Campaign)` in backend/campaign/roles.py.
```

- [ ] **Step 3: Fix the dangling docstring in `backend/agents/tools.py`**

In `start_combat_from_session`'s docstring, replace:
```
            session_attendees: List of players from get_session_attendees().
                Each should have id, name, and optionally active_pc.
```
with:
```
            session_attendees: List of players. Each should have id, name,
                and optionally active_pc.
```

- [ ] **Step 4: Swap the enum in `backend/graph/schema.py`**

Line 109, replace:
```python
    PLAYS_AS = "PLAYS_AS"  # Player -> PC
```
with:
```python
    PLAYS = "PLAYS"  # Player -> PC they play; `active` marks the current one
```
Line 161 (inside `LAYER_MAP`'s structural block), replace:
```python
    RelationshipType.PLAYS_AS: None,
```
with:
```python
    RelationshipType.PLAYS: None,
```
`LAYER_MAP` stays total (a test asserts it), and `PLAYS` mapping to `None` is what keeps it out of the generator's vocabulary without a hand-written denylist — the same mechanism that excluded `PLAYS_AS`.

- [ ] **Step 5: Update the generator's prose denylist mention**

`backend/agents/generator.py:279`, replace:
```python
    denylist: `ATTENDED`, `PLAYS_AS`, `HAS_CLASS` and their kind are session
```
with:
```python
    denylist: `ATTENDED`, `PLAYS`, `HAS_CLASS` and their kind are session
```

- [ ] **Step 6: Move the four test sites in `tests/test_agents/test_generator.py`**

Line 418 (docstring): `"""\`ATTENDED\` and \`PLAYS_AS\` are runtime state, not authored world.` → replace `PLAYS_AS` with `PLAYS`.
Line 422: `assert not offered & {"ATTENDED", "PLAYS_AS", "HAS_CLASS", "HAS_RACE"}` → `assert not offered & {"ATTENDED", "PLAYS", "HAS_CLASS", "HAS_RACE"}`.
Line 437: `{"elements": [], "edges": [{"source": "a", "target": "b", "rel_type": "PLAYS_AS"}]}` → `"rel_type": "PLAYS"`.
Line 439: `assert edges == () and any("PLAYS_AS" in r for r in dropped)` → `any("PLAYS" in r for r in dropped)`.

- [ ] **Step 7: Verify nothing named PLAYS_AS or the deleted functions survives**

Run:
```bash
grep -rn "PLAYS_AS\|get_session_attendees\|record_session_attendance\|link_player_character\|get_player_characters\|set_active_character" backend/ tests/ web/src
```
Expected: no output.

- [ ] **Step 8: Run the affected suites, then the full backend suite**

Run: `.venv/bin/python -m pytest tests/test_agents/test_generator.py tests/test_graph/ -q` — expected: all pass.
Run: `.venv/bin/python -m pytest tests/ -q` — expected: 0 failures (skips unchanged).
Run: `.venv/bin/python -m ruff check backend/ tests/` — expected: clean.

- [ ] **Step 9: Commit**

```bash
git add backend/graph/operations.py backend/agents/tools.py backend/graph/schema.py backend/agents/generator.py tests/test_agents/test_generator.py
git commit -m "chore: delete the dead property-based player/character apparatus; PLAYS_AS becomes PLAYS"
```

---

### Task 2: `backend/campaign/characters.py` — the graph shape and its invariants

**Files:**
- Create: `backend/campaign/characters.py`
- Modify: `backend/graph/schema.py` (`APPARATUS_LABELS`, `CAMPAIGN_OWNED_LABELS`)
- Test: `tests/test_campaign/test_characters.py`

**Interfaces:**
- Consumes: `campaign.model.mint_id(slug, name_slug)`, `campaign.homebrew.slugify(name)`, Task 1's `PLAYS` naming.
- Produces (Tasks 3-4 call these; all take a `tx` first):
  - `create(tx, *, slug: str, player: str, name: str, hp_max: int, by: str, at: str) -> dict` — `{"id","name","active"}`; raises `ValueError` on missing table/seat, empty name, `hp_max < 1`, duplicate id.
  - `roster(tx, *, slug: str) -> list[dict]` — rows `{"player","active","id","name","vitals":{...}}`.
  - `one(tx, *, slug: str, pc: str) -> dict | None` — roster row plus `"by"`,`"at"`.
  - `player_of(tx, *, slug: str, pc: str) -> str` — the seat's reader, or `""`.
  - `set_active(tx, *, slug: str, reader: str, pc: str) -> dict` — `{"id","name"}`; raises `ValueError` if the reader does not play that pc.
  - `write_state(tx, *, slug: str, pc: str, fields: dict, by: str, at: str) -> dict` — `{"vitals":{...}}`; raises `ValueError` on unknown/invalid fields or unknown pc.
  - Module constant `WRITABLE: frozenset[str]`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_campaign/test_characters.py`:

```python
"""The character claim, and the vitals apparatus hanging off it."""

import pytest

from backend.campaign import characters, inventory, roles
from backend.core.database import neo4j_session

SLUG = "test-pc-shape"

#: Named, not prefixed -- the ruling `tests/test_api/test_rooms.py` records.
MINTED_ENTITY_IDS = [
    f"hb:{SLUG}:vex-of-the-coast",
    f"hb:{SLUG}:mira",
    f"hb:{SLUG}:bran",
    "pc-shape-dagger",
    f"hb:{SLUG}:the-party",
]


@pytest.fixture
def table():
    with neo4j_session() as s:
        s.run("MERGE (c:Campaign {slug:$slug}) SET c.name = 'PC Shape Test'",
              {"slug": SLUG})
        s.execute_write(lambda tx: roles.seat(tx, slug=SLUG, reader="kira",
                                              role=roles.PLAYER))
        s.execute_write(lambda tx: roles.seat(tx, slug=SLUG, reader="brannock",
                                              role=roles.PLAYER))
    yield SLUG
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "OPTIONAL MATCH (p:Player {campaign:$slug}) "
            "OPTIONAL MATCH (v:Vitals {campaign:$slug}) "
            "OPTIONAL MATCH (orphan:Entity) WHERE orphan.id IN $ids "
            "DETACH DELETE c, p, v, orphan",
            {"slug": SLUG, "ids": MINTED_ENTITY_IDS},
        )


def _mint(s, name="Vex of the Coast", player="kira", hp_max=27):
    return s.execute_write(lambda tx: characters.create(
        tx, slug=SLUG, player=player, name=name, hp_max=hp_max,
        by=player, at="2026-09-10T00:00:00+00:00"))


@pytest.mark.neo4j
def test_a_minted_pc_has_the_shape_the_inventory_code_expects(table):
    with neo4j_session() as s:
        made = _mint(s)
        assert made["id"] == f"hb:{SLUG}:vex-of-the-coast"
        row = s.run(
            "MATCH (pc:Entity:PC {id:$id}) RETURN pc.campaign AS campaign, "
            "pc.plane AS plane, pc.name AS name", {"id": made["id"]}).single()
        assert row["campaign"] == SLUG
        assert row["plane"] == "campaign"
        assert row["name"] == "Vex of the Coast"


@pytest.mark.neo4j
def test_vitals_is_apparatus_with_no_plane_and_a_campaign(table):
    with neo4j_session() as s:
        made = _mint(s)
        row = s.run(
            "MATCH (:Entity:PC {id:$id})-[:VITALS]->(v:Vitals) "
            "RETURN v.plane AS plane, v.campaign AS campaign, "
            "v.hp_current AS hp, v.hp_max AS hp_max, v.by AS by",
            {"id": made["id"]}).single()
        assert row["plane"] is None
        assert row["campaign"] == SLUG
        assert row["hp"] == 27 and row["hp_max"] == 27
        assert row["by"] == "kira"


@pytest.mark.neo4j
def test_is_pc_and_pc_holds_accept_a_real_minted_pc(table):
    """Both predicates have only ever seen fixtures; this is their first
    real node -- the sentence spec §9 asks for verbatim."""
    with neo4j_session() as s:
        made = _mint(s)
        assert s.execute_write(lambda tx: inventory.of_this_table(
            tx, slug=SLUG, holder=made["id"]))
        s.run("MERGE (:Entity:ITEM {id:'pc-shape-dagger', plane:'canon', "
              "name:'dagger'})")
        s.execute_write(lambda tx: inventory.give(
            tx, slug=SLUG, item="pc-shape-dagger", holder=made["id"]))
        assert s.execute_write(lambda tx: inventory.pc_holds(
            tx, slug=SLUG, item="pc-shape-dagger"))


def _actives(s, reader="kira"):
    return s.run(
        "MATCH (:Player {reader:$reader, campaign:$slug})-[r:PLAYS]->(pc:Entity:PC) "
        "WHERE r.active RETURN collect(pc.id) AS ids",
        {"reader": reader, "slug": SLUG}).single()["ids"]


@pytest.mark.neo4j
def test_the_first_character_is_active_and_the_second_is_not(table):
    with neo4j_session() as s:
        first = _mint(s)
        assert first["active"] is True
        second = _mint(s, name="Mira", hp_max=9)
        assert second["active"] is False
        assert _actives(s) == [first["id"]]


@pytest.mark.neo4j
def test_switching_keeps_exactly_one_active(table):
    with neo4j_session() as s:
        _mint(s)
        second = _mint(s, name="Mira", hp_max=9)
        s.execute_write(lambda tx: characters.set_active(
            tx, slug=SLUG, reader="kira", pc=second["id"]))
        assert _actives(s) == [second["id"]]


@pytest.mark.neo4j
def test_activating_somebody_elses_pc_refuses_and_clears_nothing(table):
    with neo4j_session() as s:
        mine = _mint(s)
        other = _mint(s, name="Bran", player="brannock", hp_max=12)
        with pytest.raises(ValueError):
            s.execute_write(lambda tx: characters.set_active(
                tx, slug=SLUG, reader="kira", pc=other["id"]))
        # THE CHECK AND THE CLEAR ARE ONE QUERY: a refused switch must not
        # have already stripped the caller's own active edge.
        assert _actives(s) == [mine["id"]]


@pytest.mark.neo4j
def test_write_state_stamps_by_and_at_and_rejects_junk(table):
    with neo4j_session() as s:
        made = _mint(s)
        got = s.execute_write(lambda tx: characters.write_state(
            tx, slug=SLUG, pc=made["id"], fields={"hp_current": 15},
            by="the-dm", at="2026-09-10T01:00:00+00:00"))
        assert got["vitals"]["hp_current"] == 15
        row = s.execute_write(lambda tx: characters.one(
            tx, slug=SLUG, pc=made["id"]))
        assert row["by"] == "the-dm"
        with pytest.raises(ValueError):
            s.execute_write(lambda tx: characters.write_state(
                tx, slug=SLUG, pc=made["id"], fields={"charisma": 18},
                by="kira", at=""))
        with pytest.raises(ValueError):
            s.execute_write(lambda tx: characters.write_state(
                tx, slug=SLUG, pc=made["id"], fields={"saves_ok": 4},
                by="kira", at=""))


@pytest.mark.neo4j
def test_roster_groups_every_character_under_its_seat(table):
    with neo4j_session() as s:
        _mint(s)
        _mint(s, name="Mira", hp_max=9)
        _mint(s, name="Bran", player="brannock", hp_max=12)
        rows = s.execute_write(lambda tx: characters.roster(tx, slug=SLUG))
    assert [(r["player"], r["name"]) for r in rows] == [
        ("brannock", "Bran"), ("kira", "Mira"), ("kira", "Vex of the Coast")]
    assert sum(1 for r in rows if r["active"]) == 2  # one per seat


@pytest.mark.neo4j
def test_an_unseated_player_and_a_duplicate_name_both_refuse(table):
    with neo4j_session() as s:
        with pytest.raises(ValueError):
            _mint(s, player="nobody-here")
        _mint(s)
        with pytest.raises(ValueError):
            _mint(s)  # same name, same table -> same id


@pytest.mark.neo4j
def test_delete_campaign_sweeps_the_vitals(table):
    from backend.campaign import store

    with neo4j_session() as s:
        _mint(s)
        s.execute_write(lambda tx: store.delete_campaign(tx, SLUG))
        n = s.run("MATCH (v:Vitals {campaign:$slug}) RETURN count(v) AS n",
                  {"slug": SLUG}).single()["n"]
        assert n == 0
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_campaign/test_characters.py -q`
Expected: FAIL with `ModuleNotFoundError`/`ImportError` (no `backend.campaign.characters`).

- [ ] **Step 3: Write `backend/campaign/characters.py`**

```python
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

EXISTS = """
MATCH (pc:Entity {id:$id}) RETURN count(pc) AS n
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
    if hp_max < 1:
        raise ValueError("a character needs at least 1 hit point to exist")
    pc_id = mint_id(slug, slugify(name))
    if tx.run(EXISTS, {"id": pc_id}).single()["n"]:
        raise ValueError(
            f"{pc_id} already exists in this campaign. Rename it, or delete "
            "the existing one first -- nothing was written.")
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
    if "conditions" in fields and not (
            isinstance(fields["conditions"], list)
            and all(isinstance(c, str) for c in fields["conditions"])):
        raise ValueError("conditions is a list of words")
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
        raise ValueError(f"no character {pc!r} at table {slug!r}")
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
```

- [ ] **Step 4: Register `Vitals` in both label registries in `backend/graph/schema.py`**

Replace:
```python
APPARATUS_LABELS = frozenset(
    {"SessionMemory", "Player", "Session", "Asset", "Map", "Sitting"}
)
```
with:
```python
APPARATUS_LABELS = frozenset(
    {"SessionMemory", "Player", "Session", "Asset", "Map", "Sitting", "Vitals"}
)
```
And in `CAMPAIGN_OWNED_LABELS`, after `"Sitting",` add a line `"Vitals",`. (The PC entity itself needs no registry entry — the `entities` sweep in `store.delete_campaign` already deletes every `{plane:'campaign', campaign:$slug}` entity.)

- [ ] **Step 5: Run the new tests**

Run: `.venv/bin/python -m pytest tests/test_campaign/test_characters.py -q`
Expected: all pass.

- [ ] **Step 6: Run the neighbours the shape touches, then everything**

Run: `.venv/bin/python -m pytest tests/test_campaign/ tests/test_api/test_rooms.py -q` — expected: pass (the `Vitals` registry additions must not break the invariants sweep).
Run: `.venv/bin/python -m pytest tests/ -q` — expected: 0 failures.
Run: `.venv/bin/python -m ruff check backend/campaign/characters.py tests/test_campaign/test_characters.py` — expected: clean.

- [ ] **Step 7: Commit**

```bash
git add backend/campaign/characters.py backend/graph/schema.py tests/test_campaign/test_characters.py
git commit -m "feat: mint :Entity:PC with :Vitals apparatus; PLAYS with exactly-one-active in the write"
```

---

### Task 3: Routes — mint and read (`POST /character`, `GET /characters`, `GET /character`)

**Files:**
- Modify: `backend/api/routes/table.py` (new section after the inventory section, before `# --------- images`)
- Modify: `tests/test_api/test_campaign_ownership.py` (`PLAYER_WRITES`, `CALLER_CHECKS`, one earning test)
- Test: `tests/test_api/test_characters.py` (new)

**Interfaces:**
- Consumes: Task 2's `characters.*`; existing `_reader`, `_seat_name`, `now_iso`, `player.audience`, `roles.tables_for`.
- Produces:
  - `_at_this_table(http: Request, campaign: str) -> str` — membership gate, returns the reader; later tasks' routes may reuse it.
  - `_shaped(row: dict, *, reader: str, as_dm: bool) -> dict` — the wire shape: adds `mine`, and on rows carrying `by` adds `by_me`; display-shapes `player` and `by` via `_seat_name` for non-DM callers.
  - Wire shapes the frontend (Task 5) consumes:
    - `GET /api/table/characters?campaign=` → `{"characters": [{"id","name","player","active","mine","vitals":{hp_current,hp_max,temp,hit_dice_left,saves_ok,saves_fail,conditions,notes}}]}`
    - `GET /api/table/character?campaign=&pc=` → one such row plus `"by"`, `"at"`, `"by_me"`
    - `POST /api/table/character` body `{campaign, name, hp_max, player?}` → `{"id","name","active"}`

- [ ] **Step 1: Read the sweep before writing a signature**

Read `tests/test_api/test_campaign_ownership.py` in full. The rules these routes must satisfy:
- write sweep: every POST calls a name in `OWNERSHIP_CHECKS` **or** is listed in `PLAYER_WRITES`;
- `PLAYER_WRITES` earning test: the route's own body calls `_reader` and accesses NO attribute named `reader` (body fields must not be called `reader` — ours is `player`);
- read sweep: every route takes `Request` and its own body calls a name in `CALLER_CHECKS`.

- [ ] **Step 2: Write the failing route tests**

Create `tests/test_api/test_characters.py`:

```python
"""The five character routes: minting, reading, choosing, and who may write."""

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.campaign import roles
from backend.core.database import neo4j_session

SLUG = "test-pc-routes"

MINTED_ENTITY_IDS = [
    f"hb:{SLUG}:vex", f"hb:{SLUG}:mira", f"hb:{SLUG}:bran",
    f"hb:{SLUG}:the-party",
]

#: kira and brannock hold seats; the-dm owns the table; stranger holds a
#: valid token and no seat -- the fourth authority case.
TOKENS = {"k": "kira", "b": "brannock", "d": "the-dm", "s": "stranger"}


@pytest.fixture
def table(monkeypatch):
    from backend.api import auth

    with neo4j_session() as s:
        s.run("MERGE (c:Campaign {slug:$slug}) "
              "SET c.name = 'PC Routes Test', c.owner = 'the-dm'",
              {"slug": SLUG})
        s.execute_write(lambda tx: roles.seat(tx, slug=SLUG, reader="kira",
                                              role=roles.PLAYER))
        s.execute_write(lambda tx: roles.seat(tx, slug=SLUG, reader="brannock",
                                              role=roles.PLAYER))
    monkeypatch.setattr(auth, "readers", lambda: {"x": "owner"})
    monkeypatch.setattr(auth, "identify", lambda token: TOKENS.get(token, ""))
    yield SLUG
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "OPTIONAL MATCH (p:Player {campaign:$slug}) "
            "OPTIONAL MATCH (v:Vitals {campaign:$slug}) "
            "OPTIONAL MATCH (orphan:Entity) WHERE orphan.id IN $ids "
            "DETACH DELETE c, p, v, orphan",
            {"slug": SLUG, "ids": MINTED_ENTITY_IDS},
        )


def _as(token):
    return {"headers": {"Authorization": f"Bearer {token}"}}


def _mint(client, token="k", name="Vex", hp_max=27, player=""):
    return client.post("/api/table/character", **_as(token),
                       json={"campaign": SLUG, "name": name,
                             "hp_max": hp_max, "player": player})


@pytest.mark.neo4j
def test_a_player_mints_their_own_character_and_it_is_active(table):
    client = TestClient(app)
    got = _mint(client)
    assert got.status_code == 200
    assert got.json() == {"id": f"hb:{SLUG}:vex", "name": "Vex",
                          "active": True}


@pytest.mark.neo4j
def test_a_player_may_not_mint_for_another_seat_but_the_dm_may(table):
    client = TestClient(app)
    refused = _mint(client, token="k", name="Bran", player="brannock")
    assert refused.status_code == 403
    made = _mint(client, token="d", name="Bran", hp_max=12, player="brannock")
    assert made.status_code == 200


@pytest.mark.neo4j
def test_the_roster_shows_every_character_under_its_seat(table):
    client = TestClient(app)
    _mint(client)
    _mint(client, name="Mira", hp_max=9)
    _mint(client, token="b", name="Bran", hp_max=12)
    got = client.get(f"/api/table/characters?campaign={SLUG}", **_as("k"))
    assert got.status_code == 200
    rows = got.json()["characters"]
    assert [(r["player"], r["name"]) for r in rows] == [
        ("brannock", "Bran"), ("kira", "Mira"), ("kira", "Vex")]
    # TWO CHARACTERS UNDER ONE SEAT BOTH APPEAR -- spec §9's sentence.
    assert [r["name"] for r in rows if r["player"] == "kira"] == ["Mira", "Vex"]
    mine = [r for r in rows if r["mine"]]
    assert {r["name"] for r in mine} == {"Mira", "Vex"}
    assert rows[0]["vitals"]["hp_max"] == 12


@pytest.mark.neo4j
def test_a_reader_with_no_seat_gets_nothing(table):
    client = TestClient(app)
    _mint(client)
    assert client.get(f"/api/table/characters?campaign={SLUG}",
                      **_as("s")).status_code == 403
    assert client.get(
        f"/api/table/character?campaign={SLUG}&pc=hb:{SLUG}:vex",
        **_as("s")).status_code == 403


@pytest.mark.neo4j
def test_another_seated_player_may_read_a_characters_vitals(table):
    client = TestClient(app)
    _mint(client)
    got = client.get(
        f"/api/table/character?campaign={SLUG}&pc=hb:{SLUG}:vex", **_as("b"))
    assert got.status_code == 200
    assert got.json()["vitals"]["hp_current"] == 27
    assert got.json()["mine"] is False


@pytest.mark.neo4j
def test_the_payload_names_seats_without_publishing_addresses(table, monkeypatch):
    """`_seat_name` shaping, the /seats ruling carried over.

    `monkeypatch` is function-scoped, so this is the same instance the
    fixture used -- re-patching here layers cleanly and unwinds with it."""
    from backend.api import auth

    with neo4j_session() as s:
        s.execute_write(lambda tx: roles.seat(
            tx, slug=SLUG, reader="kira@example.com", role=roles.PLAYER))
    auth_map = dict(TOKENS, e="kira@example.com")
    monkeypatch.setattr(auth, "identify", lambda token: auth_map.get(token, ""))
    client = TestClient(app)
    made = client.post("/api/table/character", **_as("e"),
                       json={"campaign": SLUG, "name": "Mira", "hp_max": 9})
    assert made.status_code == 200
    got = client.get(f"/api/table/characters?campaign={SLUG}", **_as("b"))
    assert "@" not in str(got.json())
    dm = client.get(f"/api/table/characters?campaign={SLUG}", **_as("d"))
    assert any(r["player"] == "kira@example.com"
               for r in dm.json()["characters"])


@pytest.mark.neo4j
def test_an_unknown_character_is_a_404_and_a_nameless_one_a_400(table):
    client = TestClient(app)
    assert client.get(
        f"/api/table/character?campaign={SLUG}&pc=hb:{SLUG}:nobody",
        **_as("k")).status_code == 404
    assert _mint(client, name="   ").status_code == 400
    assert _mint(client, name="Vex", hp_max=0).status_code == 400
```

- [ ] **Step 3: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_api/test_characters.py -q`
Expected: FAIL with 404s (routes do not exist).

- [ ] **Step 4: Add the helpers and the three routes to `backend/api/routes/table.py`**

Add `characters` to the existing `from backend.campaign import (...)` block (alphabetical: after `assets,`, before `identity,`... the block is alphabetized — insert `characters,` between `assets,` and `identity,`).

Insert a new section between the inventory section and `# --------------------------------------------------------------- images`:

```python
# ------------------------------------------------------------ characters


class CharacterRequest(BaseModel):
    campaign: str
    name: str = ""
    hp_max: int = 0
    #: The seat the character hangs under; empty means the caller's own.
    #: Naming somebody else's seat is the DM's move alone -- and the field is
    #: NOT called `reader`, because the ownership sweep forbids these routes
    #: reading a reader off the body, which is exactly right: WHO is acting
    #: comes from the gate; whose SEAT gets the character is the DM's input.
    player: str = ""
    pc: str = ""


def _at_this_table(http: Request, campaign: str) -> str:
    """Membership, the predicate `roles.tables_for` already answers: does this
    reader belong at THIS table -- by ownership or by either chair.

    A reader with no seat gets nothing (spec §4). The unidentified reader of
    an open deployment is let through, the same ruling `_for_player` makes:
    with `ACCESS_TOKENS` unset there is one person at the machine and it is
    their table.
    """
    reader = _reader(http)
    if not reader:
        return ""
    with read_only_session() as session:
        mine = roles.tables_for(session, reader=reader)
    if campaign not in mine:
        raise HTTPException(status_code=403,
                            detail="you have no seat at this table")
    return reader


def _shaped(row: dict, *, reader: str, as_dm: bool) -> dict:
    """One character's wire shape.

    `mine` AND `by_me` ARE COMPUTED HERE, AGAINST THE EXACT READER, because
    the names handed out are display-shaped for a non-DM (`_seat_name`, the
    /seats ruling) and a local part cannot be compared to an email on the
    client. The DM keeps exact reader strings for the reason /seats gives:
    administering seats needs them.
    """
    shaped = dict(row)
    shaped["mine"] = bool(reader) and row["player"] == reader
    if "by" in shaped:
        shaped["by_me"] = bool(reader) and shaped["by"] == reader
        if not as_dm:
            shaped["by"] = _seat_name(shaped["by"] or "")
    if not as_dm:
        shaped["player"] = _seat_name(row["player"])
    return shaped


@router.post("/character")
def create_character(http: Request, request: CharacterRequest) -> dict:
    """Mint a character and its vitals under a seat; the seat's first is
    born active.

    OWN SEAT, OR THE DM (spec §6). A player creates for themselves; only the
    DM may name another seat in `player`. Listed in the sweep's
    PLAYER_WRITES because requiring ownership would mean only the DM could
    ever have a character.
    """
    reader = _reader(http)
    seat_for = request.player or reader
    with read_only_session() as session:
        as_dm = player.audience(
            session, slug=request.campaign, reader=reader) == player.DM
    if request.player and request.player != reader and not as_dm:
        raise HTTPException(
            status_code=403,
            detail="only the DM may make a character for another seat")
    if not seat_for:
        raise HTTPException(
            status_code=401,
            detail="a character needs a seat, and this deployment has not "
                   "identified you; name one in `player`")
    try:
        with neo4j_session() as session:
            return session.execute_write(lambda tx: characters.create(
                tx, slug=request.campaign, player=seat_for,
                name=request.name.strip(), hp_max=request.hp_max,
                by=reader, at=now_iso()))
    except ValueError as bad:
        raise HTTPException(status_code=400, detail=str(bad)) from bad


@router.get("/characters")
def list_characters(http: Request, campaign: str) -> dict:
    """Every character at the table, grouped under its seat -- any seat may
    read it: the party knows each other's hit points."""
    reader = _at_this_table(http, campaign)
    with read_only_session() as session:
        as_dm = player.audience(
            session, slug=campaign, reader=reader) == player.DM
        rows = characters.roster(session, slug=campaign)
    return {"characters": [
        _shaped(r, reader=reader, as_dm=as_dm) for r in rows]}


@router.get("/character")
def read_character(http: Request, campaign: str, pc: str) -> dict:
    """One character with vitals and attribution. The room renders `by`/`at`
    whenever the last writer was not the reader looking -- `by_me` is that
    comparison, made server-side where the exact reader still exists."""
    reader = _at_this_table(http, campaign)
    with read_only_session() as session:
        as_dm = player.audience(
            session, slug=campaign, reader=reader) == player.DM
        row = characters.one(session, slug=campaign, pc=pc)
    if row is None:
        raise HTTPException(status_code=404,
                            detail=f"no character {pc!r} at this table")
    return _shaped(row, reader=reader, as_dm=as_dm)
```

- [ ] **Step 5: Register with the sweeps in `tests/test_api/test_campaign_ownership.py`**

Replace:
```python
PLAYER_WRITES = frozenset({"answer_sitting"})
```
with:
```python
#: `create_character` narrows its write the same way `answer_sitting` does:
#: the actor comes from `_reader`, there is no `reader` field in its body to
#: forge, and a non-DM caller can only ever hang a character under their own
#: seat -- naming another seat's `player` is refused unless `audience` says
#: DM. Requiring ownership would mean only the DM could have a character.
PLAYER_WRITES = frozenset({"answer_sitting", "create_character"})
```

In `CALLER_CHECKS`, add `"_at_this_table"` to the frozenset, and extend the preceding comment with:
```python
#: `_at_this_table` is a third indirection: membership via `roles.tables_for`,
#: earned below by `test_at_this_table_still_asks_who_is_calling`.
```

Add to `TestEveryRouteThatCanAskActuallyDoes` (beside `test_for_player_still_asks_who_is_calling`):
```python
    def test_at_this_table_still_asks_who_is_calling(self):
        """`_at_this_table` is in `CALLER_CHECKS` only because its body calls
        `_reader` and refuses a reader with no claim on the table. Hollow it
        out and the character reads go unguarded while the sweep stays
        green."""
        tree = ast.parse(
            Path("backend/api/routes/table.py").read_text(encoding="utf-8"))
        bodies = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_at_this_table"
        ]
        assert len(bodies) == 1, "_at_this_table is named in CALLER_CHECKS but not defined"
        calls = {
            n.func.id for n in ast.walk(bodies[0])
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        assert "_reader" in calls, (
            "_at_this_table no longer calls _reader -- the sweep cannot see "
            "through the routes that call it")
```

- [ ] **Step 6: Run the new tests and the sweeps**

Run: `.venv/bin/python -m pytest tests/test_api/test_characters.py tests/test_api/test_campaign_ownership.py -q`
Expected: all pass. (If the write sweep flags `create_character`, the `PLAYER_WRITES` edit is missing; if the read sweep flags the GETs, `_at_this_table` did not make it into `CALLER_CHECKS`.)

- [ ] **Step 7: Run the full backend suite and ruff**

Run: `.venv/bin/python -m pytest tests/ -q` — expected: 0 failures.
Run: `.venv/bin/python -m ruff check backend/api/routes/table.py tests/test_api/` — expected: clean.

- [ ] **Step 8: Commit**

```bash
git add backend/api/routes/table.py tests/test_api/test_characters.py tests/test_api/test_campaign_ownership.py
git commit -m "feat: POST /character and the two character reads, membership-gated"
```

---

### Task 4: Routes — choose and write (`POST /character/active`, `POST /character/state`)

**Files:**
- Modify: `backend/api/routes/table.py` (same section as Task 3)
- Modify: `tests/test_api/test_campaign_ownership.py` (`PLAYER_WRITES` two more entries)
- Test: `tests/test_api/test_characters.py` (extend)

**Interfaces:**
- Consumes: Task 2's `characters.set_active` / `characters.write_state` / `characters.player_of`; Task 3's `CharacterRequest`, `_shaped`.
- Produces:
  - `POST /api/table/character/active` body `{campaign, pc}` → `{"id","name"}` — own seat only.
  - `POST /api/table/character/state` body `{campaign, pc, <any WRITABLE subset>}` → `{"vitals":{...}}` — own player or DM.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_api/test_characters.py`:

```python
# ---------------------------------------------------- choosing and writing


@pytest.mark.neo4j
def test_choosing_active_is_own_seat_only_even_for_the_dm(table):
    client = TestClient(app)
    _mint(client)                                  # kira: Vex (active)
    _mint(client, name="Mira", hp_max=9)           # kira: Mira
    switched = client.post("/api/table/character/active", **_as("k"),
                           json={"campaign": SLUG, "pc": f"hb:{SLUG}:mira"})
    assert switched.status_code == 200
    rows = client.get(f"/api/table/characters?campaign={SLUG}",
                      **_as("k")).json()["characters"]
    assert [r["name"] for r in rows if r["active"]] == ["Mira"]
    # ANOTHER SEAT'S CHARACTER: refused, for brannock AND for the DM --
    # which character a person is playing is not the DM's call (spec §6).
    for token in ("b", "d"):
        assert client.post(
            "/api/table/character/active", **_as(token),
            json={"campaign": SLUG, "pc": f"hb:{SLUG}:mira"},
        ).status_code == 403
    rows = client.get(f"/api/table/characters?campaign={SLUG}",
                      **_as("k")).json()["characters"]
    assert [r["name"] for r in rows if r["active"]] == ["Mira"]


def _write(client, token, patch):
    return client.post("/api/table/character/state", **_as(token),
                       json={"campaign": SLUG, "pc": f"hb:{SLUG}:vex", **patch})


@pytest.mark.neo4j
def test_write_authority_all_four_cases(table):
    """Spec §9 verbatim: own player writes, DM writes, ANOTHER SEATED PLAYER
    IS REFUSED, a reader with no seat is refused."""
    client = TestClient(app)
    _mint(client)
    assert _write(client, "k", {"hp_current": 20}).status_code == 200
    assert _write(client, "d", {"hp_current": 8}).status_code == 200
    assert _write(client, "b", {"hp_current": 1}).status_code == 403
    assert _write(client, "s", {"hp_current": 1}).status_code == 403
    got = client.get(
        f"/api/table/character?campaign={SLUG}&pc=hb:{SLUG}:vex", **_as("k"))
    assert got.json()["vitals"]["hp_current"] == 8


@pytest.mark.neo4j
def test_a_dm_write_is_attributed_and_the_player_sees_it(table):
    client = TestClient(app)
    _mint(client)
    _write(client, "d", {"hp_current": 15, "conditions": ["poisoned"]})
    got = client.get(
        f"/api/table/character?campaign={SLUG}&pc=hb:{SLUG}:vex",
        **_as("k")).json()
    assert got["by"] == "the-dm"
    assert got["by_me"] is False
    assert got["at"]  # stamped server-side by now_iso
    own = _write(client, "k", {"hp_current": 16})
    assert own.status_code == 200
    again = client.get(
        f"/api/table/character?campaign={SLUG}&pc=hb:{SLUG}:vex",
        **_as("k")).json()
    assert again["by_me"] is True


@pytest.mark.neo4j
def test_a_junk_field_and_an_unknown_pc_are_refused(table):
    client = TestClient(app)
    _mint(client)
    assert _write(client, "k", {"saves_ok": 4}).status_code == 400
    empty = client.post("/api/table/character/state", **_as("k"),
                        json={"campaign": SLUG, "pc": f"hb:{SLUG}:vex"})
    assert empty.status_code == 400
    missing = client.post("/api/table/character/state", **_as("k"),
                          json={"campaign": SLUG, "pc": f"hb:{SLUG}:ghost",
                                "hp_current": 1})
    assert missing.status_code == 404
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_api/test_characters.py -q`
Expected: the new tests FAIL with 404 (routes missing); Task 3's still pass.

- [ ] **Step 3: Add the two routes to `backend/api/routes/table.py`**

Directly after `read_character`:

```python
@router.post("/character/active")
def choose_active_character(http: Request, request: CharacterRequest) -> dict:
    """Choose which of THIS reader's characters is active.

    OWN SEAT ONLY, DELIBERATELY -- which character a person is currently
    playing is not the DM's call, even though their hit points are (spec
    §6). The refusal lives in `characters.set_active`'s MATCH: a pc the
    reader does not play matches nothing, so nothing is cleared and the
    ValueError comes back as the 403.
    """
    reader = _reader(http)
    if not reader:
        raise HTTPException(
            status_code=401,
            detail="choosing needs somebody to be choosing, and this "
                   "deployment has not identified you")
    try:
        with neo4j_session() as session:
            return session.execute_write(lambda tx: characters.set_active(
                tx, slug=request.campaign, reader=reader, pc=request.pc))
    except ValueError as bad:
        raise HTTPException(status_code=403, detail=str(bad)) from bad


class VitalsRequest(BaseModel):
    campaign: str
    pc: str
    hp_current: int | None = None
    hp_max: int | None = None
    temp: int | None = None
    hit_dice_left: int | None = None
    saves_ok: int | None = None
    saves_fail: int | None = None
    conditions: list[str] | None = None
    notes: str | None = None


@router.post("/character/state")
def write_character_state(http: Request, request: VitalsRequest) -> dict:
    """Write vitals, stamping who and when.

    OWN PLAYER, OR THE DM -- the one departure from reader-scoped writes,
    because "take twelve damage" is a thing the DM says and marks (spec §4).
    The obligation that buys it: every write stamps `by`/`at`, and the room
    shows them whenever the last writer was not the reader looking. Nobody
    else, ever: another seated player and a seatless reader are both refused.
    """
    reader = _reader(http)
    with read_only_session() as session:
        as_dm = player.audience(
            session, slug=request.campaign, reader=reader) == player.DM
        owner = characters.player_of(
            session, slug=request.campaign, pc=request.pc)
    if not owner:
        raise HTTPException(
            status_code=404,
            detail=f"no character {request.pc!r} at this table")
    if not as_dm and reader != owner:
        raise HTTPException(
            status_code=403,
            detail="only this character's own player or the DM may write "
                   "its vitals")
    fields = request.model_dump(exclude_none=True, exclude={"campaign", "pc"})
    try:
        with neo4j_session() as session:
            return session.execute_write(lambda tx: characters.write_state(
                tx, slug=request.campaign, pc=request.pc, fields=fields,
                by=reader, at=now_iso()))
    except ValueError as bad:
        raise HTTPException(status_code=400, detail=str(bad)) from bad
```

- [ ] **Step 4: Register both in `PLAYER_WRITES`**

In `tests/test_api/test_campaign_ownership.py`, extend Task 3's entry to:

```python
#: `create_character` narrows its write the same way `answer_sitting` does:
#: the actor comes from `_reader`, there is no `reader` field in its body to
#: forge, and a non-DM caller can only ever hang a character under their own
#: seat -- naming another seat's `player` is refused unless `audience` says
#: DM. Requiring ownership would mean only the DM could have a character.
#:
#: `choose_active_character` can only re-point the caller's OWN `PLAYS`
#: edges: `characters.SET_ACTIVE` matches `(:Player {reader:$reader})` first,
#: so a pc the caller does not play clears nothing and 403s.
#:
#: `write_character_state` narrows to one `:Vitals` node behind an
#: allowlisted field set, and refuses in the route unless the caller is the
#: pc's own player (`characters.player_of`) or `audience` says DM -- the
#: spec's one deliberate exception to reader-scoped writes, paid for by the
#: `by`/`at` stamp it always writes.
PLAYER_WRITES = frozenset({
    "answer_sitting", "create_character", "choose_active_character",
    "write_character_state",
})
```

- [ ] **Step 5: Run the tests and the sweeps**

Run: `.venv/bin/python -m pytest tests/test_api/test_characters.py tests/test_api/test_campaign_ownership.py -q`
Expected: all pass.

- [ ] **Step 6: Full backend suite and ruff**

Run: `.venv/bin/python -m pytest tests/ -q` — expected: 0 failures.
Run: `.venv/bin/python -m ruff check backend/api/routes/table.py tests/test_api/` — expected: clean.

- [ ] **Step 7: Commit**

```bash
git add backend/api/routes/table.py tests/test_api/test_characters.py tests/test_api/test_campaign_ownership.py
git commit -m "feat: choose-active (own seat only) and vitals writes (own player or DM, stamped)"
```

---

### Task 5: The Character room, the API client, and the sixth tab

**Files:**
- Modify: `web/src/lib/api.ts` (types + five `tableAPI` methods)
- Modify: `web/src/components/product/Shell.tsx` (section union, player tab, docstring)
- Modify: `web/src/components/product/__tests__/Shell.test.tsx` (two tests)
- Create: `web/src/app/c/[campaign]/character/page.tsx`
- Test: `web/src/app/c/[campaign]/character/__tests__/page.test.tsx`

**Interfaces:**
- Consumes: Task 3/4 wire shapes.
- Produces (Tasks 6-7 import these from `@/lib/api`):
  - `interface Vitals { hp_current: number; hp_max: number; temp: number; hit_dice_left: number; saves_ok: number; saves_fail: number; conditions: string[]; notes: string }`
  - `interface CharacterRow { id: string; name: string; player: string; active: boolean; mine: boolean; vitals: Vitals }`
  - `interface CharacterOne extends CharacterRow { by: string; at: string; by_me: boolean }`
  - `tableAPI.characters(campaign)`, `.character(campaign, pc)`, `.createCharacter(campaign, name, hpMax)`, `.chooseCharacter(campaign, pc)`, `.writeVitals(campaign, pc, patch)`

- [ ] **Step 1: Add types and calls to `web/src/lib/api.ts`**

Below the `Seat`/`Whoami` interfaces add:

```ts
export interface Vitals {
  hp_current: number
  hp_max: number
  temp: number
  hit_dice_left: number
  saves_ok: number
  saves_fail: number
  conditions: string[]
  notes: string
}

export interface CharacterRow {
  id: string
  name: string
  /** Display-shaped for a non-DM (the /seats ruling): never compare it to
   *  `Whoami.reader` -- that is what `mine` is for, computed server-side. */
  player: string
  active: boolean
  mine: boolean
  vitals: Vitals
}

export interface CharacterOne extends CharacterRow {
  by: string
  at: string
  /** Whether the last writer is the reader looking; the room shows the
   *  attribution line exactly when this is false and `by` is non-empty. */
  by_me: boolean
}
```

Inside `tableAPI` (after the `inventory`/`give`/`drop` group):

```ts
  /** Every character at the table, under its seat. `mine`/`active` are the
   *  server's answers; the client never compares reader strings. */
  characters(campaign: string): Promise<{ characters: CharacterRow[] }> {
    return getJSON(`/table/characters?${query({ campaign })}`)
  },

  character(campaign: string, pc: string): Promise<CharacterOne> {
    return getJSON(`/table/character?${query({ campaign, pc })}`)
  },

  createCharacter(campaign: string, name: string, hpMax: number) {
    return postTo<{ id: string; name: string; active: boolean }>(
      '/table/character', { campaign, name, hp_max: hpMax })
  },

  /** Own seat only -- the server refuses everyone else, DM included. */
  chooseCharacter(campaign: string, pc: string) {
    return postTo<{ id: string; name: string }>(
      '/table/character/active', { campaign, pc })
  },

  writeVitals(campaign: string, pc: string, patch: Partial<Vitals>) {
    return postTo<{ vitals: Vitals }>(
      '/table/character/state', { campaign, pc, ...patch })
  },
```

- [ ] **Step 2: Update `Shell.tsx`**

In the `section` union add `| 'character'` after `'tonight'`. In the player branch, insert directly after the Tonight tab (the player-app spec §5 order is Tonight · Character · Party · Cast · Journal · Maps):

```tsx
                <Tab href={`/c/${campaign}/character`} on={section === 'character'}>
                  Character
                </Tab>
```

Replace the now-false "FIVE ROOMS, NOT SIX" docstring paragraph with:

```
 * SIX ROOMS. A player gets Tonight, Character, Party, Cast, Journal and
 * Maps. Character used to be withheld while it meant "the D&D Beyond
 * mirror" -- a room that fails for the four private sheets at this table.
 * The 2026-09-10 ruling removed the dependency: the live state IS the room,
 * and the sheet stays on D&D Beyond where the players already keep it.
 * Party and Character stay separate on purpose (open question 3, ruled).
```

The DM branch — seven tabs plus Lab — is NOT touched.

- [ ] **Step 3: Update `Shell.test.tsx`**

In `it('is the five rooms', ...)`: rename to `'is the six rooms'` and change the list to `['Tonight', 'Character', 'Party', 'Cast', 'Journal', 'Maps']`.

Replace `it('offers no Character room while it cannot be read', ...)` in full with:

```tsx
  it('offers the Character room, and it goes to the character route', async () => {
    // The withholding rationale died with the D&D Beyond dependency: the
    // live state IS the room (2026-09-10 spec), so the door exists.
    render(<Shell campaign="p13-home" section="tonight"><div /></Shell>)
    await waitFor(() => expect(screen.getByText('Character')).toBeTruthy())
    expect(screen.getByText('Character').getAttribute('href')).toBe(
      '/c/p13-home/character',
    )
  })
```

Run: `cd web && npm test -- Shell` — expected: pass, DM-branch tests untouched and green.

- [ ] **Step 4: Write the failing room tests**

Create `web/src/app/c/[campaign]/character/__tests__/page.test.tsx`:

```tsx
// @vitest-environment jsdom
/**
 * The live state IS the room: what changes on a Thursday, plus who last
 * changed it when that was not you.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { CharacterOne, CharacterRow, Vitals } from '@/lib/api'

function vitals(over: Partial<Vitals> = {}): Vitals {
  return {
    hp_current: 20, hp_max: 27, temp: 0, hit_dice_left: 3,
    saves_ok: 0, saves_fail: 0, conditions: [], notes: '', ...over,
  }
}

function row(over: Partial<CharacterRow> = {}): CharacterRow {
  return {
    id: 'hb:p13-home:vex', name: 'Vex', player: 'kira',
    active: true, mine: true, vitals: vitals(), ...over,
  }
}

function full(over: Partial<CharacterOne> = {}): CharacterOne {
  return { ...row(), by: 'kira', at: '2026-09-10T01:00:00+00:00', by_me: true, ...over }
}

let rows: CharacterRow[] = []
let opened: CharacterOne = full()

vi.mock('next/navigation', () => ({ useParams: () => ({ campaign: 'p13-home' }) }))
vi.mock('@/components/product/Shell', () => ({
  Shell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}))
vi.mock('@/lib/api', () => ({
  tableAPI: {
    characters: async () => ({ characters: rows }),
    character: async () => opened,
    createCharacter: vi.fn(async () => ({ id: 'x', name: 'x', active: true })),
    chooseCharacter: vi.fn(async () => ({ id: 'x', name: 'x' })),
    writeVitals: vi.fn(async () => ({ vitals: vitals() })),
  },
}))

import { tableAPI } from '@/lib/api'
import CharacterPage from '@/app/c/[campaign]/character/page'

describe('the Character room', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    rows = [row()]
    opened = full()
  })

  it('shows the active character and its hit points', async () => {
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(screen.getByText('20 / 27')).toBeTruthy()
  })

  it('offers a switcher only when the seat has more than one', async () => {
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(screen.queryByRole('button', { name: 'Vex' })).toBeNull()
  })

  it('switches the active character through the API', async () => {
    rows = [row(), row({ id: 'hb:p13-home:mira', name: 'Mira', active: false })]
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Mira' })).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Mira' }))
    await waitFor(() => expect(tableAPI.chooseCharacter).toHaveBeenCalledWith(
      'p13-home', 'hb:p13-home:mira'))
  })

  it('does not show characters that are not mine in the switcher', async () => {
    rows = [row(), row({ id: 'hb:p13-home:bran', name: 'Bran', player: 'brannock', mine: false })]
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(screen.queryByRole('button', { name: 'Bran' })).toBeNull()
  })

  it('says who last changed the numbers when it was not you', async () => {
    opened = full({ by: 'the-dm', by_me: false })
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByText(/last changed by the-dm/i)).toBeTruthy())
  })

  it('says nothing about the writer when it was you', async () => {
    const { container } = render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(container.textContent).not.toMatch(/last changed/i)
  })

  it('offers to make a character when the seat has none', async () => {
    rows = []
    render(<CharacterPage />)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /make your character/i })).toBeTruthy())
    fireEvent.change(screen.getByLabelText('name'), { target: { value: 'Mira' } })
    fireEvent.change(screen.getByLabelText('max HP'), { target: { value: '9' } })
    fireEvent.click(screen.getByRole('button', { name: /make your character/i }))
    await waitFor(() => expect(tableAPI.createCharacter).toHaveBeenCalledWith(
      'p13-home', 'Mira', 9))
  })

  it('writes a vitals change through the API', async () => {
    render(<CharacterPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    fireEvent.change(screen.getByLabelText('current HP'), { target: { value: '12' } })
    fireEvent.click(screen.getAllByRole('button', { name: 'save' })[0])
    await waitFor(() => expect(tableAPI.writeVitals).toHaveBeenCalledWith(
      'p13-home', 'hb:p13-home:vex', { hp_current: 12 }))
  })
})
```

Run: `cd web && npm test -- character` — expected: FAIL (page missing).

- [ ] **Step 5: Write `web/src/app/c/[campaign]/character/page.tsx`**

```tsx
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
```

- [ ] **Step 6: Run the frontend tests**

Run: `cd web && npm test` — expected: all pass, including the updated Shell suite. Fix any strict-TS errors (`npm run build` type-checks if in doubt).

- [ ] **Step 7: Commit**

```bash
git add web/src/lib/api.ts web/src/components/product/Shell.tsx web/src/components/product/__tests__/Shell.test.tsx "web/src/app/c/[campaign]/character"
git commit -m "feat: the Character room, the sixth player tab, and the character API client"
```

---

### Task 6: The Party room — characters under seats for players, and the DM's damage marks

Two surfaces in one file. `TableParty` (the player's) gets the roster grouped under seats with hit points. `DmParty` (the DM's) gets the surface spec §4 grants under "THE DM NEEDS SOMEWHERE TO DO IT": the write authority is only half the decision, and a DM who can change hit points solely by hand-crafting an HTTP request has not been given it. The DM's Party room is where damage gets marked because it is the screen showing everyone at once — which is what "take twelve damage" needs. **Deliberately narrower than the player's own Character room:** just the hit points, inline and editable, because damage is the thing a DM marks mid-fight; conditions, death saves and notes are the player's own bookkeeping and live in their room. The write goes through the same `POST /character/state`, so the `by`/`at` stamp lands like any other write and the player's room says who moved their numbers.

**Files:**
- Modify: `web/src/app/c/[campaign]/party/page.tsx` (`TableParty` roster; `DmParty` gains "The table" section; the rest of `DmParty` untouched)
- Test: `web/src/app/c/[campaign]/party/__tests__/page.test.tsx`

**Interfaces:**
- Consumes: `tableAPI.characters`, `tableAPI.writeVitals`, `CharacterRow` (Task 5); existing `tableAPI.seats`, `atTable`.
- Produces: nothing downstream.

- [ ] **Step 1: Update the tests first**

In `web/src/app/c/[campaign]/party/__tests__/page.test.tsx`:

1. Add to the fixtures at the top:
```tsx
const characterRows = [
  {
    id: 'hb:p13-home:vex', name: 'Vex', player: 'kira', active: true,
    mine: true,
    vitals: { hp_current: 20, hp_max: 27, temp: 0, hit_dice_left: 3,
              saves_ok: 0, saves_fail: 0, conditions: [], notes: '' },
  },
  {
    id: 'hb:p13-home:mira', name: 'Mira', player: 'kira', active: false,
    mine: true,
    vitals: { hp_current: 9, hp_max: 9, temp: 0, hit_dice_left: 1,
              saves_ok: 0, saves_fail: 0, conditions: [], notes: '' },
  },
]
```
2. Add to the `tableAPI` mock object:
```tsx
    characters: async () => ({ characters: characterRows }),
    writeVitals: vi.fn(async () => ({ vitals: characterRows[0].vitals })),
```
3. DELETE the test `shows no hit points, because no character data exists` — its premise ("no character data exists") is what this branch ends.
4. Add:
```tsx
  it('groups characters under the seat that plays them, with hit points', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    // TWO CHARACTERS, ONE SEAT: both appear (spec §9).
    expect(screen.getByText('Mira')).toBeTruthy()
    expect(screen.getByText('20 / 27 HP')).toBeTruthy()
    expect(screen.getByText('9 / 9 HP')).toBeTruthy()
  })

  it('still names a seat with no character as a bare seat', async () => {
    render(<PartyPage />)
    await waitFor(() => expect(screen.getByText('chris')).toBeTruthy())
  })
```
5. Add `within` to the `@testing-library/react` import, and append to the existing `describe('the Party room, forking on the seat', ...)` block (which already carries the `vi.resetModules()` + `vi.doMock` pattern and the `afterAll` unmock):
```tsx
  it('lets the DM mark damage inline on a character row', async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
    const { default: Page } = await import('@/app/c/[campaign]/party/page')
    // The re-imported page gets a fresh instance of the hoisted api mock;
    // grab THAT instance, not the one imported at the top of this file.
    const { tableAPI: api } = await import('@/lib/api')
    render(<Page />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    const row = screen.getByText('Vex').closest('li')!
    fireEvent.change(within(row).getByLabelText('hit points'),
      { target: { value: '8' } })
    fireEvent.click(within(row).getByRole('button', { name: 'save' }))
    await waitFor(() => expect(api.writeVitals).toHaveBeenCalledWith(
      'p13-home', 'hb:p13-home:vex', { hp_current: 8 }))
  })

  it('offers the DM no save button until the number actually changes', async () => {
    vi.resetModules()
    vi.doMock('@/lib/role', () => ({ useRuns: () => true }))
    const { default: Page } = await import('@/app/c/[campaign]/party/page')
    render(<Page />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(screen.queryByRole('button', { name: 'save' })).toBeNull()
  })
```
(The existing `gives the DM their own ledger` test asserts `queryByText('At the table')` is null; the DM's new heading is `The table`, a different string, so that assertion keeps holding.)

Run: `cd web && npm test -- party` — expected: the four new tests FAIL.

- [ ] **Step 2: Rework `TableParty`'s roster section**

In `TableParty`, add state and load alongside `seats`:

```tsx
  const [chars, setChars] = useState<CharacterRow[]>([])
```
(and import `type CharacterRow` in the file's `@/lib/api` import). In `load`, add:
```tsx
    tableAPI
      .characters(campaign)
      .then((r) => setChars(r.characters))
      .catch((error) => setFailed(String(error)))
```

Replace the `At the table` section's `<ul>` body (the `seats.map` block) with:

```tsx
            {seats.map((seat, index) => {
              // BOTH SIDES OF THE MATCH ARE DISPLAY-SHAPED THE SAME WAY:
              // `/seats` and `/characters` each hand a non-DM the local part
              // (`_seat_name`), so `atTable` on both is a no-op for a player
              // and makes the DM's exact strings match too.
              const played = chars.filter(
                (c) => atTable(c.player) === atTable(seat.reader),
              )
              return (
                <li key={index} className="py-1">
                  <div className={`flex h-9 items-center gap-3 rounded-md px-2 ${CHROME.row}`}>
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
```

Update `TableParty`'s docstring: replace the "THE ROSTER IS SEATS, NOT CHARACTERS" paragraph with:

```
 * THE ROSTER IS CHARACTERS UNDER SEATS. `:Entity:PC` is minted now
 * (2026-09-10 spec), so the mockups' hit points stopped being a lie: every
 * character at the table renders under the chair that plays it, with the
 * numbers from its `:Vitals`. A table wants to see all five characters, not
 * five seats -- and a seat with none still renders bare, because a person
 * without a character is still at the table.
```

- [ ] **Step 3: Give the DM the damage surface in `DmParty`**

Add to `DmParty`'s state and loader (beside `held`):

```tsx
  const [chars, setChars] = useState<CharacterRow[]>([])
```
and inside its `load` callback:
```tsx
    tableAPI
      .characters(campaign)
      .then((r) => setChars(r.characters))
      .catch((error) => setFailed(String(error)))
```

Add a `mark` helper beside `hand`:
```tsx
  const mark = (pc: string, hp: number) => {
    tableAPI
      .writeVitals(campaign, pc, { hp_current: hp })
      .then(load)
      .catch((error) => setFailed(String(error).replace(/^Error:\s*/, '')))
  }
```

Insert a section at the top of `DmParty`'s return body, directly above the `Carried` heading block:

```tsx
        <section className="mb-8">
          <h2 className="label text-ink-faint">The table</h2>
          <ul className="mt-2 flex flex-col">
            {chars.map((c) => (
              <li
                key={c.id}
                className={`flex h-11 items-center gap-3 rounded-md px-2 ${CHROME.row}`}
              >
                <span className="text-ui text-ink">{c.name}</span>
                <span className="text-label text-ink-faint">{atTable(c.player)}</span>
                <span className="ml-auto flex shrink-0 items-center gap-2">
                  <HpMark
                    value={c.vitals.hp_current}
                    max={c.vitals.hp_max}
                    onSave={(n) => mark(c.id, n)}
                  />
                </span>
              </li>
            ))}
            {chars.length === 0 && (
              <li className="py-2 text-ui text-ink-faint">No characters yet.</li>
            )}
          </ul>
        </section>
```

Add the component beside `Picker` at the bottom of the file:

```tsx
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
```

Append to `DmParty`'s docstring:

```
 * THE TABLE LEADS, THE LEDGER FOLLOWS. Spec §4 grants the DM the pen on any
 * character's hit points and obliges a surface for it -- a write reachable
 * only by hand-crafting an HTTP request is not a granted power. One number
 * per row, editable in place; see `HpMark` for why it is deliberately
 * narrower than the player's own room.
```

- [ ] **Step 4: Run the tests**

Run: `cd web && npm test -- party` — expected: all pass (including the untouched drop/give suite and the fork block).
Run: `cd web && npm test` — expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add "web/src/app/c/[campaign]/party"
git commit -m "feat: Party shows characters under seats; the DM marks damage inline"
```

---

### Task 7: Tonight's rail — the "your character" tile

**Files:**
- Modify: `web/src/components/product/Tonight.tsx`
- Test: `web/src/components/product/__tests__/Tonight.test.tsx`

**Interfaces:**
- Consumes: `tableAPI.characters`, `CharacterRow` (Task 5).
- Produces: nothing downstream.

- [ ] **Step 1: Update the tests first**

In `web/src/components/product/__tests__/Tonight.test.tsx`:

1. Add a fixture bucket beside the others:
```tsx
let characterRows: CharacterRow[] = []
```
add `CharacterRow` to the type import, and add to the mocked `tableAPI` object:
```tsx
      characters: async () => ({ characters: characterRows }),
```
2. Reset it in the existing `beforeEach` (`characterRows = []`).
3. Add tests:
```tsx
  it('carries your character in the rail, as a door to the room', async () => {
    characterRows = [{
      id: 'hb:p:vex', name: 'Vex', player: 'kira', active: true, mine: true,
      vitals: { hp_current: 20, hp_max: 27, temp: 0, hit_dice_left: 3,
                saves_ok: 0, saves_fail: 0, conditions: [], notes: '' },
    }]
    render(<Tonight campaign="p13-home" who={null} />)
    await waitFor(() => expect(screen.getByText('Vex')).toBeTruthy())
    expect(screen.getByText('20 / 27 HP')).toBeTruthy()
    expect(screen.getByText('Vex').closest('a')?.getAttribute('href')).toBe(
      '/c/p13-home/character',
    )
  })

  it('offers the door even before a character exists', async () => {
    render(<Tonight campaign="p13-home" who={null} />)
    await waitFor(() =>
      expect(screen.getByText(/make your character/i)).toBeTruthy())
    expect(
      screen.getByText(/make your character/i).closest('a')?.getAttribute('href'),
    ).toBe('/c/p13-home/character')
  })
```

Run: `cd web && npm test -- Tonight` — expected: the two new tests FAIL.

- [ ] **Step 2: Wire the tile into `Tonight.tsx`**

Add to the imports: `type CharacterRow` from `@/lib/api`. Add state and loader beside the other four:

```tsx
  const [chars, setChars] = useState<CharacterRow[]>([])

  const loadCharacters = useCallback(() => {
    tableAPI
      .characters(campaign)
      .then((r) => setChars(r.characters))
      .catch(() => undefined)
  }, [campaign])
```
and `useEffect(loadCharacters, [loadCharacters])` beside the other four effects.

Compute above the `return`:
```tsx
  // `mine`/`active` ARE THE SERVER'S ANSWERS -- the roster's names are
  // display-shaped, so comparing readers here would be comparing a local
  // part to an email.
  const me = chars.filter((c) => c.mine).find((c) => c.active)
    ?? chars.filter((c) => c.mine)[0]
```

At the TOP of the `<aside>` (above "What the party carries") insert:

```tsx
        <h2 className="label text-ink-faint">Your character</h2>
        <div className="mt-3">
          {me ? (
            <Link
              href={`/c/${campaign}/character`}
              className={`flex h-9 items-center gap-3 rounded-md px-2 ${CHROME.row}`}
            >
              <span className="text-ui text-ink">{me.name}</span>
              <span className="ml-auto shrink-0 text-label text-ink-faint">
                {me.vitals.hp_current} / {me.vitals.hp_max} HP
              </span>
            </Link>
          ) : (
            <Link
              href={`/c/${campaign}/character`}
              className="text-ui text-ink-faint hover:text-ink-dim"
            >
              Make your character
            </Link>
          )}
        </div>

        <h2 className="mt-8 label text-ink-faint">What the party carries</h2>
```
(the existing "What the party carries" `<h2>` gains `mt-8` and the old copy of it is removed — one heading, moved down).

Update the docstring: replace the "NO HIT POINTS." paragraph with:

```
 * YOUR CHARACTER LEADS THE RAIL. The 2026-09-10 spec minted real `:PC`s, so
 * the number here is the graph's, not a placeholder -- and the tile is the
 * door that makes the Character room discoverable, which is what the rail
 * was specced to carry ("a rail carrying your character, the party, the
 * haul and where you are"). Before one exists, the same door reads "Make
 * your character": an empty state that answers back, never a blank.
```
Also amend the "FOUR INDEPENDENT LOADS" heading sentence to "FIVE INDEPENDENT LOADS" and mention the characters read in one clause (same argument: one slow call must not blank the others).

- [ ] **Step 3: Run the tests**

Run: `cd web && npm test` — expected: all pass.

- [ ] **Step 4: Final verification, both stacks (sequentially, never concurrently)**

Run: `.venv/bin/python -m pytest tests/ -q` — expected: 0 failures.
Then: `cd web && npm test` — expected: 0 failures.
Then: `.venv/bin/python -m ruff check backend/ tests/` — expected: clean.

- [ ] **Step 5: Commit**

```bash
git add web/src/components/product/Tonight.tsx web/src/components/product/__tests__/Tonight.test.tsx
git commit -m "feat: Tonight's rail carries your character -- the door to the room"
```

---

## Self-review notes (spec coverage)

- §2/§3 node shape, mint, `IS_PC` conformance → Task 2 (tests assert against `inventory.of_this_table`/`pc_holds` directly).
- §4 write authority, all four cases + attribution stamp and its rendering → Tasks 4 (API) and 5 (room); "THE DM NEEDS SOMEWHERE TO DO IT" (inline on the DM Party rows, one number, stamped) → Task 6.
- §5 one-to-many `PLAYS`, exactly-one-active in the write, first-is-active, switcher, roster grouping → Tasks 2, 5, 6.
- §6 five routes, `Request` + gate on every one → Tasks 3, 4 (sweep registrations included).
- §7 dead apparatus (eight deleted, three left with a seen-and-left marker) + docstring + `PLAYS_AS` enum/tests/denylist comment → Task 1.
- §8 out of scope: no inventory widening, no `ddb_id`, no history log — nothing in this plan touches `PARTY_LEDGER`, `read_inventory`, or mints any DDB field.
- §9 test list: every bullet has a named test above (id shape T2; IS_PC/pc_holds T2; one-active T2+T4; four authority cases T4; DM attribution shown T4+T5; two characters under one seat T3+T6; readable by tablemates, refused outside T3).

# The Rooms' Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the three backend capabilities v2's rooms need and the API does not
have, so the frontend plan that follows is a surface over reads that exist.

**Architecture:** Three independent additions to `backend/api/routes/table.py` and
its campaign modules. Nothing here changes the gate, the seat model, or any
existing route's contract. Each is reachable by a seated player and refuses
everyone else the way the router already refuses them.

**Tech Stack:** Python 3.12, FastAPI, Neo4j, pytest + `fastapi.testclient`.

**Spec:** `docs/superpowers/specs/2026-09-08-player-app-design.md` — §5 (the rooms),
§6 (backend delta), §7 (sized for N, not 4), §9 (testing).

## Global Constraints

- Python 3.12; ruff `line-length = 100`, `target-version = "py312"`, select `["E","F","I","UP"]`.
- No new runtime dependencies.
- Tests needing a database are marked `@pytest.mark.neo4j`. **CI runs the whole suite** (`uv run pytest -q`) against a live `neo4j:5-community`, with no marker deselection — a test that needs data must create it in a fixture and tear it down, never assume `p13-home` exists.
- **Nothing under `/api` may answer without a credential.** `tests/test_api/test_auth.py` enumerates the routing table to prove it; every route here is under `/api/table` and is swept automatically. Do not weaken that test.
- **`invented` is never sent to a player.** `backend/player/reader.py:130` nulls it deliberately: which parts a model supplied is *"a fact about the AUTHORSHIP, useful to the person writing and corrosive to the person playing."* Any new player-shaped read must not reintroduce it.
- **A player-shaped read returns only revealed rows, under the name the table learned** (`as_name`, never the true name).
- The actor for a write comes from the **seat**, never from the request body — the ruling `/sitting/answer` already makes: *"a field a client fills in is a field a client can fill in wrongly."*
- House comment style: comments explain *why*, load-bearing ruling in capitals.

---

## File Structure

| File | Responsibility |
|---|---|
| `backend/player/reader.py` *(modify)* | `CAST_PLAYER` query + `cast_for()`. Player-shaped reads live here. |
| `backend/player/__init__.py` *(modify)* | Re-export `cast_for` flat, as this package does for every other player read. |
| `backend/campaign/inventory.py` *(modify)* | `movable_by_seat()` — whether a seat-holder may move this item. |
| `backend/campaign/sessions.py` *(modify)* | `close_session()`; `sessions()` gains an `open` flag. |
| `backend/api/routes/table.py` *(modify)* | `GET /cast`, seat-gating on `give`/`drop`, `POST /session/close`. |
| `tests/test_api/test_rooms.py` *(new)* | All three, end to end, with their own fixtures. |

---

### Task 1: `GET /api/table/cast`

**Files:**
- Modify: `backend/player/reader.py`, `backend/api/routes/table.py`
- Test: `tests/test_api/test_rooms.py`

**Interfaces:**
- Produces: `reader.cast_for(tx, *, slug, reader) -> list[dict]`, each row `{id, name, kind, as_name, at_session, blurb}`; route `GET /api/table/cast?campaign=<slug>` → `{"cast": [...]}`.

Cast is the room that did not exist: a player had no way to browse who they had
met. The data is already revealed — `REVEALED` (`reader.py:95`) returns id, name,
labels, `as_name` and `at_session` — so this is a projection, not a new grant.

- [ ] **Step 1: Write the failing test**

```python
"""The reads the player's rooms are built on."""

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.campaign import roles
from backend.core.database import neo4j_session
from backend.player import reader

SLUG = "test-rooms-table"


@pytest.fixture
def table():
    """A disposable campaign. CI runs against a fresh database, so a test that
    assumes p13-home exists is a test that never runs."""
    with neo4j_session() as s:
        s.run("MERGE (c:Campaign {slug:$slug}) SET c.name = 'Rooms Test'", {"slug": SLUG})
    yield SLUG
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "OPTIONAL MATCH (c)-[:REVEALED]->(t) "
            "OPTIONAL MATCH (p:Player {campaign:$slug}) "
            "DETACH DELETE c, t, p",
            {"slug": SLUG},
        )


@pytest.mark.neo4j
def test_the_cast_is_only_what_was_revealed(table):
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "CREATE (met:Entity {id:'e-met', name:'Captain Saltmarrow', kind:'npc'}) "
            "CREATE (unmet:Entity {id:'e-unmet', name:'The Mysterious Patron', kind:'npc'}) "
            "CREATE (c)-[:REVEALED {at_session:'s3'}]->(met)",
            {"slug": SLUG},
        )
        found = reader.cast_for(s, slug=SLUG, reader="somebody")
    names = [row["name"] for row in found]
    assert "Captain Saltmarrow" in names
    assert "The Mysterious Patron" not in names, "an unrevealed entity is not cast"


@pytest.mark.neo4j
def test_the_cast_uses_the_name_the_table_learned(table):
    # The alias mechanic made visible: if you met somebody under a false name,
    # that is the name you get.
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "CREATE (e:Entity {id:'e-alias', name:'Strahd von Zarovich', kind:'npc'}) "
            "CREATE (c)-[:REVEALED {as_name:'the coachman', at_session:'s1'}]->(e)",
            {"slug": SLUG},
        )
        found = reader.cast_for(s, slug=SLUG, reader="somebody")
    row = next(r for r in found if r["id"] == "e-alias")
    assert row["name"] == "the coachman"
    assert "Strahd" not in str(row), "the true name must not be in the payload at all"


@pytest.mark.neo4j
def test_the_cast_never_carries_the_invented_mark(table):
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "CREATE (e:Entity {id:'e-inv', name:'a benefactor', kind:'npc', invented:'name'}) "
            "CREATE (c)-[:REVEALED]->(e)",
            {"slug": SLUG},
        )
        found = reader.cast_for(s, slug=SLUG, reader="somebody")
    assert all("invented" not in r for r in found), (
        "reader.py:130 refuses this for entities; the cast must not reintroduce it"
    )


@pytest.mark.neo4j
def test_the_route_returns_the_cast(table):
    with neo4j_session() as s:
        s.run(
            "MATCH (c:Campaign {slug:$slug}) "
            "CREATE (e:Entity {id:'e-route', name:'Enna', kind:'npc'}) "
            "CREATE (c)-[:REVEALED]->(e)",
            {"slug": SLUG},
        )
    got = TestClient(app).get(f"/api/table/cast?campaign={SLUG}")
    assert got.status_code == 200
    assert [r["name"] for r in got.json()["cast"]] == ["Enna"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_api/test_rooms.py -v`
Expected: FAIL — `AttributeError: module 'backend.player.reader' has no attribute 'cast_for'`

- [ ] **Step 3: Write minimal implementation**

Add to `backend/player/reader.py`, beside `REVEALED`:

```python
#: Everyone the table has met, as a player may have them.
#:
#: A PROJECTION OF GRANTS, NOT A NEW ONE. `REVEALED` already decides who is in
#: this list; this adds only the kind and a blurb, so there is no second rule
#: about visibility for the two to disagree about.
#:
#: THE NAME IS THE ONE THE TABLE LEARNED. `as_name` wins over `e.name`, the
#: same ruling `ENTITY_PLAYER` makes -- if the party met somebody under a false
#: name, the true name is not in this payload at all.
#:
#: `invented` IS ABSENT, and must stay absent. It is the DM's note about which
#: parts a model supplied, and reader.py refuses to send it to a player.
CAST_PLAYER = """
MATCH (:Campaign {slug:$slug})-[g:REVEALED]->(e:Entity)
RETURN e.id AS id,
       CASE WHEN coalesce(g.as_name, '') <> '' THEN g.as_name ELSE e.name END AS name,
       coalesce(e.kind, '') AS kind,
       coalesce(g.as_name, '') AS as_name,
       coalesce(g.at_session, '') AS at_session,
       coalesce(e.blurb, e.role, '') AS blurb
ORDER BY name
"""


def cast_for(tx, *, slug: str, reader: str) -> list[dict]:
    """Everyone this table has met. `reader` is accepted and unused today: the
    cast is the same for every seat, and taking it now means a later
    per-player rule is a change here rather than a change at every call site."""
    return [dict(r) for r in tx.run(CAST_PLAYER, {"slug": slug})]
```

Re-export it from `backend/player/__init__.py`. That package exposes names
**flat** — `player.revealed`, `player.log` — so add `cast_for` to both the
`from backend.player.reader import (...)` list and `__all__`, keeping both
alphabetical as they already are. `player.reader.cast_for` does not resolve
through that package and is not the idiom `table.py` uses.

Add to `backend/api/routes/table.py`, beside the other reads:

```python
@router.get("/cast")
def list_cast(http: Request, campaign: str) -> dict:
    """Everyone the table has met, for the Cast room.

    NO `guard` AND NO `dm_only`: this is the player's own room, and every row
    in it is a grant the DM already made. `ReaderGate` decides whether the
    caller is anybody at all; the query decides what anybody may see.
    """
    with read_only_session() as session:
        return {"cast": player.cast_for(session, slug=campaign, reader=_reader(http))}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_api/test_rooms.py -v`
Expected: PASS, 4 tests.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/python -m ruff check backend/player/reader.py backend/api/routes/table.py tests/test_api/test_rooms.py
git add backend/player/reader.py backend/api/routes/table.py tests/test_api/test_rooms.py
git commit -m "Give a player a way to browse who they have met"
```

---

### Task 2: A seated player may move what the party carries

**Files:**
- Modify: `backend/campaign/inventory.py`, `backend/api/routes/table.py`
- Test: `tests/test_api/test_rooms.py` (append)

**Interfaces:**
- Produces: `inventory.party_holds(tx, *, slug, item) -> bool`; `give`/`drop` reachable by a seat-holder when the item is party-held.

`give` and `drop` are `guard`ed to the campaign owner (`table.py:846`, `:861`), so
no player can move a party-held item — but "interact with the party inventory" is
in the brief. This loosens exactly that case and nothing else.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.neo4j
def test_a_seated_player_may_move_a_party_held_item(table, monkeypatch):
    from backend.api import auth
    from backend.campaign import inventory

    with neo4j_session() as s:
        s.execute_write(lambda tx: roles.seat(tx, slug=SLUG, reader="kira", role=roles.PLAYER))
        s.execute_write(lambda tx: inventory.ensure_party(tx, slug=SLUG))
        s.execute_write(lambda tx: inventory.give(
            tx, slug=SLUG, item="wheel-lock key", holder=inventory.party_id(SLUG)))

    # The actor comes from the seat, never the body -- the /sitting/answer rule.
    monkeypatch.setattr(auth, "identify", lambda token: "kira" if token == "k" else "")
    monkeypatch.setattr(auth, "readers", lambda: {"x": "owner"})
    got = TestClient(app).post(
        "/api/table/inventory/give",
        headers={"Authorization": "Bearer k"},
        json={"campaign": SLUG, "item": "wheel-lock key", "holder": "kira"},
    )
    assert got.status_code == 200


@pytest.mark.neo4j
def test_a_player_may_not_move_an_item_the_party_does_not_hold(table, monkeypatch):
    from backend.api import auth
    from backend.campaign import inventory

    with neo4j_session() as s:
        s.execute_write(lambda tx: roles.seat(tx, slug=SLUG, reader="kira", role=roles.PLAYER))
        s.execute_write(lambda tx: inventory.give(
            tx, slug=SLUG, item="the DM's notebook", holder="saltmarrow"))

    monkeypatch.setattr(auth, "identify", lambda token: "kira" if token == "k" else "")
    monkeypatch.setattr(auth, "readers", lambda: {"x": "owner"})
    got = TestClient(app).post(
        "/api/table/inventory/give",
        headers={"Authorization": "Bearer k"},
        json={"campaign": SLUG, "item": "the DM's notebook", "holder": "kira"},
    )
    assert got.status_code == 403


@pytest.mark.neo4j
def test_an_unseated_reader_may_not_move_anything(table, monkeypatch):
    from backend.api import auth
    from backend.campaign import inventory

    with neo4j_session() as s:
        s.execute_write(lambda tx: inventory.ensure_party(tx, slug=SLUG))
        s.execute_write(lambda tx: inventory.give(
            tx, slug=SLUG, item="wheel-lock key", holder=inventory.party_id(SLUG)))

    monkeypatch.setattr(auth, "identify", lambda token: "stranger" if token == "s" else "")
    monkeypatch.setattr(auth, "readers", lambda: {"x": "owner"})
    got = TestClient(app).post(
        "/api/table/inventory/give",
        headers={"Authorization": "Bearer s"},
        json={"campaign": SLUG, "item": "wheel-lock key", "holder": "stranger"},
    )
    assert got.status_code == 403
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_api/test_rooms.py -v -k inventory or move`
Expected: FAIL — the seated player gets 403 from `guard`.

- [ ] **Step 3: Write minimal implementation**

Add to `backend/campaign/inventory.py`:

```python
PARTY_HOLDS = """
MATCH (h {id:$party})-[:HOLDS]->(i:Item {slug:$slug, name:$item})
RETURN count(i) AS n
"""


def party_holds(tx, *, slug: str, item: str) -> bool:
    """Whether the party -- rather than one person -- is carrying this.

    THE BOUNDARY OF WHAT A PLAYER MAY MOVE. The shared haul is the table's to
    divide; an item in an NPC's pocket or on the DM's own list is not, and the
    difference is exactly which holder the HOLDS edge starts from.
    """
    row = tx.run(PARTY_HOLDS, {"slug": slug, "party": party_id(slug), "item": item}).single()
    return bool(row and row["n"])
```

In `backend/api/routes/table.py`, replace the bare `guard(...)` in `give_item`
and `drop_item` with:

```python
def _may_move(http: Request, campaign: str, item: str) -> None:
    """The owner may move anything; a seated player may move the party's own.

    NOT A WEAKENING OF `guard`, A SECOND DOOR BESIDE IT. `guard` still decides
    everything else on this router, and the only thing this admits is a person
    with a chair at this table moving something the table already shares.
    """
    reader = _reader(http)
    with read_only_session() as session:
        role = roles.role_of(session, slug=campaign, reader=reader)
        shared = inventory.party_holds(session, slug=campaign, item=item)
    if role in (roles.PLAYER, roles.DM) and shared:
        return
    guard(http, campaign)
```

Call it as `_may_move(http, request.campaign, request.item)` in both routes.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_api/test_rooms.py -v`
Expected: PASS, 7 tests.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/python -m ruff check backend/campaign/inventory.py backend/api/routes/table.py tests/test_api/test_rooms.py
git add backend/campaign/inventory.py backend/api/routes/table.py tests/test_api/test_rooms.py
git commit -m "Let the table divide what the table is carrying"
```

---

### Task 3: A session can be open, and the DM says when it is not

**Files:**
- Modify: `backend/campaign/sessions.py`, `backend/api/routes/table.py`
- Test: `tests/test_api/test_rooms.py` (append)

**Interfaces:**
- Produces: `sessions.close_session(tx, *, slug, session) -> int`; `sessions()` rows gain `open: bool`; `POST /api/table/session/close`.

Tonight's "we are playing now" needs a fact, not an inference. `closed_at` exists
nowhere in `backend/` today.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.neo4j
def test_a_new_session_is_open_and_closing_it_is_a_fact_the_dm_asserts(table):
    from backend.campaign import sessions as sess

    with neo4j_session() as s:
        made = s.execute_write(lambda tx: sess.open_session(
            tx, slug=SLUG, title="The Sea Battle"))
        sid = made["id"]
        rows = s.execute_read(lambda tx: sess.sessions(tx, slug=SLUG))
        assert [r["open"] for r in rows if r["id"] == sid] == [True]

        closed = s.execute_write(lambda tx: sess.close_session(tx, slug=SLUG, session=sid))
        assert closed == 1
        rows = s.execute_read(lambda tx: sess.sessions(tx, slug=SLUG))
        assert [r["open"] for r in rows if r["id"] == sid] == [False]


@pytest.mark.neo4j
def test_closing_a_session_twice_is_not_an_error(table):
    # A DM tapping the button twice must not see a failure.
    from backend.campaign import sessions as sess

    with neo4j_session() as s:
        made = s.execute_write(lambda tx: sess.open_session(tx, slug=SLUG, title="Twice"))
        s.execute_write(lambda tx: sess.close_session(tx, slug=SLUG, session=made["id"]))
        again = s.execute_write(lambda tx: sess.close_session(tx, slug=SLUG, session=made["id"]))
    assert again == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_api/test_rooms.py -v -k session`
Expected: FAIL — `AttributeError: ... has no attribute 'close_session'`

- [ ] **Step 3: Write minimal implementation**

Add to `backend/campaign/sessions.py`:

```python
CLOSE = """
MATCH (c:Campaign {slug:$slug})-[:HELD]->(s:Session {id:$id})
WHERE s.closed_at IS NULL
SET s.closed_at = datetime()
RETURN count(s) AS n
"""


def close_session(tx, *, slug: str, session: str) -> int:
    """The DM says the night is over.

    A FACT ASSERTED, NEVER INFERRED. "Are we playing now" could be guessed from
    a timestamp, and the guess would be wrong every time a session ran long or
    a DM forgot to start one. A wrong answer here strands players in a room
    that says the table is live when everyone has gone home.

    CLOSING A CLOSED SESSION RETURNS 0 RATHER THAN RAISING. A DM tapping twice
    is not an error, and the `WHERE s.closed_at IS NULL` clause is what makes
    the second tap a no-op instead of moving the time.
    """
    row = tx.run(CLOSE, {"slug": slug, "id": session}).single()
    return int(row["n"]) if row else 0
```

In `sessions.py`'s `LIST` query, add to the `RETURN`:
`s.closed_at IS NULL AS open`.

Add to `backend/api/routes/table.py`:

```python
class CloseSessionRequest(BaseModel):
    campaign: str = Field(min_length=1)
    session: str = Field(min_length=1)


@router.post("/session/close")
def close_session(http: Request, request: CloseSessionRequest) -> dict:
    """End the night. The DM's call, like opening it."""
    guard(http, request.campaign)
    with neo4j_session() as session:
        n = session.execute_write(lambda tx: sessions.close_session(
            tx, slug=request.campaign, session=request.session))
    return {"closed": n}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_api/test_rooms.py -v`
Expected: PASS, 9 tests.

- [ ] **Step 5: Full suite, lint, commit**

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check backend/campaign/sessions.py backend/api/routes/table.py tests/test_api/test_rooms.py
git add backend/campaign/sessions.py backend/api/routes/table.py tests/test_api/test_rooms.py
git commit -m "Let a session be open, because Tonight has to know"
```

---

## What this plan does not do

- The rooms themselves — the next plan. This one ships an API.
- The Character room and its D&D Beyond mirror. Blocked on extending
  `PythonAlchemist/ddb-mcp` to read full sheets: 4 of 5 of this table's
  characters are private, and the authenticated scrape currently returns only
  race, class and ability scores.
- Portraits for cast cards. `/api/table/portraits` already exists; the room can
  use it directly and needs nothing here.

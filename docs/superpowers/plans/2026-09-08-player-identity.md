# Player Identity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give a player a durable account and a DM-issued invite, so that "your
character" and "your seat" have somebody to belong to.

**Architecture:** Accounts are `:Account` nodes in the existing graph — no second
datastore. `auth.identify()` grows a second place to look, so `ReaderGate`,
`require_reader` and every route downstream are untouched and the existing
`ACCESS_TOKENS` deployment keeps working. Seats stay exactly as
`campaign/roles.py` already implements them.

**Tech Stack:** Python 3.12, FastAPI, Neo4j (`neo4j` driver), pytest +
`fastapi.testclient`, `hashlib.scrypt` from the stdlib (no new dependency).

**Spec:** `docs/superpowers/specs/2026-09-08-player-app-design.md` — sections 3
(identity), 6 (backend delta) and 9 (testing).

> **Executed, with three corrections. This document is kept as written, not
> back-edited, because what it got wrong is part of the record.**
>
> 1. **`/auth/register` was built and then deleted.** Task 4 below specifies it;
>    the final whole-branch review found that an open registration route hands a
>    stranger a working reader credential, and nothing downstream requires a
>    seat. Accounts are now created only by redeeming an invite. The spec is
>    corrected; these task bodies are not.
> 2. **Task 4's `Credentials` model could not satisfy Task 4's own test** — a
>    `min_length` on the login model rejects the short password the test posts
>    with a 422 where it asserts 401. Split into `Credentials` and
>    `LoginAttempt` during implementation.
> 3. **Task 5's tests were justified by a false claim about CI.** They are not
>    deselected; CI runs the whole suite against a live Neo4j, so they skipped
>    everywhere. A disposable campaign fixture now makes them run.
>
> Two defects that were in the plan's own code, found during execution: the
> account-enumeration timing oracle in `authenticate`, and the fail-open in
> `prime_account_cache`. Both fixed. See the commit history on
> `feat/player-identity`.

## Global Constraints

- Python 3.12; ruff `line-length = 100`, `target-version = "py312"`, lint select `["E", "F", "I", "UP"]`.
- No new runtime dependencies. Password hashing uses `hashlib.scrypt` from the stdlib.
- Tests that need a database are marked `@pytest.mark.neo4j` (see `pyproject.toml` markers). CI runs `pytest -m "not neo4j"`.
- **Nothing under `/api` may answer without a credential.** `tests/test_api/test_auth.py` enumerates the app's routing table and asserts this for every `/api` path. New public routes therefore live OUTSIDE `/api`. Do not add an `/api` path to `OPEN_PATHS`, and do not add an exception list to that test.
- **No response reachable without a credential may contain book prose.** Invite reads return a campaign name and an inviter name and nothing else.
- Passwords and tokens are stored hashed. `mint_*` is the only code that sees a plaintext token.
- Follow the house comment style: comments explain *why*, in capitals for the load-bearing ruling. Match the surrounding files.

---

## File Structure

| File | Responsibility |
|---|---|
| `backend/api/accounts.py` *(new)* | Password hashing, account-token minting. Pure functions, no I/O. |
| `backend/campaign/identity.py` *(new)* | `:Account` reads and writes. Cypher lives here, as `roles.py` does for seats. |
| `backend/api/auth.py` *(modify)* | `identify()` consults accounts; `gated()` decides whether the gate is closed. |
| `backend/api/routes/access.py` *(new)* | `/auth/register`, `/auth/login`, `/invite/{code}`, `/invite/{code}/accept` — all outside `/api`. |
| `backend/api/routes/table.py` *(modify)* | `POST /api/table/invite` — DM-only, mints a code. |
| `backend/api/main.py` *(modify)* | Mount the new router; extend `OPEN_PATHS`; prime the gate cache at startup. |
| `tests/test_api/test_accounts.py` *(new)* | Hashing and token round-trips. No database. |
| `tests/test_api/test_access.py` *(new)* | Register, login, invite, accept — end to end. |

**Not in this plan:** the character mirror (plan 2) and the six rooms including
the sign-in and invite screens (plan 3). This plan's deliverable is a working,
testable HTTP API.

---

### Task 1: Password hashing and account tokens

**Files:**
- Create: `backend/api/accounts.py`
- Test: `tests/test_api/test_accounts.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `hash_password(password: str) -> str`, `verify_password(password: str, stored: str) -> bool`, `mint_account_token() -> str`.

- [ ] **Step 1: Write the failing test**

```python
"""Passwords and account tokens, with no database in the way."""

from backend.api import accounts


def test_a_password_verifies_against_its_own_hash():
    stored = accounts.hash_password("correct horse battery staple")
    assert accounts.verify_password("correct horse battery staple", stored)


def test_a_wrong_password_does_not():
    stored = accounts.hash_password("correct horse battery staple")
    assert not accounts.verify_password("Correct horse battery staple", stored)


def test_the_same_password_hashes_differently_every_time():
    # A shared salt would let one cracked hash read across every account.
    a = accounts.hash_password("hunter2")
    b = accounts.hash_password("hunter2")
    assert a != b


def test_the_plaintext_is_nowhere_in_the_stored_form():
    stored = accounts.hash_password("hunter2")
    assert "hunter2" not in stored


def test_a_corrupt_stored_form_is_refused_rather_than_raising():
    # A half-written row must read as "no", not as a 500.
    for junk in ["", "nonsense", "scrypt$only$four$parts", "bcrypt$1$2$3$4$5"]:
        assert not accounts.verify_password("hunter2", junk)


def test_a_minted_token_is_long_and_unique():
    a, b = accounts.mint_account_token(), accounts.mint_account_token()
    assert a != b
    assert a.startswith("tbl-")
    assert len(a) > 40
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_api/test_accounts.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.api.accounts'`

- [ ] **Step 3: Write minimal implementation**

```python
"""Who a person is, as distinct from what they may reach.

`auth.py` answers "may this credential read the books at all", and its answer
is a DM's key. This answers "which person is this", which is the question a
character sheet needs and a shared key cannot answer.

SCRYPT FROM THE STDLIB, NOT A NEW DEPENDENCY. The alternative is argon2-cffi,
which is better in the abstract and not better enough to add a wheel to a
project whose whole password surface is one login form for a table of nine.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets

#: Deliberately slow. n=2^14 is ~50ms on the deployment's hardware, which is
#: nothing on a login and a great deal across a stolen table of hashes.
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
_DKLEN = 32
_SALT_BYTES = 16


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """The stored form. `salt` is a seam for tests, never for callers.

    SELF-DESCRIBING, so the parameters travel with the hash. Raising the work
    factor later must not invalidate every existing row -- `verify_password`
    reads n, r and p back out of the string it is checking against.
    """
    salt = salt if salt is not None else os.urandom(_SALT_BYTES)
    dk = hashlib.scrypt(
        password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=_DKLEN
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Whether this password produced that stored form.

    ANY MALFORMED STORED VALUE IS A NO, not an exception. A half-written row
    or a hash from a scheme we no longer use must read as a failed login, so
    the failure surfaces as "wrong password" rather than as a 500 that tells a
    stranger something about the shape of the database.
    """
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    _, n, r, p, salt_hex, dk_hex = parts
    try:
        dk = hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(bytes.fromhex(dk_hex)),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk.hex(), dk_hex)


def mint_account_token() -> str:
    """A session credential for one account, printed once and stored hashed.

    A DIFFERENT PREFIX FROM `auth.mint_token`, whose `dm-` says what it is.
    Two credential kinds reach `identify()` and a support conversation about
    "my key stopped working" goes better when the key says which kind it is.
    """
    return f"tbl-{secrets.token_urlsafe(32)}"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_api/test_accounts.py -v`
Expected: PASS, 6 tests.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check backend/api/accounts.py tests/test_api/test_accounts.py
git add backend/api/accounts.py tests/test_api/test_accounts.py
git commit -m "Give a person a password that survives a new browser"
```

---

### Task 2: `:Account` nodes in the graph

**Files:**
- Create: `backend/campaign/identity.py`
- Test: `tests/test_api/test_access.py` (first tests only)

**Interfaces:**
- Consumes: `accounts.hash_password`, `accounts.mint_account_token` from Task 1.
- Produces: `create_account(tx, *, email, password) -> str` (returns the plaintext token, once), `authenticate(tx, *, email, password) -> str` (token or `""`), `who_holds(tx, *, token_fp) -> str` (email or `""`), `account_count(tx) -> int`.

- [ ] **Step 1: Write the failing test**

```python
"""Accounts, invites, and the gate they sit behind."""

import pytest
from fastapi.testclient import TestClient

from backend.api import accounts, auth
from backend.api.main import app
from backend.campaign import identity
from backend.core.config import settings
from backend.core.database import neo4j_session

EMAIL = "clytemnestra@example.com"
PASSWORD = "a very long passphrase"


@pytest.fixture
def clean_accounts():
    """Accounts are global, not campaign-scoped, so each test clears its own."""
    with neo4j_session() as session:
        session.run("MATCH (a:Account) WHERE a.email STARTS WITH 'test-' DETACH DELETE a")
    yield
    with neo4j_session() as session:
        session.run("MATCH (a:Account) WHERE a.email STARTS WITH 'test-' DETACH DELETE a")


@pytest.mark.neo4j
def test_a_new_account_gets_a_token_that_identifies_it(clean_accounts):
    with neo4j_session() as session:
        token = identity.create_account(session, email="test-a@example.com", password=PASSWORD)
        assert token.startswith("tbl-")
        who = identity.who_holds(session, token_fp=auth.fingerprint(token))
    assert who == "test-a@example.com"


@pytest.mark.neo4j
def test_the_same_email_cannot_be_registered_twice(clean_accounts):
    with neo4j_session() as session:
        identity.create_account(session, email="test-b@example.com", password=PASSWORD)
        with pytest.raises(identity.EmailTaken):
            identity.create_account(session, email="test-b@example.com", password=PASSWORD)


@pytest.mark.neo4j
def test_email_is_matched_without_case(clean_accounts):
    with neo4j_session() as session:
        identity.create_account(session, email="Test-C@Example.COM", password=PASSWORD)
        token = identity.authenticate(session, email="test-c@example.com", password=PASSWORD)
    assert token


@pytest.mark.neo4j
def test_a_wrong_password_authenticates_to_nothing(clean_accounts):
    with neo4j_session() as session:
        identity.create_account(session, email="test-d@example.com", password=PASSWORD)
        assert identity.authenticate(session, email="test-d@example.com", password="wrong") == ""


@pytest.mark.neo4j
def test_an_unknown_email_authenticates_to_nothing(clean_accounts):
    with neo4j_session() as session:
        assert identity.authenticate(session, email="test-nobody@example.com", password=PASSWORD) == ""


@pytest.mark.neo4j
def test_logging_in_again_replaces_the_old_token(clean_accounts):
    # One live credential per account: a password change or a fresh login must
    # not leave a previous browser holding a working key.
    with neo4j_session() as session:
        first = identity.create_account(session, email="test-e@example.com", password=PASSWORD)
        second = identity.authenticate(session, email="test-e@example.com", password=PASSWORD)
        assert first != second
        assert identity.who_holds(session, token_fp=auth.fingerprint(first)) == ""
        assert identity.who_holds(session, token_fp=auth.fingerprint(second)) == "test-e@example.com"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_api/test_access.py -v -m neo4j`
Expected: FAIL — `ImportError: cannot import name 'identity' from 'backend.campaign'`

- [ ] **Step 3: Write minimal implementation**

```python
"""Accounts: who a person is, across browsers and across campaigns.

AN ACCOUNT IS NOT A SEAT. `roles.py` decides which table a person may read and
in which chair; this decides only that they are the same person as yesterday.
Keeping them apart is what lets one person hold seats at two tables, and what
keeps "who are you" out of the campaign plane entirely -- an `:Account` carries
no campaign property and never will.
"""

from __future__ import annotations

from backend.api import accounts
from backend.api.auth import fingerprint

CREATE = """
MERGE (a:Account {email: $email})
  ON CREATE SET a.pw_hash = $pw_hash, a.token_fp = $token_fp, a.created = datetime()
  ON MATCH  SET a.existed = true
RETURN coalesce(a.existed, false) AS existed
"""

FIND = "MATCH (a:Account {email: $email}) RETURN a.pw_hash AS pw_hash"

SET_TOKEN = "MATCH (a:Account {email: $email}) SET a.token_fp = $token_fp RETURN a.email AS email"

BY_TOKEN = "MATCH (a:Account {token_fp: $token_fp}) RETURN a.email AS email"

COUNT = "MATCH (a:Account) RETURN count(a) AS n"


class EmailTaken(ValueError):
    """Somebody already registered this address."""


def _normalise(email: str) -> str:
    """Addresses are matched without case. A person who capitalised their own
    email once must not end up with two accounts and one character sheet."""
    return email.strip().lower()


def create_account(tx, *, email: str, password: str) -> str:
    """Register, and return the one plaintext token this ever produces."""
    email = _normalise(email)
    if not email or not password:
        raise ValueError("an account needs an email and a password")
    token = accounts.mint_account_token()
    row = tx.run(
        CREATE,
        {
            "email": email,
            "pw_hash": accounts.hash_password(password),
            "token_fp": fingerprint(token),
        },
    ).single()
    if row and row["existed"]:
        # MERGE matched rather than created, so this address is spoken for.
        # The flag is cleared so a later attempt reads the same way.
        tx.run("MATCH (a:Account {email: $email}) REMOVE a.existed", {"email": email})
        raise EmailTaken(email)
    return token


def authenticate(tx, *, email: str, password: str) -> str:
    """A fresh token if the password is right, `""` if it is not.

    A NEW TOKEN ON EVERY LOGIN, replacing the last. One live credential per
    account means signing in on a new machine ends the old session, which is
    the behaviour a person expects from "log in everywhere else out".
    """
    email = _normalise(email)
    row = tx.run(FIND, {"email": email}).single()
    if not row or not accounts.verify_password(password, row["pw_hash"] or ""):
        return ""
    token = accounts.mint_account_token()
    tx.run(SET_TOKEN, {"email": email, "token_fp": fingerprint(token)})
    return token


def who_holds(tx, *, token_fp: str) -> str:
    """The email behind this token fingerprint, or `""`."""
    if not token_fp:
        return ""
    row = tx.run(BY_TOKEN, {"token_fp": token_fp}).single()
    return (row["email"] if row else "") or ""


def account_count(tx) -> int:
    """How many accounts exist. Read once at startup to decide whether the
    gate is closed; see `auth.gated`."""
    row = tx.run(COUNT).single()
    return int(row["n"]) if row else 0
```

- [ ] **Step 4: Run test to verify it passes**

Run: `docker compose up -d && uv run pytest tests/test_api/test_access.py -v -m neo4j`
Expected: PASS, 6 tests.

- [ ] **Step 5: Add the uniqueness constraint**

Neo4j `MERGE` races under concurrency; the constraint is what actually
guarantees one account per address.

```bash
docker exec dnd-neo4j cypher-shell -u neo4j -p testpassword \
  "CREATE CONSTRAINT account_email IF NOT EXISTS FOR (a:Account) REQUIRE a.email IS UNIQUE"
```

Add the same statement to whatever module already declares constraints
(`backend/graph/schema.py`) so a fresh database gets it. Read that file first
and follow its existing idiom.

- [ ] **Step 6: Lint and commit**

```bash
uv run ruff check backend/campaign/identity.py tests/test_api/test_access.py
git add backend/campaign/identity.py tests/test_api/test_access.py backend/graph/schema.py
git commit -m "An account is who you are; a seat is what you can reach"
```

---

### Task 3: The gate learns a second credential

**Files:**
- Modify: `backend/api/auth.py`
- Modify: `backend/api/main.py`
- Test: `tests/test_api/test_access.py` (append)

**Interfaces:**
- Consumes: `identity.who_holds`, `identity.account_count` from Task 2.
- Produces: `auth.gated() -> bool`, `auth.note_account_created() -> None`; `auth.identify()` keeps its signature `(token: str) -> str`.

**Why this task is delicate.** `ReaderGate.__call__` currently opens the whole
API when `readers()` is empty. A deployment that adds accounts but sets no
`ACCESS_TOKENS` would therefore be **wide open while appearing to have logins**.
The gate must close when *either* credential kind exists.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.neo4j
def test_an_account_alone_closes_the_gate(clean_accounts, monkeypatch):
    # The failure this prevents: accounts configured, ACCESS_TOKENS unset, and
    # every route answering anyone because readers() is empty.
    monkeypatch.setattr(settings, "access_tokens", "")
    with neo4j_session() as session:
        identity.create_account(session, email="test-f@example.com", password=PASSWORD)
    auth.note_account_created()
    assert auth.gated()

    client = TestClient(app)
    assert client.get("/api/table/books").status_code == 401


@pytest.mark.neo4j
def test_an_account_token_is_accepted_like_a_dm_key(clean_accounts, monkeypatch):
    monkeypatch.setattr(settings, "access_tokens", "")
    with neo4j_session() as session:
        token = identity.create_account(session, email="test-g@example.com", password=PASSWORD)
    auth.note_account_created()

    client = TestClient(app)
    ok = client.get("/api/table/books", headers={"Authorization": f"Bearer {token}"})
    assert ok.status_code == 200


def test_with_neither_kind_configured_the_gate_stays_open(monkeypatch):
    # Local development and the rest of the suite depend on this.
    monkeypatch.setattr(settings, "access_tokens", "")
    monkeypatch.setattr(auth, "_ACCOUNTS_EXIST", False)
    assert not auth.gated()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_api/test_access.py -v -k "gate or account_token"`
Expected: FAIL — `AttributeError: module 'backend.api.auth' has no attribute 'gated'`

- [ ] **Step 3: Write minimal implementation**

In `backend/api/auth.py`, add below `identify`:

```python
#: Whether any :Account exists. A CACHE, and deliberately so: `gated()` runs on
#: every request through `ReaderGate`, and a graph round-trip per request to
#: answer a question whose answer changes about twice a year is a bad trade.
#: Primed at startup and set when an account is created; a deployment that adds
#: its first account out-of-band stays open until the next restart, which is
#: why registration goes through `note_account_created`.
_ACCOUNTS_EXIST = False


def note_account_created() -> None:
    """Called after a successful registration, so the gate closes at once."""
    global _ACCOUNTS_EXIST
    _ACCOUNTS_EXIST = True


def prime_account_cache() -> None:
    """Read once at startup. Failure to reach the graph leaves the flag alone
    rather than opening the gate."""
    global _ACCOUNTS_EXIST
    try:
        from backend.campaign import identity
        from backend.core.database import read_only_session

        with read_only_session() as session:
            _ACCOUNTS_EXIST = identity.account_count(session) > 0
    except Exception:
        pass


def gated() -> bool:
    """Whether this deployment refuses anonymous callers.

    EITHER CREDENTIAL KIND CLOSES IT. The open-when-unset rule was written when
    a DM's key was the only key, and its argument -- a deployment with no
    tokens is one nobody can reach, because the frontend has none to send --
    stops being true the moment a person can register. Accounts alone must
    close the gate, or adding logins would open the books.
    """
    return bool(readers()) or _ACCOUNTS_EXIST
```

Then extend `identify` to consult accounts after the environment:

```python
def identify(token: str) -> str:
    """Whose token this is, or `""`.

    TWO KINDS, CHECKED CHEAPEST FIRST. A DM's key is a constant-time compare
    against a handful of environment entries; an account token costs a graph
    lookup, so it is only reached when the environment has already said no.
    """
    if not token:
        return ""
    offered = fingerprint(token)
    who = ""
    for digest, name in readers().items():
        if hmac.compare_digest(offered, digest):
            who = name
    if who:
        return who
    if not _ACCOUNTS_EXIST:
        return ""
    from backend.campaign import identity
    from backend.core.database import read_only_session

    with read_only_session() as session:
        return identity.who_holds(session, token_fp=offered)
```

In `backend/api/main.py`, change `ReaderGate.__call__`'s open check from
`not readers()` to `not gated()` (import `gated` alongside the existing names),
and call `auth.prime_account_cache()` inside `lifespan` just after the
`readers()` check. Update the startup line so it reports both kinds:

```python
    if known or auth.gated():
        print(f"[auth] gated -- {len(known)} env key(s), accounts: {auth._ACCOUNTS_EXIST}")
    else:
        print("[auth] OPEN -- no ACCESS_TOKENS and no accounts; every endpoint answers anyone")
```

- [ ] **Step 4: Run the new tests and then the whole suite**

Run: `uv run pytest tests/test_api/test_access.py -v`
Expected: PASS.

Run: `uv run pytest -m "not neo4j" -q`
Expected: PASS. **`tests/test_api/test_auth.py` must still pass unchanged** — it
is the tripwire asserting every `/api` path refuses an anonymous caller, and
nothing in this task may weaken it.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check backend/api/auth.py backend/api/main.py
git add backend/api/auth.py backend/api/main.py tests/test_api/test_access.py
git commit -m "Close the gate on accounts too, not just on the DM's key"
```

---

### Task 4: Register and log in

**Files:**
- Create: `backend/api/routes/access.py`
- Modify: `backend/api/main.py`
- Test: `tests/test_api/test_access.py` (append)

**Interfaces:**
- Consumes: `identity.create_account`, `identity.authenticate`, `auth.note_account_created`.
- Produces: `POST /auth/register {email, password} -> {token, email}`; `POST /auth/login {email, password} -> {token, email}`. Router object `access.router`, mounted at the app root with no prefix.

**Routes live outside `/api` on purpose** — see Global Constraints.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.neo4j
def test_register_then_login_returns_usable_tokens(clean_accounts, monkeypatch):
    monkeypatch.setattr(settings, "access_tokens", "")
    client = TestClient(app)

    made = client.post("/auth/register", json={"email": "test-h@example.com", "password": PASSWORD})
    assert made.status_code == 200
    token = made.json()["token"]
    assert client.get("/api/table/books", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    again = client.post("/auth/login", json={"email": "test-h@example.com", "password": PASSWORD})
    assert again.status_code == 200
    assert again.json()["token"] != token


@pytest.mark.neo4j
def test_a_taken_email_is_refused_with_409(clean_accounts):
    client = TestClient(app)
    client.post("/auth/register", json={"email": "test-i@example.com", "password": PASSWORD})
    again = client.post("/auth/register", json={"email": "test-i@example.com", "password": PASSWORD})
    assert again.status_code == 409


@pytest.mark.neo4j
def test_a_bad_login_is_401_and_says_nothing_about_which_half_was_wrong(clean_accounts):
    client = TestClient(app)
    client.post("/auth/register", json={"email": "test-j@example.com", "password": PASSWORD})
    wrong_pw = client.post("/auth/login", json={"email": "test-j@example.com", "password": "nope"})
    no_such = client.post("/auth/login", json={"email": "test-k@example.com", "password": PASSWORD})
    assert wrong_pw.status_code == no_such.status_code == 401
    # An enumeration oracle would let a stranger learn who has an account here.
    assert wrong_pw.json()["detail"] == no_such.json()["detail"]


def test_a_short_password_is_refused(monkeypatch):
    monkeypatch.setattr(settings, "access_tokens", "")
    client = TestClient(app)
    r = client.post("/auth/register", json={"email": "test-l@example.com", "password": "short"})
    assert r.status_code == 422
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_api/test_access.py -v -k "register or login or short_password"`
Expected: FAIL — 404, the routes do not exist.

- [ ] **Step 3: Write minimal implementation**

```python
"""Getting in: registering, logging in, and taking a seat you were offered.

OUTSIDE `/api`, EVERY ROUTE HERE. `ReaderGate` refuses anything under `/api`
without a credential, and `tests/test_api/test_auth.py` enumerates the routing
table to prove it. These four routes must answer a caller who has no
credential yet -- that is what they are for -- so they live at the root and the
invariant stays absolute instead of gaining an exception list.

NOT ONE OF THEM RETURNS A WORD OF ANY BOOK.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from backend.api import auth
from backend.campaign import identity
from backend.core.database import neo4j_session

router = APIRouter(tags=["Access"])

#: Long enough that scrypt is the slow part of an attack rather than the
#: guess list. Not a composition rule: those push people toward `Passw0rd!`.
MIN_PASSWORD = 12


class Credentials(BaseModel):
    """NOT `EmailStr`, which would pull in `email-validator` -- a new runtime
    dependency for a login form used by one table. The check below is the part
    that actually matters: that a typo does not become an account nobody can
    log into."""

    email: str
    password: str = Field(min_length=MIN_PASSWORD)

    @field_validator("email")
    @classmethod
    def looks_like_an_address(cls, v: str) -> str:
        v = v.strip()
        if "@" not in v or v.startswith("@") or v.endswith("@"):
            raise ValueError("that does not look like an email address")
        return v


@router.post("/auth/register")
def register(body: Credentials) -> dict:
    with neo4j_session() as session:
        try:
            token = identity.create_account(session, email=body.email, password=body.password)
        except identity.EmailTaken:
            raise HTTPException(status_code=409, detail="that email is already registered")
    # THE GATE CLOSES ON THE FIRST ACCOUNT, not at the next restart.
    auth.note_account_created()
    return {"token": token, "email": body.email.lower()}


@router.post("/auth/login")
def login(body: Credentials) -> dict:
    with neo4j_session() as session:
        token = identity.authenticate(session, email=body.email, password=body.password)
    if not token:
        # ONE MESSAGE FOR BOTH FAILURES. Distinguishing "no such account" from
        # "wrong password" hands a stranger a list of who plays here.
        raise HTTPException(status_code=401, detail="that email and password do not match")
    return {"token": token, "email": body.email.lower()}
```

In `backend/api/main.py`: import the router and mount it with no prefix,
`app.include_router(access.router)`, and add `"/auth/register"`,
`"/auth/login"` to `OPEN_PATHS`.

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_api/test_access.py -v`
Expected: PASS.

Run: `uv run pytest tests/test_api/test_auth.py -q`
Expected: PASS — the tripwire is untouched because no `/api` path was added.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check backend/api/routes/access.py backend/api/main.py
git add backend/api/routes/access.py backend/api/main.py tests/test_api/test_access.py
git commit -m "A door a person without a key can open, outside /api on purpose"
```

---

### Task 5: Invites — mint, read, accept

**Files:**
- Modify: `backend/campaign/identity.py`
- Modify: `backend/api/routes/access.py`
- Modify: `backend/api/routes/table.py`
- Modify: `backend/api/main.py`
- Test: `tests/test_api/test_access.py` (append)

**Interfaces:**
- Consumes: `identity.create_account`, `roles.seat`, `homebrew.dm_only`.
- Produces: `identity.mint_invite(tx, *, slug, inviter) -> str`, `identity.read_invite(tx, *, code) -> dict` (`{campaign, campaign_name, inviter}` or `{}`), `identity.redeem_invite(tx, *, code, email, password) -> str`; `POST /api/table/invite`, `GET /invite/{code}`, `POST /invite/{code}/accept`.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.neo4j
def test_an_invite_names_the_table_and_no_book(clean_accounts):
    with neo4j_session() as session:
        code = identity.mint_invite(session, slug="p13-home", inviter="Chris")
    client = TestClient(app)

    # Readable with NO credential at all -- that is the whole point.
    seen = client.get(f"/invite/{code}")
    assert seen.status_code == 200
    body = seen.json()
    assert body["inviter"] == "Chris"
    assert body["campaign"] == "p13-home"
    # Nothing else. A leaked code must not be a reading licence.
    assert set(body) == {"campaign", "campaign_name", "inviter"}


@pytest.mark.neo4j
def test_an_unknown_code_is_404_not_500(clean_accounts):
    client = TestClient(app)
    assert client.get("/invite/not-a-real-code").status_code == 404


@pytest.mark.neo4j
def test_accepting_an_invite_creates_an_account_and_seats_it(clean_accounts):
    from backend.campaign import roles

    with neo4j_session() as session:
        code = identity.mint_invite(session, slug="p13-home", inviter="Chris")
    client = TestClient(app)

    taken = client.post(
        f"/invite/{code}/accept",
        json={"email": "test-m@example.com", "password": PASSWORD},
    )
    assert taken.status_code == 200
    token = taken.json()["token"]

    with neo4j_session() as session:
        assert roles.role_of(session, slug="p13-home", reader="test-m@example.com") == "player"
    assert client.get(
        "/api/table/books", headers={"Authorization": f"Bearer {token}"}
    ).status_code == 200


@pytest.mark.neo4j
def test_a_code_is_spent_once(clean_accounts):
    with neo4j_session() as session:
        code = identity.mint_invite(session, slug="p13-home", inviter="Chris")
    client = TestClient(app)
    first = client.post(f"/invite/{code}/accept", json={"email": "test-n@example.com", "password": PASSWORD})
    second = client.post(f"/invite/{code}/accept", json={"email": "test-o@example.com", "password": PASSWORD})
    assert first.status_code == 200
    assert second.status_code == 410
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_api/test_access.py -v -k invite`
Expected: FAIL — `AttributeError: module 'backend.campaign.identity' has no attribute 'mint_invite'`

- [ ] **Step 3: Write minimal implementation**

Append to `backend/campaign/identity.py`:

```python
import secrets as _secrets

MINT_INVITE = """
MATCH (c:Campaign {slug: $slug})
CREATE (i:Invite {code: $code, inviter: $inviter, created: datetime(), spent: false})
CREATE (i)-[:TO]->(c)
RETURN i.code AS code
"""

READ_INVITE = """
MATCH (i:Invite {code: $code, spent: false})-[:TO]->(c:Campaign)
RETURN c.slug AS campaign, coalesce(c.name, c.slug) AS campaign_name, i.inviter AS inviter
"""

SPEND_INVITE = "MATCH (i:Invite {code: $code, spent: false}) SET i.spent = true RETURN i.code AS code"


class InviteSpent(ValueError):
    """This code has already been used."""


def mint_invite(tx, *, slug: str, inviter: str) -> str:
    """A code for one person, for one table.

    MATCH ON THE CAMPAIGN, NEVER MERGE -- the same ruling `roles.seat` makes.
    A typo in a slug must not conjure a table that exists only because somebody
    was invited to it.
    """
    code = _secrets.token_urlsafe(18)
    row = tx.run(MINT_INVITE, {"slug": slug, "code": code, "inviter": inviter}).single()
    if not row:
        raise ValueError(f"no campaign {slug!r} to invite anybody to")
    return code


def read_invite(tx, *, code: str) -> dict:
    """What an unauthenticated stranger may learn from a code: whose game it
    is and what it is called. NOTHING ELSE EVER GOES IN THIS DICT."""
    row = tx.run(READ_INVITE, {"code": code}).single()
    return dict(row) if row else {}


def redeem_invite(tx, *, code: str, email: str, password: str) -> str:
    """Spend the code, make the account, and seat it. Returns the token."""
    from backend.campaign import roles

    found = read_invite(tx, code=code)
    if not found:
        raise InviteSpent(code)
    token = create_account(tx, email=email, password=password)
    roles.seat(tx, slug=found["campaign"], reader=_normalise(email), role="player")
    tx.run(SPEND_INVITE, {"code": code})
    return token
```

Append to `backend/api/routes/access.py`:

```python
@router.get("/invite/{code}")
def read_invite(code: str) -> dict:
    """Answers before the gate, the way `/health` does."""
    with neo4j_session() as session:
        found = identity.read_invite(session, code=code)
    if not found:
        raise HTTPException(status_code=404, detail="that invitation is not open")
    return found


@router.post("/invite/{code}/accept")
def accept_invite(code: str, body: Credentials) -> dict:
    with neo4j_session() as session:
        try:
            token = identity.redeem_invite(
                session, code=code, email=body.email, password=body.password
            )
        except identity.InviteSpent:
            raise HTTPException(status_code=410, detail="that invitation has been used")
        except identity.EmailTaken:
            raise HTTPException(status_code=409, detail="that email is already registered")
    auth.note_account_created()
    return {"token": token, "email": body.email.lower()}
```

Add to `backend/api/routes/table.py`, following the file's existing idiom:

```python
class InviteRequest(BaseModel):
    campaign: str


@router.post("/invite")
def make_invite(http: Request, request: InviteRequest) -> dict:
    """Offer somebody a chair. DM only -- seating is the DM's call."""
    dm_only(http, request.campaign, "only the DM of this table can invite people to it")
    with neo4j_session() as session:
        code = identity.mint_invite(
            session, slug=request.campaign, inviter=auth.reader_of(http) or "your DM"
        )
    return {"code": code, "url": f"/invite/{code}"}
```

`dm_only` is `def dm_only(http: Request, campaign: str, why: str = WHY_DM_ONLY)`
at `backend/api/routes/homebrew.py:340` — verified, so the call above is
correct as written. `roles.PLAYER == "player"` and `roles.ROLES` accepts it
(`backend/campaign/roles.py:29`).

In `backend/api/main.py`, `OPEN_PATHS` cannot list `/invite/{code}` because it
holds exact paths. Change the gate's open-path test to also allow any path
beginning `"/invite/"`, with a comment saying why, and add a test asserting
`/invite/<code>` is reachable while `/api/...` is not.

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_api/test_access.py -v`
Expected: PASS.

Run: `uv run pytest -q`
Expected: PASS, including `test_auth.py` unchanged.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check backend/campaign/identity.py backend/api/routes/access.py backend/api/routes/table.py backend/api/main.py
git add backend/campaign/identity.py backend/api/routes/access.py backend/api/routes/table.py backend/api/main.py tests/test_api/test_access.py
git commit -m "An invitation names the table and not one word of the book"
```

---

## Manual verification

With `docker compose up -d` and the API running:

```bash
# 1. Mint an invite as the DM (open deployment, so no header needed yet)
CODE=$(curl -s -X POST localhost:8000/api/table/invite \
  -H 'content-type: application/json' -d '{"campaign":"p13-home"}' | python3 -c 'import json,sys;print(json.load(sys.stdin)["code"])')

# 2. Read it with no credential at all — should name the table, no book text
curl -s localhost:8000/invite/$CODE

# 3. Accept it
TOKEN=$(curl -s -X POST localhost:8000/invite/$CODE/accept \
  -H 'content-type: application/json' \
  -d '{"email":"player@example.com","password":"a very long passphrase"}' \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')

# 4. The gate is now closed: this must be 401
curl -s -o /dev/null -w '%{http_code}\n' localhost:8000/api/table/books

# 5. And this must be 200
curl -s -o /dev/null -w '%{http_code}\n' localhost:8000/api/table/books \
  -H "Authorization: Bearer $TOKEN"

# 6. The new player is seated as a player, not a DM
curl -s "localhost:8000/api/table/me?campaign=p13-home" -H "Authorization: Bearer $TOKEN"
```

Step 4 is the one that matters: **registering the first account must close a
deployment that was previously open.** If it still returns 200, `gated()` is
not wired into `ReaderGate`.

---

## What this plan does not do

- The character mirror — plan 2.
- The six rooms, including the sign-in and invite *screens* — plan 3. This plan
  ships an API; the frontend still shows the `Door`.
- Loosening `give`/`drop` to seat-holders, and `closed_at` on sessions. Both
  are in spec §6 and both belong to the plans that give them a surface —
  inventory to plan 3 (the Party room), `closed_at` to plan 3 (Tonight's "we
  are playing now"). Neither is reachable by a player until then, so shipping
  identity without them leaves nothing half-open.
- Password reset by email. Out of scope in the spec (§10); a DM re-issuing an
  invite is the recovery path until then.
- Rate limiting on `/auth/login`. Worth doing before this is public; scrypt at
  n=2^14 makes online guessing slow but not free. Noted, not built.

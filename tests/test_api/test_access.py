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
        nobody = identity.authenticate(
            session, email="test-nobody@example.com", password=PASSWORD
        )
        assert nobody == ""


@pytest.mark.neo4j
def test_an_unknown_email_still_pays_for_a_password_check(clean_accounts, monkeypatch):
    # No short-circuit on a missing row: skipping the hash comparison here
    # would make "no such account" answer faster than "wrong password for a
    # real one," which is an enumeration oracle by timing alone.
    calls = []
    real_verify = accounts.verify_password

    def spy(password, stored):
        calls.append((password, stored))
        return real_verify(password, stored)

    monkeypatch.setattr(accounts, "verify_password", spy)
    with neo4j_session() as session:
        identity.authenticate(session, email="test-nobody@example.com", password=PASSWORD)
    assert len(calls) == 1
    assert calls[0][0] == PASSWORD


@pytest.mark.neo4j
def test_logging_in_again_replaces_the_old_token(clean_accounts):
    # One live credential per account: a password change or a fresh login must
    # not leave a previous browser holding a working key.
    with neo4j_session() as session:
        first = identity.create_account(session, email="test-e@example.com", password=PASSWORD)
        second = identity.authenticate(session, email="test-e@example.com", password=PASSWORD)
        assert first != second
        assert identity.who_holds(session, token_fp=auth.fingerprint(first)) == ""
        holder = identity.who_holds(session, token_fp=auth.fingerprint(second))
        assert holder == "test-e@example.com"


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


def test_an_accounts_flag_alone_closes_the_gate_without_a_real_account(monkeypatch):
    # `test_an_account_alone_closes_the_gate` above proves this end to end,
    # but it is neo4j-marked and therefore deselected from the default
    # `-m "not neo4j"` run. The rule it pins -- accounts alone close the
    # gate -- has to be checked on every run, not only when Neo4j happens to
    # be up, so this asserts it with the flag set by hand and no graph at all.
    monkeypatch.setattr(settings, "access_tokens", "")
    monkeypatch.setattr(auth, "_ACCOUNTS_EXIST", True)
    client = TestClient(app)
    assert client.get("/api/table/books").status_code == 401


def test_a_failed_priming_attempt_leaves_the_cache_alone(monkeypatch):
    # `prime_account_cache` leaving `_ACCOUNTS_EXIST` untouched on failure is
    # only a safe default once something has already set it correctly. On a
    # cache that has never primed, "leave it alone" IS "say no accounts
    # exist" -- which is exactly the bug: pinned directly, no HTTP involved.
    monkeypatch.setattr(auth, "_ACCOUNTS_EXIST", False)
    monkeypatch.setattr(auth, "_PRIMED", False)

    def boom():
        raise RuntimeError("graph is down")

    monkeypatch.setattr("backend.core.database.read_only_session", boom)
    auth.prime_account_cache()
    assert auth._ACCOUNTS_EXIST is False
    assert auth._PRIMED is False


def test_gated_retries_priming_once_the_graph_recovers(monkeypatch):
    # The property this whole fix exists for: a boot that raced Neo4j must
    # close the moment the graph answers, not stay open for the rest of the
    # process. The graph itself is faked throughout, so this runs without
    # `-m neo4j` and lands in the default CI sweep.
    monkeypatch.setattr(settings, "access_tokens", "")
    monkeypatch.setattr(auth, "_ACCOUNTS_EXIST", False)
    monkeypatch.setattr(auth, "_PRIMED", False)
    monkeypatch.setattr(auth, "_LAST_PRIME_ATTEMPT", 0.0)

    clock = {"t": 1_000.0}
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock["t"])

    calls = {"n": 0}

    class _FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def flaky_read_only_session():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("graph is down")
        return _FakeSession()

    monkeypatch.setattr("backend.core.database.read_only_session", flaky_read_only_session)
    monkeypatch.setattr("backend.campaign.identity.account_count", lambda tx: 1)

    # The graph is down. Priming fails, and with nothing else configured the
    # gate stays open -- the honest answer to a question it cannot yet answer.
    assert not auth.gated()
    assert auth._PRIMED is False
    assert calls["n"] == 1

    # Immediately again: still inside the retry window, so no second attempt
    # is spent on an outage that has not had time to change.
    assert not auth.gated()
    assert calls["n"] == 1

    # The graph recovers, and enough time passes for a retry to be due.
    clock["t"] += auth._PRIME_RETRY_SECONDS + 1
    assert auth.gated()
    assert auth._PRIMED is True
    assert calls["n"] == 2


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


#: A real table to mint invites against, seeded and torn down by
#: `invite_table` below -- NOT `p13-home`. CI's Neo4j is a fresh service
#: container with no campaigns in it at all (`.github/workflows/ci.yml`
#: starts `neo4j:5-community` from empty), so minting against a table that
#: only happens to exist on a laptop that already has a game in it meant
#: these three tests skipped in CI forever, silently, running the security
#: properties this task exists for nowhere at all.
INVITE_CAMPAIGN = "test-invite-table"


def _wipe_invite_debris(session, slug: str) -> None:
    # `:Invite` AND `:InviteClaim` (see `identity.CLAIM_INVITE`) carry no
    # `campaign` property for `check_invariants`' orphan sweep to catch, and
    # a seated `:Player` is keyed on `(reader, campaign)` rather than owned by
    # the campaign node itself -- none of `clean_accounts` (which only knows
    # `:Account`) touches any of these, so this test file has to.
    session.run(
        "MATCH (i:Invite)-[:TO]->(:Campaign {slug:$s}) "
        "OPTIONAL MATCH (claim:InviteClaim {code: i.code}) "
        "DETACH DELETE i, claim",
        {"s": slug},
    ).consume()
    session.run("MATCH (p:Player {campaign:$s}) DETACH DELETE p", {"s": slug}).consume()
    session.run("MATCH (c:Campaign {slug:$s}) DETACH DELETE c", {"s": slug}).consume()


@pytest.fixture
def invite_table():
    """A real, disposable campaign -- so `mint_invite` has something to
    MATCH in every environment this suite runs in, CI included."""
    with neo4j_session() as session:
        _wipe_invite_debris(session, INVITE_CAMPAIGN)
        session.run(
            "CREATE (:Campaign {slug:$s, name:'Invite Test Table', plane:'campaign'})",
            {"s": INVITE_CAMPAIGN},
        ).consume()
    yield INVITE_CAMPAIGN
    with neo4j_session() as session:
        _wipe_invite_debris(session, INVITE_CAMPAIGN)


def _mint_or_skip(session, *, slug: str, inviter: str) -> str:
    # BELT AND BRACES, NOT THE PRIMARY DEFENCE: `invite_table` guarantees the
    # campaign exists, so this should never actually skip. It stays as a
    # tripwire for a database that somehow doesn't have it, and the `except`
    # is narrowed to `mint_invite`'s OWN missing-campaign message rather than
    # bare `ValueError`, so a genuine future bug in `mint_invite` that also
    # happens to raise `ValueError` fails loudly instead of reading as
    # "campaign not found" and vanishing into a skip.
    try:
        return identity.mint_invite(session, slug=slug, inviter=inviter)
    except ValueError as bad:
        if f"no campaign {slug!r}" not in str(bad):
            raise
        pytest.skip(f"campaign {slug!r} is not in this database")


@pytest.mark.neo4j
def test_an_invite_names_the_table_and_no_book(clean_accounts, invite_table):
    with neo4j_session() as session:
        code = _mint_or_skip(session, slug=invite_table, inviter="Chris")
    client = TestClient(app)

    # Readable with NO credential at all -- that is the whole point.
    seen = client.get(f"/invite/{code}")
    assert seen.status_code == 200
    body = seen.json()
    assert body["inviter"] == "Chris"
    assert body["campaign"] == invite_table
    # Nothing else. A leaked code must not be a reading licence.
    assert set(body) == {"campaign", "campaign_name", "inviter"}


@pytest.mark.neo4j
def test_an_unknown_code_is_404_not_500(clean_accounts):
    client = TestClient(app)
    assert client.get("/invite/not-a-real-code").status_code == 404


@pytest.mark.neo4j
def test_accepting_an_invite_creates_an_account_and_seats_it(clean_accounts, invite_table):
    from backend.campaign import roles

    with neo4j_session() as session:
        code = _mint_or_skip(session, slug=invite_table, inviter="Chris")
    client = TestClient(app)

    taken = client.post(
        f"/invite/{code}/accept",
        json={"email": "test-m@example.com", "password": PASSWORD},
    )
    assert taken.status_code == 200
    token = taken.json()["token"]

    with neo4j_session() as session:
        assert roles.role_of(session, slug=invite_table, reader="test-m@example.com") == "player"
    assert client.get(
        "/api/table/books", headers={"Authorization": f"Bearer {token}"}
    ).status_code == 200


@pytest.mark.neo4j
def test_a_code_is_spent_once(clean_accounts, invite_table):
    with neo4j_session() as session:
        code = _mint_or_skip(session, slug=invite_table, inviter="Chris")
    client = TestClient(app)
    first = client.post(
        f"/invite/{code}/accept", json={"email": "test-n@example.com", "password": PASSWORD}
    )
    second = client.post(
        f"/invite/{code}/accept", json={"email": "test-o@example.com", "password": PASSWORD}
    )
    assert first.status_code == 200
    assert second.status_code == 410

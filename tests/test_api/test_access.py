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

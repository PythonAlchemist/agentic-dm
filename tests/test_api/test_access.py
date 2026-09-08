"""Accounts, invites, and the gate they sit behind."""

import pytest

from backend.api import auth
from backend.campaign import identity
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

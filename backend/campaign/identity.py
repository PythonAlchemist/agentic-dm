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

"""Accounts: who a person is, across browsers and across campaigns.

AN ACCOUNT IS NOT A SEAT. `roles.py` decides which table a person may read and
in which chair; this decides only that they are the same person as yesterday.
Keeping them apart is what lets one person hold seats at two tables, and what
keeps "who are you" out of the campaign plane entirely -- an `:Account` carries
no campaign property and never will.
"""

from __future__ import annotations

import secrets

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

#: A real hash of a password nobody knows, computed once at import so an
#: unknown-email login still pays scrypt's ~50ms. Task 4's 401 reads the same
#: for "no such account" and "wrong password" precisely so a stranger cannot
#: learn who has an account here; a faster reply on one branch would leak that
#: fact through timing even with identical response bodies, so both branches
#: must call `verify_password` no matter which one the row search took.
_DUMMY_HASH = accounts.hash_password(secrets.token_hex(32))


class EmailTaken(ValueError):
    """Somebody already registered this address."""


def _normalise(email: str) -> str:
    """Addresses are matched without case. A person who capitalised their own
    email once must not end up with two accounts and one character sheet."""
    return email.strip().lower()


def create_account(tx, *, email: str, password: str) -> str:
    """Register, and return the one plaintext token this ever produces.

    THE HASH AND THE MINT HAPPEN BEFORE THE EXISTENCE CHECK, ON PURPOSE. It
    looks like waste -- why pay scrypt's ~50ms and burn a token for an address
    that turns out to be taken? -- and checking first would put the enumeration
    oracle back that `_DUMMY_HASH` was written to close. A taken address would
    then answer in microseconds and a free one in ~50ms, so a stranger could
    read off who plays here by timing alone, whatever the response body says.
    Every call pays the same price. Do not "optimise" this.
    """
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

    `verify_password` RUNS ON EVERY CALL, unknown email included, against
    `_DUMMY_HASH` when there is no row. Short-circuiting on a missing row
    would make "no such account" answer faster than "wrong password for a
    real one," and that timing gap is an enumeration oracle by itself --
    see `_DUMMY_HASH`.
    """
    email = _normalise(email)
    row = tx.run(FIND, {"email": email}).single()
    stored = (row["pw_hash"] if row else None) or _DUMMY_HASH
    verified = accounts.verify_password(password, stored)
    if row is None or not verified:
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

#: `MERGE`s an `:InviteClaim` keyed on the code -- NOT a `MATCH ... SET
#: spent = true` on the `:Invite` itself. That single-statement form looks
#: atomic and is not: Cypher evaluates a `MATCH`'s predicate once, binds the
#: node, and does not re-check `spent` at write time, so two accepts racing
#: the same code can both read `spent: false` before either commits and both
#: seat somebody. A fresh node MERGEd under `invite_claim_code` (see
#: `schema.py`) is the same fix `identity.CREATE` already uses for
#: `EmailTaken`: the UNIQUENESS CONSTRAINT, not the MERGE, is what forces two
#: racing claims on one code to resolve to one `ON CREATE` and one `ON
#: MATCH` rather than two successes.
CLAIM_INVITE = """
MATCH (i:Invite {code: $code})-[:TO]->(c:Campaign)
MERGE (claim:InviteClaim {code: $code})
  ON CREATE SET claim.created = datetime(), i.spent = true
  ON MATCH  SET claim.already_claimed = true
RETURN c.slug AS campaign, coalesce(c.name, c.slug) AS campaign_name,
       i.inviter AS inviter, coalesce(claim.already_claimed, false) AS already_claimed
"""


class InviteSpent(ValueError):
    """This code has already been used."""


def mint_invite(tx, *, slug: str, inviter: str) -> str:
    """A code for one person, for one table.

    MATCH ON THE CAMPAIGN, NEVER MERGE -- the same ruling `roles.seat` makes.
    A typo in a slug must not conjure a table that exists only because somebody
    was invited to it.
    """
    code = secrets.token_urlsafe(18)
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
    """Claim the code, make the account, and seat it. Returns the token.

    `tx` MUST BE A TRANSACTION THIS FUNCTION'S CALLER CONTROLS THE COMMIT OF
    -- `session.execute_write(lambda tx: redeem_invite(tx, ...))`, never a
    bare `Session` -- because every statement below has to land together or
    not at all. CLAIMING FIRST IS WHAT MAKES THAT SAFE: if `create_account`
    then raises `EmailTaken`, or `roles.seat` fails, the exception propagates
    out of this function uncaught, `execute_write` rolls the whole
    transaction back, and the `:InviteClaim` this call just made rolls back
    with it -- so a bad email guess does not burn a good code. Claiming
    inside the same transaction as the write it gates, rather than as a
    separate auto-commit statement, is also what stops a good redemption
    from leaving a seatless account behind: either everything after the
    claim lands too, or the claim itself never happened.
    """
    from backend.campaign import roles

    row = tx.run(CLAIM_INVITE, {"code": code}).single()
    if not row or row["already_claimed"]:
        raise InviteSpent(code)
    token = create_account(tx, email=email, password=password)
    roles.seat(tx, slug=row["campaign"], reader=_normalise(email), role="player")
    return token

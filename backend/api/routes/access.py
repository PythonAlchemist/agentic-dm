"""Getting in: signing in, and taking a seat you were offered.

OUTSIDE `/api`, EVERY ROUTE HERE. `ReaderGate` refuses anything under `/api`
without a credential, and `tests/test_api/test_auth.py` enumerates the routing
table to prove it. These three routes must answer a caller who has no
credential yet -- that is what they are for -- so they live at the root and the
invariant stays absolute instead of gaining an exception list.

NOT ONE OF THEM RETURNS A WORD OF ANY BOOK.

THERE IS NO REGISTRATION ROUTE, AND ITS ABSENCE IS THE DESIGN. An account is
created in exactly one place: `POST /invite/{code}/accept`, which needs a code
the DM minted by hand and which always seats the person it creates. A
`/auth/register` sitting open beside these was a self-service reader
credential -- POST some JSON, receive a `tbl-` token, and `ReaderGate` hands
you the prose of two published books -- and the product never called it: the
landing page offers a stranger sign-in and an invite link, nothing else.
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


class _WithEmail(BaseModel):
    """NOT `EmailStr`, which would pull in `email-validator` -- a new runtime
    dependency for a login form used by one table. The check below is the part
    that actually matters: that a typo does not become an account nobody can
    log into."""

    email: str

    @field_validator("email")
    @classmethod
    def looks_like_an_address(cls, v: str) -> str:
        v = v.strip()
        if "@" not in v or v.startswith("@") or v.endswith("@"):
            raise ValueError("that does not look like an email address")
        return v


class Credentials(_WithEmail):
    """Accepting an invite -- the one place an account is made.
    `MIN_PASSWORD` is a rule about what a NEW password may be, not about what
    an existing one is -- `LoginAttempt` below carries no such rule, because a
    login checks a password against what is stored, and must not 422 an
    account whose password predates this rule."""

    password: str = Field(min_length=MIN_PASSWORD)


class LoginAttempt(_WithEmail):
    """No length rule: a wrong password must fail as a 401, the one message
    for both failures, not as a 422 that gives its length away."""

    password: str


@router.post("/auth/login")
def login(body: LoginAttempt) -> dict:
    with neo4j_session() as session:
        token = identity.authenticate(session, email=body.email, password=body.password)
    if not token:
        # ONE MESSAGE FOR BOTH FAILURES. Distinguishing "no such account" from
        # "wrong password" hands a stranger a list of who plays here.
        raise HTTPException(status_code=401, detail="that email and password do not match")
    return {"token": token, "email": body.email.lower()}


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
    # ONE TRANSACTION, NOT A BARE SESSION -- see `identity.redeem_invite`.
    # `execute_write` rolls the whole thing back on any exception, which is
    # what lets the claim happen first without burning a code on a bad email.
    with neo4j_session() as session:
        try:
            token = session.execute_write(
                lambda tx: identity.redeem_invite(
                    tx, code=code, email=body.email, password=body.password
                )
            )
        except identity.InviteSpent:
            raise HTTPException(status_code=410, detail="that invitation has been used")
        except identity.EmailTaken:
            # ITS OWN MESSAGE, NOT THE GENERIC "already registered". This is
            # the returning player who clicked their DM's link with the
            # address they already play under, and a frontend cannot route
            # them to sign-in if this 409 reads exactly like every other one.
            # It says what to do rather than only what went wrong.
            raise HTTPException(
                status_code=409,
                detail="that email already has an account here; sign in first",
            )
    # THE GATE CLOSES ON THE FIRST ACCOUNT, not at the next restart.
    auth.note_account_created()
    return {"token": token, "email": body.email.lower()}

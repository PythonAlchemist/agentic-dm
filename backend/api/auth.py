"""Who may read the graph, and how the API knows.

THE GRAPH IS TWO PUBLISHED BOOKS. 1,378 canon sections holding 1.6 million
characters of prose from Curse of Strahd and Keys from the Golden Vault. The
reader renders them in full, chat answers quote them, and `/homebrew/section`
returns them whole. `data/` is gitignored for exactly this reason; a public URL
is the same text one step further out.

So the deployment is gated, and the gate is HERE rather than in front of the
web app. A login wall on the frontend leaves the API's own URL reachable, and
whoever finds it gets a searchable copy of both books without ever loading the
page. The frontend carries a credential; this decides whether it is good.

ONE TOKEN PER PERSON, NOT ONE SHARED PASSWORD. The DM confirms each reader
owns the books and issues them a token of their own. That makes access a list
of named people rather than a secret that spreads, lets one be revoked without
disturbing the rest, and means a leaked token says whose it was.

HASHED AT REST. The environment holds SHA-256 of each token, never the token
itself, so the deployment's configuration is not a set of working credentials.
`mint_token` is the only thing that ever sees the plaintext, and it prints it
once for the DM to hand over.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time

from fastapi import Header, HTTPException

from backend.core.config import settings

logger = logging.getLogger(__name__)

#: Paths that answer before the gate. `/health` so a platform can tell whether
#: the process is up without holding a credential, and the docs so a reader
#: reaching the bare URL learns it is a private deployment rather than meeting
#: a bare 401. `/auth/register` and `/auth/login` are how a credential is
#: acquired in the first place -- gating them would mean nobody could ever get
#: in. Neither returns a word of the book.
OPEN_PATHS = frozenset(
    {"/health", "/", "/docs", "/openapi.json", "/redoc", "/auth/register", "/auth/login"}
)


def fingerprint(token: str) -> str:
    """The stored form of a token. SHA-256, hex, lower case."""
    return hashlib.sha256(token.encode()).hexdigest()


def mint_token() -> str:
    """A new token for one person. Printed once and never stored in the clear.

    `token_urlsafe(32)` is 256 bits, which is far past guessing and short
    enough to paste into a login box without a mistake.
    """
    return f"dm-{secrets.token_urlsafe(32)}"


class MisconfiguredTokens(RuntimeError):
    """`ACCESS_TOKENS` is set and none of it parses.

    THE ONE FAILURE THE OPEN-WHEN-UNSET RULE DOES NOT COVER. `require_reader`
    is open when NOTHING is configured, which is what makes local development
    and the test suite work, and the argument for it is that a deployment which
    forgets tokens is one nobody can reach -- the frontend would have no token
    to send either.

    That argument does not hold for a MALFORMED value. A quoting mishap or the
    wrong separator leaves `ACCESS_TOKENS` set, every entry dropped, and the
    gate open -- while the frontend's stored token still works, so nobody
    notices. Two published books, served to anyone who finds the URL, announced
    by one startup line nobody reads.
    """


def readers() -> dict[str, str]:
    """`{fingerprint: who}`, read from the environment.

    Configured as `ACCESS_TOKENS="alice:<sha256>,bob:<sha256>"`. The name is
    for the DM's own records -- who was issued what -- and is never shown to a
    caller, since a 401 that names the people who WOULD have got in is telling
    a stranger something.
    """
    found: dict[str, str] = {}
    raw = (settings.access_tokens or "").strip()
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry or ":" not in entry:
            continue
        who, _, digest = entry.partition(":")
        found[digest.strip().lower()] = who.strip()
    if raw and not found:
        raise MisconfiguredTokens(
            "ACCESS_TOKENS is set but no entry parses as `name:sha256`. "
            "Refusing to serve, because the alternative is serving two "
            "published books to anyone at all."
        )
    return found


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


#: Whether any :Account exists. A CACHE, and deliberately so: `gated()` runs on
#: every request through `ReaderGate`, and a graph round-trip per request to
#: answer a question whose answer changes about twice a year is a bad trade.
#: Primed at startup and set when an account is created; a deployment that adds
#: its first account out-of-band stays open until the next restart, which is
#: why registration goes through `note_account_created`.
_ACCOUNTS_EXIST = False

#: Whether `_ACCOUNTS_EXIST` has ever been read from the graph successfully.
#: FALSE MEANS "DON'T KNOW," NOT "NO" -- `gated()` treats an unprimed cache as
#: something to retry, not something to trust. Before this flag existed, a
#: boot that raced Neo4j (container ordering, a cold start, a rolling restart)
#: left `_ACCOUNTS_EXIST` at its `False` default and NOTHING EVER TOUCHED IT
#: AGAIN except a fresh registration or a fresh process -- so an
#: accounts-only deployment that lost that race came up wide open and stayed
#: that way, silently, for the rest of its life.
_PRIMED = False

#: `time.monotonic()` at the last priming attempt, successful or not.
#: MONOTONIC, NOT WALL CLOCK -- an NTP correction or a DST change moving the
#: wall clock backward would let a retry fire immediately forever; monotonic
#: only ever moves forward, so the window it measures is real elapsed time.
_LAST_PRIME_ATTEMPT = 0.0

#: How long a failed (or never-made) priming attempt is trusted before
#: `gated()` tries again. Short enough that a graph coming back is noticed
#: within one blip of downtime; long enough that a persistent outage costs a
#: trickle of retries rather than a graph round-trip on every request. A
#: persistent outage cannot leak book text regardless of this number -- every
#: `/api` route that would needs the same graph this does, and is down
#: alongside it.
_PRIME_RETRY_SECONDS = 5.0


def note_account_created() -> None:
    """Called after a successful registration, so the gate closes at once."""
    global _ACCOUNTS_EXIST
    _ACCOUNTS_EXIST = True


def prime_account_cache() -> None:
    """Read `_ACCOUNTS_EXIST` from the graph, and remember whether it worked.

    UNKNOWN IS RETRIED, NOT TRUSTED. Trying once and leaving the flag alone on
    failure is safe for a flag that was already `True` -- but at startup the
    flag has never been anything but its `False` default, so "leave it alone"
    on the FIRST attempt is indistinguishable from declaring the deployment
    open. `_PRIMED` records whether an attempt has ever actually succeeded,
    and `gated()` keeps retrying, rate-limited, until one does -- so a boot
    race against Neo4j closes the moment the graph answers rather than for
    the rest of the process's life.

    A GRAPH-DOWN DEPLOYMENT CANNOT SERVE BOOK TEXT EITHER WAY -- every `/api`
    route that would needs the same graph this does -- so what this closes is
    not "exposure while Neo4j is down," it is "exposure for however long after
    Neo4j comes back nobody happened to retry."

    THE EXCEPTION IS LOGGED, NOT SWALLOWED. The only signal an operator used
    to get was a startup line reading `accounts: False`, which says "no
    accounts" when what actually happened is "could not tell."
    """
    global _ACCOUNTS_EXIST, _PRIMED
    try:
        from backend.campaign import identity
        from backend.core.database import read_only_session

        with read_only_session() as session:
            _ACCOUNTS_EXIST = identity.account_count(session) > 0
        _PRIMED = True
    except Exception:
        logger.exception("could not read the account count from the graph; will retry")


def gated() -> bool:
    """Whether this deployment refuses anonymous callers.

    EITHER CREDENTIAL KIND CLOSES IT. The open-when-unset rule was written when
    a DM's key was the only key, and its argument -- a deployment with no
    tokens is one nobody can reach, because the frontend has none to send --
    stops being true the moment a person can register. Accounts alone must
    close the gate, or adding logins would open the books.

    CHEAPEST CHECK FIRST, THEN A RATE-LIMITED RETRY OF THE EXPENSIVE ONE. The
    environment compare is free; the account flag might not be known yet, so
    when it isn't this reprimes -- at most once every `_PRIME_RETRY_SECONDS`,
    since `gated()` runs on every request under `ReaderGate` and a graph
    round-trip on every single one of them is not a price a security check
    should charge the whole API.
    """
    global _LAST_PRIME_ATTEMPT
    if readers():
        return True
    if not _PRIMED:
        now = time.monotonic()
        if now - _LAST_PRIME_ATTEMPT >= _PRIME_RETRY_SECONDS:
            _LAST_PRIME_ATTEMPT = now
            prime_account_cache()
    return _ACCOUNTS_EXIST


def reader_of(request) -> str:
    """Whose request this is, as the gate decided it.

    READ FROM THE SCOPE, not re-derived from the header. `ReaderGate` has
    already identified the caller in constant time; a route doing it again
    would be a second implementation of the same rule, free to disagree with
    the one that actually decides whether the request is served.

    Empty when the deployment is open, which is a real answer rather than a
    missing one: nobody was identified because nobody had to be.
    """
    return request.scope.get("reader", "") if request is not None else ""


def require_reader(authorization: str = Header(default="")) -> str:
    """A FastAPI dependency: the caller's name, or 401.

    OPEN WHEN NEITHER CREDENTIAL KIND IS CONFIGURED -- branches on `gated()`,
    not on `readers()` alone. That used to be safe because a deployment which
    forgets `ACCESS_TOKENS` is one nobody can reach, since the frontend would
    have no token to send either; the argument stops holding the moment an
    account can be registered, and this dependency would otherwise stay
    dormant-open next to a `ReaderGate` that had already closed. No route uses
    it today, which is exactly why it must not disagree with `ReaderGate`
    about what "open" means -- the day a route does use it, it inherits
    whichever answer is wrong.
    """
    if not gated():
        return "anyone (no tokens or accounts configured)"
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=401,
            detail="this deployment is private; a reader token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    who = identify(token.strip())
    if not who:
        raise HTTPException(status_code=401, detail="that token is not one of ours")
    return who

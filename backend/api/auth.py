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
#: a bare 401. `/auth/login` is how a RETURNING player gets a working token
#: back -- gating it would mean a person who already has an account could
#: never sign in again. It returns no word of the book.
#:
#: THERE IS NO `/auth/register` HERE, AND THERE MUST NOT BE. An open
#: registration route is a self-service reader credential: a stranger POSTs
#: JSON, gets a `tbl-` token, `note_account_created` closes the gate behind
#: them, `identify` then honours the token they just minted, and `ReaderGate`
#: waves the request through to routes that hand back the prose of two
#: published books. An account is created in exactly one place --
#: `POST /invite/{code}/accept` -- which requires a code the DM issued by
#: hand and always seats the person it creates.
OPEN_PATHS = frozenset({"/health", "/", "/docs", "/openapi.json", "/redoc", "/auth/login"})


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

    NO `_ACCOUNTS_EXIST` SHORT-CIRCUIT. It used to skip the lookup when the
    cache said there were no accounts, and the cache is `False` both when
    there genuinely are none AND when priming never succeeded -- so a boot
    that raced Neo4j left every account token unrecognised for the life of the
    process, and every player 401'd until somebody restarted the container.
    The saving was never real either: this line is only reached AFTER the
    environment compare has already said no, i.e. on a request that would
    otherwise be refused anyway.

    A GRAPH FAILURE IS A REFUSAL, NOT A 500. Returning `""` here means "this
    token is not one of ours", which is the fail-closed answer and the one the
    caller already knows how to render as a 401. The alternative -- letting
    the driver's exception out of a security check -- turns a database blip
    into a stack trace on every request, and tells a stranger more about the
    deployment than a 401 does.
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
    from backend.campaign import identity
    from backend.core.database import read_only_session

    try:
        with read_only_session() as session:
            return identity.who_holds(session, token_fp=offered)
    except Exception:
        logger.exception("could not check an account token against the graph; refusing it")
        return ""


#: Whether any :Account exists. A CACHE, and deliberately so: `gated()` runs on
#: every request through `ReaderGate`, and a graph round-trip per request to
#: answer a question whose answer changes about twice a year is a bad trade.
#: Primed at startup and set when an account is created; a deployment that adds
#: its first account out-of-band stays open until the next restart, which is
#: why accepting an invite goes through `note_account_created`.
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

#: Whether the LAST priming attempt raised. THIS IS THE THIRD STATE, and the
#: distinction it draws is the whole point: UNKNOWN-AFTER-ASKING IS NOT THE
#: SAME AS NEVER-ASKED, AND FOR TWO PUBLISHED BOOKS THE FIRST FAILS CLOSED.
#:
#: Never attempted (`_PRIMED` false, this false) is a deployment that has not
#: been asked the question -- local development, and the test suite, where
#: `TestClient` never runs `lifespan` -- and it stays OPEN, which is what keeps
#: a laptop with no database usable.
#:
#: Attempted and failed (`_PRIMED` false, this true) is a deployment that DID
#: ask and could not find out, and it is CLOSED. The earlier ruling here was
#: that a graph which is down cannot serve book prose anyway, so exposure only
#: begins when it recovers -- which is exactly when the retry heals it. That is
#: wrong by up to `_PRIME_RETRY_SECONDS`: the retry fires on a timer, not at
#: the instant of recovery, so there is a window in which the graph is up,
#: `gated()` still says `False`, and `player.audience` maps the resulting empty
#: reader to the DM view -- the widest one there is.
#:
#: Attempted and succeeded (`_PRIMED` true) uses the real answer.
_PRIME_FAILED = False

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
    """Called after an account is created, so the gate closes at once.

    `POST /invite/{code}/accept` is the ONLY caller, because it is the only
    thing that makes an account -- see `OPEN_PATHS` for why there is no
    self-service registration route to call it too.
    """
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

    A FAILED ATTEMPT IS RECORDED AND FAILS CLOSED -- see `_PRIME_FAILED`. The
    earlier argument for leaving the gate open through an outage was that a
    graph which is down cannot serve book text either way, since every `/api`
    route that would needs this same graph. That is true DURING the outage and
    false for up to `_PRIME_RETRY_SECONDS` after it ends, which is the window
    this fills.

    THE EXCEPTION IS LOGGED, NOT SWALLOWED. The only signal an operator used
    to get was a startup line reading `accounts: False`, which says "no
    accounts" when what actually happened is "could not tell."
    """
    global _ACCOUNTS_EXIST, _PRIMED, _PRIME_FAILED
    try:
        from backend.campaign import identity
        from backend.core.database import read_only_session

        with read_only_session() as session:
            _ACCOUNTS_EXIST = identity.account_count(session) > 0
        _PRIMED = True
        _PRIME_FAILED = False
    except Exception:
        # RECORDED, NOT JUST LOGGED. `gated()` reads this to tell an
        # unanswerable question from one nobody asked -- see `_PRIME_FAILED`.
        _PRIME_FAILED = True
        logger.exception("could not read the account count from the graph; will retry")


def gated() -> bool:
    """Whether this deployment refuses anonymous callers.

    EITHER CREDENTIAL KIND CLOSES IT. The open-when-unset rule was written when
    a DM's key was the only key, and its argument -- a deployment with no
    tokens is one nobody can reach, because the frontend has none to send --
    stops being true the moment a person can register. Accounts alone must
    close the gate, or adding logins would open the books.

    THE RETRY RUNS BEFORE THE ENVIRONMENT CHECK, NOT AFTER IT. It used to sit
    below `if readers(): return True`, which made it unreachable on precisely
    the deployment this branch exists for: a HYBRID one, with `ACCESS_TOKENS`
    set AND accounts in use. There `readers()` is always truthy, so the retry
    never ran, a boot that raced Neo4j left `_PRIMED` false forever, and every
    account token was refused until somebody restarted the container. The
    early return still short-circuits the ANSWER; it must not short-circuit
    the repair.

    A RATE-LIMITED RETRY OF THE EXPENSIVE CHECK. `gated()` runs on every
    request under `ReaderGate`, so an unprimed cache reprimes at most once
    every `_PRIME_RETRY_SECONDS` -- a graph round-trip on every single request
    is not a price a security check should charge the whole API.

    THREE STATES, NOT TWO -- see `_PRIME_FAILED`. Never asked is open; asked
    and unanswered is closed; asked and answered uses the answer.
    """
    global _LAST_PRIME_ATTEMPT
    if not _PRIMED:
        now = time.monotonic()
        if now - _LAST_PRIME_ATTEMPT >= _PRIME_RETRY_SECONDS:
            _LAST_PRIME_ATTEMPT = now
            prime_account_cache()
    if readers():
        return True
    if _PRIME_FAILED:
        return True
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

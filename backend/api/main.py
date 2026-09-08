"""FastAPI application entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.api import auth

#: `OPEN_PATHS` IS DATA AND `MisconfiguredTokens` IS A TYPE, so importing them
#: by name is safe -- neither is a function a test reassigns. Every CALLABLE is
#: reached as `auth.<name>` instead, `readers` included: it is the one this
#: module used to hold as a bare name, and it is monkeypatched in the same
#: tests that patch `auth.identify`, for the reason `ReaderGate` records below.
from backend.api.auth import (
    OPEN_PATHS,
    MisconfiguredTokens,
)
from backend.api.routes import access, homebrew, lab, table
from backend.core.config import settings


class ReaderGate:
    """Refuse anything under `/api` without a reader token.

    RAW ASGI RATHER THAN A ROUTE DEPENDENCY because the chat router carries a
    WebSocket, and a dependency that raises `HTTPException` has no response to
    raise it into. At this level both scopes look the same and the guarantee is
    the simple one: nothing under `/api` answers without a token, whatever kind
    of route it turns out to be.

    THE WEBSOCKET IS GATED BY THE SAME RULE and accepts a valid token like any
    other route -- but a browser cannot set a header on a WebSocket handshake,
    so it is unreachable from `web/` while the deployment is gated. Nothing in
    `web/` opens it, so that costs nothing today. If it is ever wired up it
    needs a real handshake; the token in a query string is not the answer,
    since that puts a credential in every proxy log and referrer.

    `gated` AND `identify` GO THROUGH `run_in_threadpool`, BECAUSE BOTH CAN
    TOUCH NEO4J AND THE DRIVER IS THE BLOCKING ONE. `gated` may reprime the
    account cache; `identify` runs a Cypher lookup for any token the
    environment did not recognise. FastAPI already sends `def` route handlers
    to the threadpool for exactly this reason, but ASGI middleware gets no
    such treatment -- so calling either of these straight from this coroutine
    stalls the WHOLE event loop, every request on the process, for the length
    of one graph round-trip. Awaiting them here keeps the loop free without
    changing their signatures, which other callers rely on being synchronous.

    CALLED AS `auth.gated` / `auth.identify`, NEVER A BARE NAME FROM
    `from ... import`. A name imported that way is snapshotted at import
    time; reassigning `auth.identify` later -- which is exactly what a test
    monkeypatching a fake reader does -- would leave this middleware still
    holding the original function and every such test would 401 for a reason
    that has nothing to do with what it is testing. The qualified form looks
    the attribute up on every call, so a patched `auth` module reaches here.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        if not await run_in_threadpool(auth.gated):
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        # OPEN_PATHS IS AN EXACT-MATCH SET AND CANNOT NAME `/invite/{code}` --
        # the code is part of the path, not a fixed string, so no entry in
        # that set could ever express it. A PREFIX CHECK ON "/invite/" IS THE
        # NARROWEST WIDENING THAT WORKS: it is not a substring test (so
        # "/api/foo/invite/x" is still refused) and it is anchored at the
        # start (so "/api/invite/x" -- which starts with "/api", never
        # "/invite" -- is still refused too). Nothing under `/api` can ever
        # match this branch, so `ReaderGate`'s invariant that every `/api`
        # path is gated holds exactly as before.
        if path in OPEN_PATHS or path.startswith("/invite/"):
            await self.app(scope, receive, send)
            return

        # PREFLIGHT IS NOT A READ. The browser sends `OPTIONS` without the
        # `Authorization` header by design, so gating it would fail every
        # cross-origin call before the real request was ever made. It carries
        # no book text; CORS below decides whether it is answered.
        if scope["type"] == "http" and scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return

        offered = ""
        for key, value in scope.get("headers", []):
            if key == b"authorization":
                scheme, _, token = value.decode("latin-1").partition(" ")
                if scheme.lower() == "bearer":
                    offered = token.strip()
                break

        who = await run_in_threadpool(auth.identify, offered)
        if who:
            # THE NAME TRAVELS. `identify` returns WHO, and this used to throw
            # that away -- so the per-person-token design's whole payoff, that
            # "a leaked token says whose it was", never reached a request. No
            # log carried a name and no route could know its caller. Stashed on
            # the scope, which both HTTP and WebSocket handlers can read, and
            # `require_reader` returns it to any route that asks.
            scope["reader"] = who
            await self.app(scope, receive, send)
            return

        # NO WEBSOCKET ROUTE EXISTS TODAY -- `chat.py` held the only one and
        # is gone. This branch stays because the gate is raw ASGI precisely so
        # both scopes look the same to it: the day a socket is added it is
        # already covered, which is the whole argument for gating here rather
        # than in a dependency.
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = JSONResponse(
            {"detail": "this deployment is private; a reader token is required"},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
        await response(scope, receive, send)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup/shutdown."""
    # Startup: ensure data directories exist
    settings.pdf_dir.mkdir(parents=True, exist_ok=True)
    settings.transcript_dir.mkdir(parents=True, exist_ok=True)
    settings.audio_dir.mkdir(parents=True, exist_ok=True)

    # SAID OUT LOUD, BOTH WAYS. The graph holds the prose of two published
    # books, so "did the tokens get set" is the one deployment question worth
    # answering at startup rather than by trying the URL in a private window.
    # A MALFORMED VALUE STOPS THE PROCESS rather than opening the gate. Unset
    # is a deliberate, documented open; set-but-unparseable is a mistake, and
    # the mistake used to serve two books to anyone who found the URL while the
    # frontend's stored token went on working, so nobody would notice.
    try:
        known = auth.readers()
    except MisconfiguredTokens as exc:
        print(f"[auth] REFUSING TO START -- {exc}")
        raise
    auth.prime_account_cache()
    if known or auth.gated():
        # THE NAMES, NOT JUST THE COUNT. "which keys are live" is the question
        # an operator actually has -- a count of 2 reads the same whether it is
        # alice and bob or a stale key nobody meant to leave configured -- and
        # this line is the only place it is ever answered.
        named = ", ".join(sorted(known.values())) or "none"
        print(
            f"[auth] gated -- {len(known)} env key(s): {named}; "
            f"accounts: {auth._ACCOUNTS_EXIST}"
        )
    else:
        print("[auth] OPEN -- no ACCESS_TOKENS and no accounts; every endpoint answers anyone")

    yield

    # Shutdown: cleanup if needed
    pass


app = FastAPI(
    title="D&D DM Assistant",
    description="AI-powered Dungeon Master Assistant with RAG and Knowledge Graph",
    version="0.1.0",
    lifespan=lifespan,
)

# ORDER MATTERS, AND IT IS THE REVERSE OF WHAT IT READS AS. Starlette builds
# the stack so that the LAST middleware added is the OUTERMOST, so adding the
# gate first and CORS second puts CORS around it -- which is what makes a 401
# arrive at the browser as a 401 rather than as an opaque CORS failure the
# frontend cannot tell apart from the API being down.
app.add_middleware(ReaderGate)

_origins = [o.strip() for o in settings.allowed_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    # THE CREDENTIAL IS A BEARER TOKEN, NOT A COOKIE, so the browser never
    # needs to attach one on our behalf -- and `allow_credentials` alongside
    # `allow_origins=["*"]` is a combination the CORS spec forbids outright.
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# THREE ROUTERS. There were eleven, and seven of them were built on a schema
# the database does not have -- `entity_type` on 0 of 3,147 entities, 0
# `BELONGS_TO` edges -- so they answered `[]` convincingly to anyone who asked.
# `lab` is the research console, `homebrew` the drafting flow, `table` the
# product's own surface.
app.include_router(lab.router, prefix="/api/lab", tags=["Agent Lab"])
app.include_router(homebrew.router, prefix="/api/homebrew", tags=["Homebrew"])
app.include_router(table.router, prefix="/api/table", tags=["Table"])
# NO PREFIX, ON PURPOSE -- these are the routes that answer a caller who has
# no credential yet. See `access.py` and the `OPEN_PATHS` entries above.
app.include_router(access.router)


@app.get("/")
async def root():
    """Health check endpoint."""
    return {
        "status": "ok",
        "service": "D&D DM Assistant",
        "version": "0.1.0",
    }


@app.get("/health")
async def health():
    """Detailed health check."""
    return {
        "status": "healthy",
        "components": {
            "api": "ok",
            "openai": "configured" if settings.openai_api_key else "missing",
        },
    }

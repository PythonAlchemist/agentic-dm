# Table — the player's app — design

**Status:** proposed. Mockups in Figma, file `Table — Player flow`, page
`v2 — redesign` (boards 1–8). Decision flow in FigJam,
`Table — player flow (decisions)`.
**Scope of this spec:** the player's half of the product — how a person gets in,
what rooms they get, and what the backend owes them. The DM's frame is unchanged
except where noted in *Out of scope*.

---

## 1. What a player has today

Three tabs. `Shell.tsx` forks the nav on `role`, and a player is given **Your
table**, **Log** and **Party** out of the DM's seven-plus-Lab. The campaign home
is a role-forked column. There is no character anywhere, no way to browse who
the party has met, and no route to the SRD.

The credential is worse than the nav. `backend/api/auth.py` mints one opaque
bearer token per person, hashed into `ACCESS_TOKENS`, pasted into the `Door` and
kept in `localStorage`. That design is right for the DM — it is a book-licence
check, and its docstring argues the case well — but it gives a player no durable
identity, so "view and update **your** character" has nobody to belong to.

Meanwhile the backend is further along than the frontend. Player-shaped reads
already exist and are already careful:

| Already player-safe | Where |
|---|---|
| entity page, aliased and revealed-only | `player/reader.py:110` `ENTITY_PLAYER`, `:319` `entity_for` |
| section page | `player/reader.py:336` `section_for` |
| search, anchored on revealed + reference books | `api/routes/table.py:553` `SEARCH_PLAYER` |
| maps, audience derived from the seat | `api/routes/table.py:625` `MAPS_PLAYER` |
| the party's shared holdings | `api/routes/table.py:828` `party_ledger` |
| "what do we know", quoting with **no model in the loop** | `/api/table/ask` |

**The work is mostly a product-side surface over reads that exist**, plus one
genuinely missing subsystem (the character) and one genuinely missing identity
layer (accounts).

---

## 2. The concept, and the one it replaces

An earlier version of this design made **the session timeline the spine**: the
campaign home was a chronicle, newest night first, and everything else hung off
the moment it happened. It was built, reviewed and rejected.

The reason is worth recording, because it will otherwise be re-proposed. A
timeline makes the product **a document about the past** — something you read
once, alone, in order. But a player's anchor is not the sequence of nights; it
is the world as the table currently knows it. *My character, our stuff, the
people we have met, where we are, when we next play.* Time is one axis among
several, not the skeleton.

**The player's app is a companion to a shared world.** Six rooms:

> **Tonight · Character · Party · Cast · Journal · Maps**

The session survives as a fact stamped on everything (`from Saltmarrow · s4`,
`met session 3`) and as the Journal, which is a scrapbook rather than an essay.
Nothing else hangs off it.

The second failure is equally worth recording: the rejected screens rendered
**the API's rows rather than a player's situations**. Every list item wore a
provenance rule-bar, which is `player/reader.py`'s mental model leaking through
the UI. Provenance is kept — it is the product's identity — but it moves onto
attribution lines and card footers, where a claim is actually made.

---

## 3. Identity: an account is who you are, a seat is what you can reach

These are two questions and they get two mechanisms. Conflating them is what
makes the current token both a licence check and an identity, and bad at one of
them.

**The account** is new. `:Account {email, pw_hash, token_fp}` nodes in the graph
— no second datastore. `POST /auth/login` issues a bearer token of the existing
shape and stores its fingerprint on the account. **There is no self-service
registration route**; accounts are created only by redeeming an invite (below).

A `/auth/register` open to anyone was implemented and then removed during the
identity build, and the reason is worth keeping: it made "identified" mean *can
POST JSON* rather than *holds a credential the DM issued*, and nothing
downstream requires a seat — `backend/api/routes/campaign.py`'s `list_entities`,
`search_graph` and `get_full_graph` take no `Request` and check nothing at all.
A stranger could register and read raw canon. **Any future route that mints a
credential must either require an invite or require a seat before that
credential counts.**

**`auth.identify()` grows a second place to look** and nothing else changes:

```
identify(token) →  ACCESS_TOKENS fingerprints   (the DM's key, untouched)
               →  :Account.token_fp             (new)
               →  ""                            (refused)
```

`ReaderGate`, `require_reader` and `OPEN_PATHS` are not modified. The existing
deployment keeps working through a release that adds accounts; there is no flag
day and no migration.

**The seat** already exists and is unchanged: `(:Player)-[:PLAYS_IN {role}]->
(:Campaign)`, written by `campaign/roles.py:57` `seat()`, read by `:73`
`role_of()` and `:95` `seated()`. An account with no seat in a campaign reaches
nothing in that campaign.

### This narrows book exposure rather than widening it

`auth.py` justifies per-person tokens on the grounds that the graph holds the
full prose of two published books. Player accounts do not weaken that, because
**no player-shaped read returns unrevealed canon**: `SEARCH_PLAYER` anchors on
`REVEALED` plus books flagged `reference=true`, and `/ask` quotes only shown
passages. A seated player cannot reach a section the DM has not read aloud. The
strict licence check stays on DM keys, where it belongs.

### Invites

| Route | Gate | Returns |
|---|---|---|
| `POST /api/table/invite` | DM only | a code and a URL |
| `GET /invite/{code}` | **open, outside `/api`** | campaign name, inviter name — *nothing else* |
| `POST /invite/{code}/accept` | open, consumes the code | creates the account, seats as `player`, returns a token |
| `POST /auth/login` | open, outside `/api` | a token |

The middle rows are the load-bearing ones. They answer *before* the reader gate,
the way `/health` does, so an invited stranger holding no credential can be told
whose game they have been asked to join. They must never return book text.

**They live outside `/api`, and that is a requirement rather than a preference.**
`ReaderGate` guarantees that nothing under `/api` answers without a credential,
and `tests/test_api/test_auth.py` enforces it by enumerating the app's own
routing table — so a route added later is covered the day it is added. Putting a
public route under `/api` would force that test to grow an exception list, and an
invariant with exceptions is not an invariant. The root is where the already-open
paths (`/health`, `/docs`) live.

**The `Door` demotes rather than dies.** The sign-in page carries a secondary
"Running one, with a key?" affordance that swaps the email fields for today's
token field. DM keys keep working at the same URL.

---

## 4. Provenance, and the one thing a player is never shown

`web/DESIGN.md` §6 gives four channels — hue, glyph, word, and serif-vs-grotesk
— and the promise they serve: a reader can always tell what the published book
says from what the DM wrote from what was said at the table.

**Players see three sources, not four.** `§ BOOK`, `✎ YOURS`, `❝ TABLE`. The
`◇ INVENTED` mark is DM-only.

This is not a carve-out invented for this design; `player/reader.py:130` already
refuses to send the field, and states the reason: which parts of a character a
model supplied is *"a fact about the AUTHORSHIP, useful to the person writing
and corrosive to the person playing."* Material a model drafted still reaches
the player — it is the DM's campaign material — and it renders as `✎ YOURS`,
because from the player's side that is exactly what it is.

**Consequence for copy:** no player-facing string may name the author. Phrases
of the form "the model supplied it", "generated", or "no book stands behind
this" are refused at review. The last is a statement about the book and would be
permissible on its own, but in practice it only ever appears as a tell.

---

## 5. The rooms

| # | Room | Route | What it is for | Board |
|---|---|---|---|---|
| 1 | **Tonight** | `/c/{campaign}` | The room you open on a Thursday: the next sitting with RSVP, what happened last, the trail so far, the cast so far, and a rail carrying your character, the party, the haul and where you are. Every tile is a door. | `27:2` |
| 2 | **Character** | `/c/{campaign}/character` | The D&D Beyond mirror. | `30:2` |
| 3 | **Party** | `/c/{campaign}/party` | The party as a character: roster with hit points, the shared haul with provenance, the gold, the seats. | `34:2` |
| 4 | **Cast** | `/c/{campaign}/cast` | Everyone met, under the names the table learned. | `35:2` |
| 5 | **Dossier** | `/c/{campaign}/e/{id}` | One person, crew or place in full. | `36:2` |
| 6 | **Journal** | `/c/{campaign}/journal` | A scrapbook of nights. | `38:2` |
| 7 | **Map** | `/c/{campaign}/m/{id}` | Full-bleed; the map is the screen. | `39:2` |
| 8 | **What we know** | overlay, any room | `/ask` raised over what you were doing. | `40:2` |

Three of these deserve their reasoning recorded.

**Cast is the room that did not exist.** A player had no way to browse who they
had met — the data was reachable only by opening a session and following a name.
It is also where the alias mechanic becomes visible: Prisoner 13 renders under
the number because that is what the table learned, which is `ENTITY_PLAYER`'s
`as_name` behaviour surfaced rather than explained.

**Character splits by mutability, spatially.** The parts that change on a
Thursday — hit points, temp, conditions, hit dice, death saves, carried items,
your own notes — are large editable tiles. Everything that changes at level-up
is a dense read-only mirror. The rule is stated once in words and then carried
entirely by the box: **boxed fields change here; everything else is mirrored
from D&D Beyond.** No hue is spent on it, because `palette.ts` reserves hue for
sources and an affordance may not borrow one.

**What we know is an overlay, not a page.** It is a gesture available in every
room rather than a destination, and the panel says on its face that nothing in
it was generated.

---

## 6. Backend: what exists, what must change

### Reused unchanged

`/api/table/me`, `/log`, `/ask`, `/search`, `/sessions`, `/sittings`,
`/sitting/answer`, `/inventory`, `/inventory/provenance`, `/maps`, `/map/pins`,
`/asset/{id}`, `/portraits`, plus `entity_for` and `section_for`.

### New — the character subsystem

The D&D Beyond mirror is a settled decision with **zero code today**.

| Route | Gate | Does |
|---|---|---|
| `POST /api/table/character/link` | seat | binds `(:Player)-[:PLAYS]->(:Entity:PC)` to a DDB id |
| `POST /api/table/character/sync` | seat | refetches the public DDB character, caches the mirror |
| `GET /api/table/character` | seat | the mirror plus table-state |
| `POST /api/table/character/state` | seat | writes hp, temp, conditions, notes |

`roles.py` already anticipates the shape: `:Player` is not the character they
play; that is an `:Entity:PC` in the campaign plane.

**D&D Beyond serves only *public* characters** to an unauthenticated fetch. A
private sheet is a normal outcome, not an error: detect it, and say so with the
fix in the message. Failing blank is the one unacceptable behaviour.

### New — the cast read

`GET /api/table/cast` — revealed entities for this campaign with kind, alias,
first `at_session` and portrait asset. Derivable today only by stitching `/log`
to N entity calls, which is why the room does not exist.

### Changed — the party may touch the party's stuff

`give` and `drop` are `guard`ed to the owner (`api/routes/table.py:846`, `:861`),
so no player can move a party-held item. "Interact with the party inventory" is
in the brief, so this must loosen — **scoped to seat-holders, and only for items
held by the party or by a PC of that campaign.** Everything else on the router
stays as it is.

The precedent to copy is `/sitting/answer`, the one existing write with no
`guard`: *"the answerer comes from the seat, not the body."* The new writes take
no `reader` field; the actor is derived from the seat.

### Changed — a session can be open

No `closed_at` exists anywhere in `backend/`. Tonight's "we are playing now"
state must be a fact the DM asserts, never inferred from timestamps: add
`closed_at` and `POST /api/table/session/close`, and an `open` flag on
`/sessions`.

### Not changed, deliberately

**No generative endpoint is exposed to a player, on any path.** `/ask` is
quotation. `DMAgent` and every drafting route stay behind `dm_only`/`guard`.

---

## 7. Data the design assumes and the graph does not have

Verified on 2026-09-08 against the local deployment: `/api/table/seats` returns
`[]`, `/api/table/inventory` returns `{"held":[]}`, and the graph holds **no
`:Entity:PC` and no `:Player` nodes** for `p13-home`. The real party exists only
on D&D Beyond, campaign *Key from the GV* (`7113818`), which has **nine assigned
players**.

Two requirements follow, and they are requirements rather than observations:

1. **Every player surface is sized for N, not 4.** The mockups draw four
   because four fit; the real table is nine. The Party roster is a list that
   scrolls, not a fixed row of cards. Tonight's rail shows the three lowest on
   hit points plus an overflow link. Any string that hard-codes a party size
   ("split four ways") is computed.
2. **Seeding is part of the work.** A campaign whose seats and PCs are empty
   must render as a first-run state, not as a broken page.

---

## 8. States that must be drawn before build

The rejected version drew happy paths; these are the ones that decide whether
the product feels solid.

| State | Behaviour |
|---|---|
| signed in, **seated nowhere** | Its own screen. Not a blank campaign list. |
| invite code invalid or spent | Says which, and offers to sign in. |
| character not linked | The link form, with the private-sheet refusal as a real state. |
| DDB sync failed / stale | Show the mirror with its age; never silently show stale data as fresh. |
| campaign with no sessions yet | First-run copy in Tonight, Journal and Cast. |
| token refused mid-session | The `Door`, then reload — the existing behaviour in `Shell.tsx` is correct and is kept. |

---

## 9. Testing

- **The gate, per role.** A seated player receives 403 on every `dm_only` and
  `guard`ed route; the tests assert the refusal, not the hidden button.
- **`invented` never leaves the building.** A test asserts no player-shaped
  response contains a non-null `invented` field, for entity, section, search,
  ask and cast. This is the promise in §4 and the one most likely to regress
  when a new read is added.
- **Unrevealed canon is unreachable.** A player token cannot retrieve a section
  the DM has not revealed, by id or by search.
- **Hidden pins are not sent.** Assert on the payload, not the render.
- **`identify()` accepts both credential kinds** and an env-only deployment is
  unaffected by the accounts table being empty.
- **Inventory scope.** A seated player may move a party-held item and may not
  move another campaign's item.

---

## 10. Out of scope

- The DM's frame, the Lab, and the rebuilt DM Log. The DM keeps seven tabs.
- Campaign export, deletion, and password reset by email delivery.
- Live-session presence and anything real-time. Tonight's "open" state is a
  poll of `/sessions`, not a socket.
- Mobile. Desktop widths only, as designed.
- Writing character *builds* in Table. Level-ups happen in D&D Beyond, and that
  is the point of the mirror.

---

## 11. Open questions

1. **Which character is "you"** when one person plays two characters — the DDB
   campaign has a player with two. The seat binds a person to a campaign, not to
   a PC, so `PLAYS` must tolerate more than one and the UI needs a chooser.
2. **Whether unrevealed *rooms* on a map render.** Hidden pins are settled;
   whether the geometry around them is itself a reveal is undecided in the data
   model.
3. **Whether Party and Character should merge.** Six nav items may be one too
   many. Kept separate because legibility of rooms was the correction being
   made, and minimalism was what got rejected.

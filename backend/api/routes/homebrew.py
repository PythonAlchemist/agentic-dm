"""Approve a generation into the graph, or take it back out.

THE CARD IS THE GATE. A generation is held by the client until a person looks
at it and presses store; nothing a model produces reaches the graph on its own.
That is the same rule the alias and edge-review scripts follow -- a model
proposes, a human reads, one step applies -- moved to where a DM works.

THE DRAFT IS NOT SERVER STATE. `/lab/generate` already returns the whole
payload and throws it away; storing is posting that payload back, possibly
edited. A server-side draft would die on restart, and the lab is explicit that
its in-memory sessions are scratch. A store flow that depends on a session
surviving is a store flow that loses work.

VALIDATED AGAIN HERE. The payload has been through a browser and a person's
hands since the model produced it, so the two required provenance lists are
re-checked and every citation is resolved against sections that actually exist.
The schema-level contract is worth nothing if the persistence boundary takes
the client's word for it.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from backend import player
from backend.agents.generator import KINDS, SHAPES
from backend.api import auth
from backend.campaign import homebrew, ontology, reader, store
from backend.campaign.chain import move_plan, position_for, remove_plan, walk
from backend.campaign.model import PART_OF
from backend.core.config import settings
from backend.core.database import neo4j_session, read_only_session

logger = logging.getLogger(__name__)
router = APIRouter()


class StoreRequest(BaseModel):
    campaign: str
    #: VALIDATED AGAINST THE GENERATOR'S OWN SET, never a literal repeated
    #: here. This was `Literal["quest", "npc", "monster", "scene"]` in three
    #: separate files while `KINDS` was the source of truth in a fourth -- and
    #: it bit exactly where predicted: fleshing out a `location` was rejected
    #: by a schema that had never heard of element kinds.
    kind: str
    title: str
    body: str
    #: What the model wrote before the DM touched it. Kept beside `body` so
    #: "what did a person change" stays answerable.
    generated_body: str = ""
    from_canon: list[dict] = Field(default_factory=list)
    #: Claims the card already re-filed as citing the DM's own material. Sent
    #: back so the write can UNION it with `from_canon` and split the pair
    #: again -- the card's honesty must not cost these claims their place, and
    #: the boundary still gets to disbelieve either list.
    from_yours: list[dict] = Field(default_factory=list)
    invented: list[str] = Field(default_factory=list)
    from_context: list[str] = Field(default_factory=list)
    sources: list[dict] = Field(default_factory=list)
    #: The canon section this goes after in the running order. None means the
    #: DM did not place it -- legal, and the only option for a campaign with no
    #: book at all.
    anchor: str | None = None
    model: str = ""

    @field_validator("kind")
    @classmethod
    def _askable(cls, value: str) -> str:
        if value not in KINDS:
            raise ValueError(f"unknown kind {value!r}; expected one of {sorted(KINDS)}")
        return value


class ClusterRequest(StoreRequest):
    """A generation that declares what it contains.

    Extends `StoreRequest` rather than replacing it, so the single-artifact
    path and its tests are untouched and the two cannot drift apart on the
    fields they share.
    """

    elements: list[dict] = Field(default_factory=list)
    edges: list[dict] = Field(default_factory=list)
    #: Element names the DM kept. None means all of them, which is what a
    #: freshly generated card sends before anyone has touched it.
    approved: list[str] | None = None
    #: Keys of backwards edges the DM said to turn round, from
    #: `cluster.edge_key`. Empty by default: a reversed edge is a real
    #: relationship pointing the wrong way, and which way it should point is
    #: not something to decide on the DM's behalf.
    accept_reversed: list[str] = Field(default_factory=list)
    #: Colliding name -> `link` or `rename`.
    resolutions: dict[str, str] = Field(default_factory=dict)


class OrderRequest(BaseModel):
    campaign: str
    section_id: str
    #: For a move. None puts it at the head.
    after: str | None = None


@router.get("/campaigns")
def campaigns(http: Request) -> dict:
    """The campaigns this reader may see, with what each draws on.

    THE READER'S TABLES, NOT THE DEPLOYMENT'S. This listed every table on the
    deployment -- slug, name, books, homebrew section count: the existence
    and size of other people's games -- to any token. A seated player sees
    the tables they sit at; an owner sees their own; the open deployment
    (nobody identified) keeps the full list, because there is one person at
    the machine and the picker is theirs.

    `roles.tables_for` IS THE SAME PREDICATE `/table/log`'s membership gate
    reuses, moved out of this module so the second caller does not have to
    restate the WHERE clause -- see `roles.tables_for`'s docstring.
    """
    from backend.campaign import roles

    reader = auth.reader_of(http)
    try:
        with read_only_session() as session:
            found = store.read_campaigns(session)
            if reader:
                mine = roles.tables_for(session, reader=reader)
                found = [c for c in found if c.slug in mine]
            return {
                "campaigns": [
                    {
                        "slug": c.slug,
                        "name": c.name,
                        "books": list(c.books),
                        "sections": len(store.running_order(session, c.slug)),
                    }
                    for c in found
                ]
            }
    except Exception:  # noqa: BLE001 - a picker is not worth failing a page for
        logger.warning("could not list campaigns", exc_info=True)
        return {"campaigns": []}


@router.get("/running-order")
def running_order(http: Request, campaign: str) -> dict:
    """What this table plays, in order, with each section's origin.

    SKIPPED SECTIONS ARE RETURNED IN PLACE, marked. A section the DM cut that
    simply vanished from the list would read as one that never existed, and the
    DM would have no way to put it back.
    """
    # THE DM'S. A running order is every scene the book holds and every scene
    # they wrote, in the order they mean to run them -- which is the plot of
    # everything the table has not reached yet, listed.
    dm_only(http, campaign,
            "the running order is what your DM means to run, which is most of "
            "what has not happened yet.")
    with read_only_session() as session:
        links, start = store.read_chain(session, campaign)
        order = list(walk(links, start, bound=len(links) + 2).order)
        skipped = store.read_skipped(session, campaign)
        found = {c.slug: c for c in store.read_campaigns(session)}
        campaign_row = found.get(campaign)
        spine = (
            [s for b in campaign_row.books for s in store.spine_order(session, b)]
            if campaign_row
            else []
        )
        # The chapter travels with the heading so a picker can group by
        # adventure. An anthology's running order is thirteen unconnected
        # heists in a row, and a flat list of 546 sections offers a museum
        # room as readily as the voyage a scene is actually about.
        # THE NESTING TRAVELS TOO. The harvest recorded `depth` and
        # `parent_index` on every canon section and the running order threw
        # both away, so a tree arrived as one flat list -- which is why an
        # encounter that happens DURING a scene could only be placed as its
        # sibling, before the thing it occurs inside.
        found = {
            dict(r)["id"]: dict(r)
            for r in session.run(
                f"""
                MATCH (s:Section) WHERE s.id IN $ids
                OPTIONAL MATCH (c:Chapter)-[:HAS_SECTION]->(s)
                OPTIONAL MATCH (s)-[:{PART_OF}]->(inside:Section)
                RETURN s.id AS id, s.heading AS heading, c.slug AS chapter,
                       s.depth AS depth, s.index AS index,
                       s.parent_index AS parent_index,
                       s.kind AS kind, inside.id AS inside
                """,
                {"ids": order + sorted(skipped)},
            )
        }
        headings = {k: v["heading"] for k, v in found.items()}
        chapters = {k: v["chapter"] for k, v in found.items()}
        # A canon section names its parent by INDEX within its chapter; a
        # campaign one by an edge, because it may sit inside another campaign
        # section and has no index of its own.
        # Keyed on a section's OWN index, which is what `parent_index` points
        # at. Keying it on `parent_index` made every section its own sibling's
        # child: `Trek to the Prison` came back inside `Using the Golden
        # Vault` rather than inside the chapter.
        by_index = {
            (v["chapter"], v["index"]): k
            for k, v in found.items()
            if v["chapter"] is not None
        }
        parents = {
            k: (
                v["inside"]
                or by_index.get((v["chapter"], v["parent_index"]), "")
            )
            for k, v in found.items()
        }
        levels = {
            k: ontology.level_of(v["kind"] or "", v["depth"]) for k, v in found.items()
        }

    placed = {section_id: index for index, section_id in enumerate(order)}
    rows = [
        {
            "section_id": section_id,
            "heading": headings.get(section_id, section_id),
            "origin": "campaign" if section_id.startswith("hb:") else "canon",
            "skipped": False,
            "chapter": chapters.get(section_id) or "",
            "parent": parents.get(section_id) or "",
            "level": levels.get(section_id, "section"),
        }
        for section_id in order
    ]
    # Skipped sections are slotted back at the book position they would occupy,
    # so the list reads as the book with cuts marked rather than as a book with
    # holes in it.
    for section_id in sorted(skipped, key=lambda s: spine.index(s) if s in spine else 0):
        after = position_for(spine, frozenset(placed), section_id)
        at = placed.get(after, -1) + 1 if after else 0
        rows.insert(
            at,
            {
                "section_id": section_id,
                "heading": headings.get(section_id, section_id),
                "origin": "canon",
                "skipped": True,
                "chapter": chapters.get(section_id) or "",
                "parent": parents.get(section_id) or "",
                "level": levels.get(section_id, "section"),
            },
        )
    return {"campaign": campaign, "sections": rows}


def _plan_for(request: ClusterRequest):
    """Re-derive the plan from the payload and the graph. Never the client's.

    THE BROWSER'S WORD IS WORTH NOTHING, which is the same rule
    `store_generation` already follows for citations. A payload has been round
    tripped through a page and edited by a person since the model produced it,
    so the collision scan, the id minting and every drop are recomputed here
    rather than trusted.
    """
    from backend.campaign.cluster import plan_cluster
    from backend.campaign.homebrew import LABELS

    with read_only_session() as session:
        found = {c.slug: c for c in store.read_campaigns(session)}
        campaign = found.get(request.campaign)
        if campaign is None:
            raise HTTPException(status_code=404, detail=f"no campaign {request.campaign!r}")
        aliases = store.canon_aliases(session, campaign.books)
        rows = [
            dict(r)
            for r in session.run(
                "MATCH (e:Entity {plane:'campaign', campaign:$c}) "
                "RETURN e.id AS id, e.kind AS kind, labels(e) AS labels",
                {"c": request.campaign},
            )
        ]
        # `existing` KEEPS `:PC`. It is the id-collision scan -- a PC mints an
        # id the same way any other campaign entity does (`mint_id`), and a
        # generation naming its owner's character must still be caught as a
        # reuse rather than attempted as a fresh CREATE against the id
        # uniqueness constraint.
        existing = frozenset(r["id"] for r in rows)
        # `existing_kinds` DOES NOT. A PC has no entry in `LABELS` and would
        # otherwise fall through to `LORE`, handing `plan_cluster` a player's
        # character to classify as unwritten lore. `:PC` is the discriminator
        # `inventory.py` and `characters.py` already match a character by;
        # `kind` is an incidental property on the same node. Omitted rather
        # than mapped to a label: `_kind_of`'s own fallback for an unlisted
        # reused id is "NPC", already the safer guess than lore.
        existing_kinds = {
            r["id"]: LABELS.get(r["kind"] or "", "LORE")
            for r in rows if "PC" not in r["labels"]
        }
    # WHAT THE CAMPAIGN ALREADY HOLDS, AND WHAT EACH OF THEM IS. `plan_cluster`
    # stays pure; the types it needs for a reused endpoint are read here and
    # handed over, the same way `canon_aliases` and `existing_ids` are.
    #
    # AS A PARAMETER, WHICH IT WAS NOT. This updated a module-global dict in
    # `cluster` once per request and never cleared it: it grew for the life of
    # the process, two concurrent plans raced on it, and an element deleted and
    # re-minted left a stale kind for the next plan to read. The comment above
    # said "stays pure" while the line below it was the impurity.
    return plan_cluster(
        reused_kinds=existing_kinds,
        campaign=request.campaign,
        elements=request.elements,
        edges=request.edges,
        # The generation itself is a node, and the one most declared edges
        # point at.
        root_name=request.title,
        root_kind=request.kind,
        accept_reversed=frozenset(request.accept_reversed or ()),
        canon_aliases=aliases,
        approved=None if request.approved is None else frozenset(request.approved),
        existing_ids=existing,
        resolutions=request.resolutions,
    )


def guard(http: Request, campaign: str) -> str:
    """Refuse a write to a table this reader does not own. Returns the owner.

    CALLED BY EVERY MUTATING ROUTE HERE, and `test_every_write_route_is_guarded`
    fails if one is added without it -- the same shape as the auth sweep, which
    exists because a router added later must be covered the day it is added.

    IT CLAIMS AS WELL AS CHECKS. A campaign with no owner is taken by the first
    identified reader who writes to it, so protection arrives without a
    migration and without a DM being locked out of a table they made before any
    of this existed.

    ON THE OPEN DEPLOYMENT THIS DOES NOTHING, which is correct: with
    `ACCESS_TOKENS` unset nobody is identified, and there is no one to check.
    """
    from backend.campaign import ownership

    reader = auth.reader_of(http)
    with neo4j_session() as session:
        owner = session.execute_read(
            lambda tx: ownership.owner_of(tx, campaign))
        if not ownership.may_write(owner, reader):
            raise HTTPException(
                status_code=403,
                detail=f"{campaign!r} belongs to another reader",
            )
        if not owner and reader:
            owner = session.execute_write(
                lambda tx: ownership.claim(tx, campaign, reader))
    return owner


def may_touch(http: Request, campaign: str) -> None:
    """Refuse a read-shaped probe of a table this reader may not write to.

    `guard` WITHOUT THE CLAIM. `plan-cluster` writes nothing -- the card calls
    it on every keystroke -- but it answers with collisions against the
    campaign's existing entities and canon aliases, which is a name oracle.
    The check is the same `ownership.may_write` rule `guard` applies; what is
    deliberately absent is the auto-claim, because a dry run against a typo'd
    or unclaimed slug must not hand its caller the table.
    """
    from backend.campaign import ownership

    reader = auth.reader_of(http)
    with read_only_session() as session:
        owner = ownership.owner_of(session, campaign)
    if not ownership.may_write(owner, reader):
        raise HTTPException(
            status_code=403,
            detail=f"{campaign!r} belongs to another reader",
        )


#: What a player is told when a DM-only surface refuses them.
#:
#: THE REASON HAS TO TRAVEL, because one gate now guards three different
#: things. A player clicking Library was told "the assistant answers the DM
#: only", which is not what they clicked and not why they were refused -- a
#: message that explains the wrong thing reads as a broken product rather than
#: as a closed door.
WHY_DM_ONLY = (
    "that is your DM's to see. What your table has been shown is on the log "
    "and on the entity and scene pages."
)

#: What an identified reader who runs NO table is told when they hit a
#: campaign-less Lab surface on a gated deployment.
#:
#: A DIFFERENT DOOR, NOT THE SAME ONE. `WHY_DM_ONLY` is aimed at a player who
#: HAS a table and is being pointed at what their table has already been
#: shown -- true for a seated player, false and useless for someone who is
#: seated nowhere. Telling them to "check the log" when there is no table and
#: no log would be a message that explains the wrong refusal, the exact
#: failure `WHY_DM_ONLY` itself exists to avoid.
WHY_NO_TABLE = (
    "the assistant answers a DM, and a table is what makes someone a DM. "
    "Create a campaign, or ask the DM running one to seat you as its DM, "
    "and book-only chat opens up."
)


def dm_only(http: Request, campaign: str, why: str = WHY_DM_ONLY) -> None:
    """Refuse a surface that has not been taught to keep a secret.

    THE ASSISTANT READS THE WHOLE BOOK. Retrieval seeds itself from canon and
    the campaign plane together, and there is no revealed-closure path through
    it yet -- so a player asking "who is Strahd" would be answered out of the
    book, gated screens or not.

    CLOSED, NOT FILTERED. A model given the secret and asked not to say it has
    already been given the secret: it shapes the prose around it, declines in a
    way that confirms it, or leaks it under mild rephrasing. Refusing the
    surface is the only honest state until generation can be SEEDED from
    `player.visible_ids`, which now exists for exactly that.

    NO CAMPAIGN IS NOT NO GATE. This used to return early on an empty
    campaign, and `campaign` is OPTIONAL on the lab routes -- book-only canon
    mode is a real DM mode -- so a player who simply omitted the field walked
    past the check: the backend's own `!== false`. Failing closed outright
    would break canon-only chat for every DM instead, so the rule is: an empty
    campaign is allowed for a reader who RUNS some table (owns a campaign, or
    sits in a `dm` chair at one -- `roles.runs_a_table`), and for the open
    deployment, where nobody is identified and there is one person at the
    machine. Everyone else is refused.

    A BRAND-NEW DM IS REFUSED HERE ON PURPOSE, and that is a real cost, not a
    free one: ownership is claimed on first WRITE (`ownership.claim`), so
    someone who opens book-only Lab before creating anything runs no table
    yet and gets `WHY_NO_TABLE`, not the assistant. The alternative -- letting
    any identified reader through because most identified readers are DMs --
    is exactly the shape of the hole this function was just closed for: a
    convenience early-return that trusts a caller instead of checking them.
    The fix for a locked-out new DM is a table to run, not a wider gate.

    TWO REASONS TO BE REFUSED HERE, NOT ONE. A reader who is seated
    somewhere -- as a PLAYER, since the owner-or-dm branch above already let
    a DM through -- knows what a table is, and `why` is the caller's own
    reason for refusing them (`/lab/reset` says a reset is the DM's to
    press). A reader seated nowhere at all has no table for that reason to
    be about, and `WHY_NO_TABLE` is what tells THEM what to do. Collapsing
    both into `why` is the exact wrong-refusal `WHY_NO_TABLE` exists to fix,
    reintroduced one call further out -- which is what `/lab/reset` did by
    passing its own string here before this branch existed to catch it.

    A DM IS UNAFFECTED, and so is the open deployment.
    """
    from backend.campaign import roles

    who = auth.reader_of(http)
    if not campaign:
        if not auth.gated():
            return
        with read_only_session() as session:
            if roles.runs_a_table(session, reader=who):
                return
            detail = why if roles.tables_for(session, reader=who) else WHY_NO_TABLE
        raise HTTPException(status_code=403, detail=detail)
    with read_only_session() as session:
        if player.audience(session, slug=campaign, reader=who) != player.DM:
            raise HTTPException(status_code=403, detail=why)


@router.post("/plan-cluster")
def plan_cluster_route(http: Request, request: ClusterRequest) -> dict:
    """What storing this WOULD do. Writes nothing.

    The card calls this on every edit -- a rename, a rejection, a collision
    resolved -- which is why `plan_cluster` is pure and why this reads rather
    than writes. It is the dry run, and `/store-cluster` is the apply.

    `may_touch`, NOT `guard`: the same ownership rule, minus the auto-claim a
    dry run must never make.
    """
    may_touch(http, request.campaign)
    return _plan_for(request).as_dict()


@router.post("/store-cluster")
def store_cluster(http: Request, request: ClusterRequest) -> dict:
    """Write an approved cluster. One transaction, or nothing."""
    guard(http, request.campaign)
    plan = _plan_for(request)
    if not plan.storable:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    f"{len(plan.collisions)} name(s) already exist in this "
                    "campaign's book. Choose what each one means before storing."
                ),
                "collisions": plan.as_dict()["collisions"],
            },
        )

    _resolved, bad = homebrew.cited_sections(
        [*request.from_canon, *request.from_yours], request.sources
    )
    if bad:
        raise HTTPException(
            status_code=400,
            detail=f"{len(bad)} citation(s) point at nothing that was shown: {bad[:3]}",
        )
    if request.anchor:
        with read_only_session() as session:
            found = session.run(
                "MATCH (s:Section {id:$id, plane:'canon'}) RETURN count(s) AS c",
                {"id": request.anchor},
            ).single()["c"]
        if not found:
            raise HTTPException(
                status_code=400, detail=f"anchor {request.anchor!r} is not a canon section"
            )

    try:
        with neo4j_session() as session:
            return session.execute_write(
                lambda tx: homebrew.write_cluster(
                    tx,
                    plan=plan,
                    kind=request.kind,
                    title=request.title,
                    body=request.body,
                    generated_body=request.generated_body or request.body,
                    from_canon=request.from_canon,
                    from_yours=request.from_yours,
                    invented=request.invented,
                    from_context=request.from_context,
                    sources=request.sources,
                    manifest={"elements": request.elements, "edges": request.edges},
                    anchor=request.anchor,
                    model=request.model,
                )
            )
    except homebrew.AlreadyStored as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except store.ChainCorrupted as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("storing a cluster failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.delete("/store-cluster")
def delete_cluster_route(
    http: Request, campaign: str, entity_id: str, cascade: bool = False
) -> dict:
    """Remove a cluster, refusing by default while its elements would orphan."""
    guard(http, campaign)
    try:
        with neo4j_session() as session:
            return session.execute_write(
                lambda tx: homebrew.delete_cluster(
                    tx, slug=campaign, entity_id=entity_id, cascade=cascade
                )
            )
    except homebrew.ClusterHasElements as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": str(exc), "elements": list(exc.members)},
        ) from exc


@router.post("/store")
def store_generation(http: Request, request: StoreRequest) -> dict:
    """Write an approved generation. One transaction, or nothing."""
    guard(http, request.campaign)
    if not request.from_canon and not request.invented:
        raise HTTPException(
            status_code=400,
            detail=(
                "a generation with neither a canon list nor an invented list has "
                "no provenance at all; nothing was stored"
            ),
        )

    with read_only_session() as session:
        known = {c.slug for c in store.read_campaigns(session)}
        if request.campaign not in known:
            raise HTTPException(status_code=404, detail=f"no campaign {request.campaign!r}")
        if request.anchor:
            found = session.run(
                "MATCH (s:Section {id:$id, plane:'canon'}) RETURN count(s) AS c",
                {"id": request.anchor},
            ).single()["c"]
            if not found:
                raise HTTPException(
                    status_code=400,
                    detail=f"anchor {request.anchor!r} is not a canon section",
                )

    _resolved, bad = homebrew.cited_sections(
        [*request.from_canon, *request.from_yours], request.sources
    )
    if bad:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{len(bad)} citation(s) point at nothing that was shown: {bad[:3]}. "
                "A citation that resolves to no passage is a number, not a pointer."
            ),
        )

    try:
        with neo4j_session() as session:
            stored = session.execute_write(
                lambda tx: homebrew.write(
                    tx,
                    slug=request.campaign,
                    kind=request.kind,
                    title=request.title,
                    body=request.body,
                    generated_body=request.generated_body or request.body,
                    from_canon=request.from_canon,
                    from_yours=request.from_yours,
                    invented=request.invented,
                    from_context=request.from_context,
                    sources=request.sources,
                    anchor=request.anchor,
                    model=request.model,
                )
            )
    except homebrew.AlreadyStored as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except store.ChainCorrupted as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - surfaced, not swallowed
        logger.exception("storing homebrew failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return stored.as_dict()


@router.delete("/store")
def delete_generation(http: Request, campaign: str, entity_id: str) -> dict:
    """Remove a stored generation, splicing the running order shut."""
    guard(http, campaign)
    with neo4j_session() as session:
        return session.execute_write(
            lambda tx: homebrew.delete(tx, slug=campaign, entity_id=entity_id)
        )


class ExpandRequest(StoreRequest):
    """Prose for something the campaign already holds.

    `title` is ignored -- the entity's own name is authoritative, and letting a
    payload rename a thing while describing it is how two names for one node
    start.
    """

    entity_id: str

    @field_validator("kind")
    @classmethod
    def _askable(cls, value: str) -> str:
        # OVERRIDES the parent's validator by carrying the SAME NAME. Pydantic
        # collects validators across the MRO, so a differently named one here
        # would run BESIDE the parent's rather than instead of it -- and the
        # narrower rule would still reject a location.
        #
        # Wider than `StoreRequest`, deliberately. `KINDS` is what a DM may ask
        # for cold; a cluster also mints locations, items and lore, and every
        # one of those is a thing to flesh out. `SHAPES` is exactly the set the
        # generator has a prompt for.
        if value not in SHAPES:
            raise ValueError(
                f"unknown kind {value!r}; expected one of {sorted(SHAPES)}"
            )
        return value


@router.get("/elements")
def elements(http: Request, campaign: str, unwritten: bool = False) -> dict:
    """What this campaign has made, and which of it is still a stub.

    THE FRESH-SESSION ENTRY POINT. A conversation started tomorrow holds no
    subgraph and no history; this is how a DM finds what they built and picks
    something up. `unwritten` narrows it to the things with no prose of their
    own, which is the useful question after a cluster lands: a scene mints four
    stubs and the DM flesh them out one at a time over several sittings.

    EXCLUDES `:PC`. A character carries `plane:'campaign'` and `campaign`
    like everything else this endpoint lists, but a player's character is
    somebody's character, not unwritten campaign material the DM owes the
    table -- it would otherwise appear here, forever `unwritten`, since
    nobody writes a Section for their own PC.
    """
    # THE DM'S, for the same reason: it names every NPC, place and quest this
    # table has invented, including the ones nobody has met.
    dm_only(http, campaign,
            "that list names everyone your DM has written, including people "
            "you have not met.")
    with read_only_session() as session:
        rows = [
            dict(r)
            for r in session.run(
                """
                MATCH (e:Entity {plane:'campaign', campaign:$c})
                WHERE NOT e:PC
                OPTIONAL MATCH (s:Section {expands:e.id})
                OPTIONAL MATCH (root:Section {id:e.cluster})
                RETURN e.id AS entity_id, e.name AS name, e.kind AS kind,
                       e.role AS role, root.heading AS introduced_in,
                       s.id AS own_section
                ORDER BY e.name
                """,
                {"c": campaign},
            )
        ]
    if unwritten:
        rows = [r for r in rows if not r["own_section"]]
    return {
        "campaign": campaign,
        "elements": rows,
        "unwritten": sum(1 for r in rows if not r["own_section"]),
    }


class DraftRequest(BaseModel):
    campaign: str
    entity_id: str
    model: str = ""
    #: Anything the DM wants respected that is in no book -- what happened at
    #: the table since this thing was minted.
    note: str = ""


@router.get("/section")
def read_section(http: Request, section_id: str,
                 campaign: str | None = None) -> dict:
    """The prose of one section, canon or campaign, for a person to read.

    THE THING A DM DOES AT A TABLE. The running order listed 547 headings and
    clicking one did nothing; the material panel listed a cast and clicking one
    did nothing. So "show me the scene I wrote" meant asking the chat and
    hoping retrieval surfaced it -- for prose sitting one query away.

    A CAMPAIGN SECTION IS ONLY READABLE FROM ITS OWN CAMPAIGN. Canon is
    readable by anyone: it is the book. The `campaign` argument is the caller
    saying which table it is at, and a campaign section belonging to another
    one is not found rather than refused -- from this endpoint's side there is
    nothing there.
    """
    # GATED, for the reason `/entity` is: a player's token reaches this
    # endpoint whether or not a screen ever calls it.
    dm_query = """
            MATCH (s:Section {id:$id})
            WHERE s.plane = 'canon' OR s.campaign = $campaign
            OPTIONAL MATCH (c:Chapter)-[:HAS_SECTION]->(s)
            OPTIONAL MATCH (s)-[:DERIVED_FROM]->(cited:Section)
            // WHAT THIS SECTION IS ABOUT, so a reader can tell the subject
            // apart from the company it keeps. Captain Saltmarrow's own write-
            // up listed her under "Connected", so her name appeared three
            // times on one screen -- as the heading, underlined in her own
            // prose, and again as something she is connected to.
            OPTIONAL MATCH (s)-[:DESCRIBES]->(subject:Entity)
            OPTIONAL MATCH (m:Mention)-[:IN_SECTION]->(s)
            OPTIONAL MATCH (m)-[:REFERS_TO]->(named:Entity)
            OPTIONAL MATCH (named)-[edge]->(far:Entity)
            // BOTH ENDS HAVE TO BE IN THIS SECTION. Reading `The Corsair
            // Ambush`, "Connected" listed `Revel's End contains Stables` and
            // two more of the same -- true of Revel's End, which the prose
            // mentions in passing, and nothing to do with the scene. One end
            // here is a second-order fact about somewhere else; both ends here
            // is a fact about what is happening in this section.
            WHERE (far.plane = 'canon' OR far.campaign = $campaign)
              AND (far)<-[:REFERS_TO]-(:Mention)-[:IN_SECTION]->(s)
              // A REJECTED GUESS IS GONE, not dimmed. The DM has read it and
              // said no; showing it faintly is showing it.
              AND coalesce(edge.status,'') <> 'rejected'
            RETURN s.id AS section_id, s.heading AS heading, s.text AS text,
                   subject.id AS describes,
                   s.plane AS plane, s.kind AS kind, s.invented AS invented,
                   s.from_canon AS from_canon, s.from_yours AS from_yours,
                   s.from_context AS from_context,
                   s.edited AS edited, c.slug AS chapter,
                   collect(DISTINCT cited.heading) AS cites,
                   // THE NAMES THIS PROSE ACTUALLY USES, from the mention
                   // triangle rather than from matching strings in the reader.
                   // The graph is the authority on which entity a word refers
                   // to; a client scanning for names of its own would disagree
                   // with retrieval the first time two things shared one.
                   //
                   // `display_name` OR `surface`: canon mentions carry the
                   // first, homebrew writers the second. One fact under two
                   // property names, which is worth knowing and not worth a
                   // migration in the middle of a feature.
                   collect(DISTINCT {
                     entity_id: named.id, name: named.name, kind: named.kind,
                     plane: named.plane,
                     surface: coalesce(m.display_name, m.surface, named.name)
                   }) AS mentions,
                   // ONE HOP OUT, for reference while reading. Everything this
                   // section names is already underlined in the prose; this is
                   // what those things are CONNECTED to, which the prose does
                   // not say and the graph does. A DM reading a scene wants
                   // "what else is this touching" without leaving it.
                   collect(DISTINCT {
                     from: named.name, from_id: named.id,
                     rel: type(edge), to: far.name,
                     to_id: far.id, plane: far.plane, status: edge.status
                   }) AS connections
            """
    with read_only_session() as session:
        row = player.section_for(
            session, slug=campaign or "", reader=auth.reader_of(http),
            section_id=section_id, dm_query=dm_query,
            dm_params={"id": section_id, "campaign": campaign})
    if row is None:
        raise HTTPException(status_code=404, detail=f"no section {section_id!r} here")

    found = dict(row)
    for field in ("invented", "from_canon", "from_yours", "from_context"):
        raw = found.get(field)
        # Stored as JSON on the node; a reader wants the list, and a canon
        # section has none of these at all.
        found[field] = json.loads(raw) if raw else []
    found["cites"] = [c for c in found["cites"] if c]
    found["mentions"] = [m for m in found["mentions"] if m.get("entity_id")]
    found["connections"] = [
        c for c in found["connections"] if c.get("rel") and c.get("to")
    ]
    return found


@router.post("/draft-expansion")
async def draft_expansion(http: Request, request: DraftRequest) -> dict:
    """Write a draft for something the campaign already holds. Stores nothing.

    THE ELEMENT'S OWN RECORD IS THE CONTEXT. A stub knows its kind, its role
    and the scene that introduced it, and handing that to the generator is the
    difference between "write me an NPC" and "write me THIS NPC" -- which is
    the whole reason the record is stored rather than left in the prose.

    A separate endpoint from `/lab/generate` because the two differ in what
    they may produce: that one mints, this one describes something that
    already exists, and a card that confused them would offer Store on a path
    that raises `AlreadyStored`.

    GATED LIKE ANY OTHER SPEND, WITHOUT THE CLAIM. This calls the model on
    the DM's key about a specific entity by id -- a player who knows or
    guesses an id could make the table's own book narrate anything
    unrevealed, on someone else's bill. `may_touch`, NOT `guard`: this
    route's own docstring says it "stores nothing", and `guard`'s auto-claim
    is exactly the thing `may_touch` was built to withhold from a route
    shaped like that -- `/plan-cluster` makes the same argument for the same
    reason. Handing `guard` to a read-shaped route would let a player become
    the owner of an unclaimed slug by drafting against it once.
    """
    may_touch(http, request.campaign)
    from backend.agents import canon_context, generator
    from backend.canon.retrieval import CanonRetriever
    from backend.core.config import settings

    with read_only_session() as session:
        row = session.run(
            """
            MATCH (e:Entity {plane:'campaign', id:$id, campaign:$c})
            OPTIONAL MATCH (root:Section {id:e.cluster})
            OPTIONAL MATCH (own:Section {expands:e.id})
            RETURN e.name AS name, e.kind AS kind, e.role AS role,
                   root.heading AS introduced_in, root.text AS scene,
                   own.id AS own_section
            """,
            {"id": request.entity_id, "c": request.campaign},
        ).single()
        if row is None:
            raise HTTPException(status_code=404, detail=f"no {request.entity_id!r} here")
        element = dict(row)
        found = {c.slug: c for c in store.read_campaigns(session)}
        campaign = found.get(request.campaign)

    if element["own_section"]:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{element['name']} already has a write-up. Delete it first if "
                "you want a new one."
            ),
        )

    book = (campaign.books[0] if campaign and campaign.books else "cos")
    retriever = CanonRetriever(book=book, campaign=request.campaign)
    retrieval = retriever.retrieve(element["name"])

    told = [f"{element['name']} is {element['role'] or 'something this table made'}"]
    if element["introduced_in"]:
        told.append(f"introduced in {element['introduced_in']}")
    if element["scene"]:
        told.append(f"which reads: {element['scene'][:400]}")
    if request.note.strip():
        told.append(request.note.strip())

    model = request.model or settings.openai_model
    drafted = await generator.generate(
        _client(),
        kind=element["kind"] or "lore",
        subject=element["name"],
        retrieval=retrieval,
        depth=canon_context.Depth(),
        model=model,
        context=generator.GenerationContext(
            entities=(element["name"],), note=". ".join(told) + "."
        ),
    )
    # THE SAME REFINEMENT THE CHAT CARD GETS. This kept only the deterministic
    # answer, so an expansion drafted here was filed by a worse rule than the
    # identical thing drafted in conversation.
    anchor, chapters = canon_context.suggest_anchor(retrieval)
    try:
        anchor = await canon_context.place_it(
            _client(), subject=element["name"],
            body=str(drafted.as_dict().get("body") or ""),
            shown=canon_context.sources(retrieval), model=model,
        ) or anchor
    except Exception:  # noqa: BLE001 -- a better anchor is not worth a 500
        logger.exception("could not place the expansion in the running order")
    return drafted.as_dict() | {
        "model": model,
        # The card routes Store to `/expand` on seeing this, so a draft about
        # an existing thing can never take the minting path.
        "expands": request.entity_id,
        "anchor": anchor,
        "relevant_chapters": list(chapters),
    }


def _client():
    from openai import AsyncOpenAI

    from backend.core.config import settings

    return AsyncOpenAI(api_key=settings.openai_api_key)


@router.post("/expand")
def expand_element(http: Request, request: ExpandRequest) -> dict:
    """Write prose for an existing element. Creates no entity."""
    guard(http, request.campaign)
    _resolved, bad = homebrew.cited_sections(
        [*request.from_canon, *request.from_yours], request.sources
    )
    if bad:
        raise HTTPException(
            status_code=400,
            detail=f"{len(bad)} citation(s) point at nothing that was shown: {bad[:3]}",
        )
    try:
        with neo4j_session() as session:
            stored = session.execute_write(
                lambda tx: homebrew.expand(
                    tx,
                    slug=request.campaign,
                    entity_id=request.entity_id,
                    body=request.body,
                    generated_body=request.generated_body or request.body,
                    from_canon=request.from_canon,
                    from_yours=request.from_yours,
                    invented=request.invented,
                    from_context=request.from_context,
                    sources=request.sources,
                    anchor=request.anchor,
                    model=request.model,
                )
            )
    except homebrew.NotStored as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except homebrew.AlreadyExpanded as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return stored.as_dict()


@router.get("/entity")
def read_entity(http: Request, entity_id: str,
                campaign: str | None = None) -> dict:
    """What the graph holds about one thing, for a reader who clicked its name.

    BOTH PLANES, because a DM reading their own scene clicks straight through
    to `Jolly Pelican`, which is the book's. Scoped the same way `/section` is:
    canon is open, campaign material only to the campaign that owns it.

    WHERE ELSE IT IS NAMED is the useful half of this. A name in isolation is a
    dictionary entry; the list of scenes and sections that mention it is what
    lets a DM follow a thread — and it is the same triangle the highlight was
    drawn from, so the two cannot disagree.
    """
    # THE VISIBILITY CHOKE POINT, and the reason this route takes a request
    # at all. A player holds a token that reaches every endpoint here, so
    # gating only the product's screens would gate nothing -- `curl` is not a
    # threat model, it is Tuesday. `player/reader.py` runs the DM's query for a
    # DM and a DIFFERENT query for a player, one anchored on the reveal.
    dm_query = """
            MATCH (e:Entity {id:$id})
            WHERE e.plane = 'canon' OR e.campaign = $campaign
            OPTIONAL MATCH (own:Section {expands:e.id})
            OPTIONAL MATCH (e)<-[:REFERS_TO]-(m:Mention)-[:IN_SECTION]->(sec:Section)
            WHERE sec.plane = 'canon' OR sec.campaign = $campaign
            RETURN e.id AS entity_id, e.name AS name, e.kind AS kind,
                   e.plane AS plane, e.role AS role, e.invented AS invented,
                   labels(e) AS labels, own.id AS own_section,
                   e.named_by_book AS named_by_book,
                   collect(DISTINCT {
                     section_id: sec.id, heading: sec.heading, plane: sec.plane,
                     // The TEXT and the offsets, so the card can quote what
                     // each place actually says rather than only naming it.
                     text: sec.text, offsets: m.offsets
                   }) AS named_in,
                   // WHAT IT IS CONNECTED TO, for the profile's rail. The card
                   // never needed these -- it answers "who is this again" -- but
                   // a profile is where a DM grooms an entity's relationships,
                   // and forty edges scattered across the sections that mention
                   // it is not somewhere anyone can groom.
                   //
                   // `status` TRAVELS. A guessed edge renders dim and says so;
                   // laundering one into a tidy strip would make the profile the
                   // one screen that presents an extractor's guess as a fact.
                   [(e)-[r]->(far:Entity)
                     WHERE NOT type(r) IN $plumbing
                       AND (far.plane = 'canon' OR far.campaign = $campaign)
                     | {dir: 'out', rel: type(r), status: r.status,
                        other: far.name, other_id: far.id,
                        other_labels: labels(far), other_plane: far.plane}]
                   +
                   [(e)<-[r]-(near:Entity)
                     WHERE NOT type(r) IN $plumbing
                       AND (near.plane = 'canon' OR near.campaign = $campaign)
                     | {dir: 'in', rel: type(r), status: r.status,
                        other: near.name, other_id: near.id,
                        other_labels: labels(near), other_plane: near.plane}]
                   AS connections
            """
    dm_params = {
        "id": entity_id, "campaign": campaign,
        # The mention triangle and its kin join the graph; they assert
        # nothing about the world and are not connections a DM curates.
        "plumbing": ["REFERS_TO", "IN_SECTION", "ALIAS_OF",
                     "CO_OCCURS_WITH", "USES_ALIAS", "DESCRIBES",
                     "HAS_SECTION", "HAS_CHAPTER", "NEXT", "REVEALED"],
    }
    with read_only_session() as session:
        row = player.entity_for(
            session, slug=campaign or "", reader=auth.reader_of(http),
            entity_id=entity_id, dm_query=dm_query, dm_params=dm_params)
    if row is None:
        raise HTTPException(status_code=404, detail=f"no entity {entity_id!r} here")
    # SHAPED IN `campaign/reader.py`, not here. These rules decide what a DM
    # is told the book says, and inside a route the only way to exercise one
    # was over HTTP against a live graph.
    return reader.entity_card(row)


class RoleRequest(BaseModel):
    campaign: str
    entity_id: str
    role: str


@router.post("/role")
def set_role(http: Request, request: RoleRequest) -> dict:
    """Change the one line a stub is made of."""
    guard(http, request.campaign)
    with neo4j_session() as session:
        try:
            return session.execute_write(
                lambda tx: homebrew.rename_role(
                    tx,
                    slug=request.campaign,
                    entity_id=request.entity_id,
                    role=request.role,
                )
            )
        except homebrew.NotStored as refused:
            raise HTTPException(status_code=404, detail=str(refused)) from refused


#: Words a naming pass may add without having invented anything: the glue a
#: substitution needs. Everything else it adds is new content in the DM's
#: prose, which is the one thing this pass is not for.
class RejectRequest(BaseModel):
    campaign: str
    source: str
    rel_type: str
    target: str


@router.post("/reject-edge")
def reject_edge(http: Request, request: RejectRequest) -> dict:
    """Say no to a guess, so it stays said.

    THE VERDICT THAT WAS MISSING. Accepting a proposed edge promotes it;
    deleting one only removes it until the next read-back proposes it again.
    2,145 proposed edges stood against 593 accepted and 7 authored with one
    exit between them, and a DM who threw a guess out watched it return.
    """
    guard(http, request.campaign)
    with neo4j_session() as session:
        return session.execute_write(
            lambda tx: homebrew.reject_edge(
                tx, slug=request.campaign, source=request.source,
                rel_type=request.rel_type, target=request.target,
            )
        )


class DeriveRequest(BaseModel):
    campaign: str
    section_id: str
    model: str | None = None


@router.post("/derive-edges")
async def derive_edges(http: Request, request: DeriveRequest) -> dict:
    """Read a stored section back and propose the relationships in it.

    RUN AFTER A WRITE OR AN EDIT, not inside one. It is a model call and a real
    cost, and holding a Neo4j transaction open across one would be trading a
    lock for a network round trip.

    IT ASKS ONLY ABOUT RELATIONSHIPS, and only between names the mention scan
    already resolved. `annotate` -- the second pass a cluster gets -- was the
    obvious thing to reuse and was tried first, but it is element-first: it
    reads prose looking for things to MINT, and edges are what falls out
    afterwards. Pointed at a section whose things already exist, it proposed
    nothing and dropped what it did find as an unoffered element kind. The
    measured lesson behind it still holds -- declaring edges WHILE writing put
    37-51% of them outside the type table, and reading finished prose brought
    it to 27% -- so this reads finished prose too. It just asks the narrower
    question, and one section went from 3 proposals to 7.

    What it writes is `proposed`. The DM asserting a relationship and a model
    guessing one from their sentences are different claims, and the second gets
    dimmed and labelled rather than mixed in with the first.
    """
    guard(http, request.campaign)
    from openai import AsyncOpenAI

    from backend.agents import generator
    from backend.campaign.homebrew import SCANNED
    from backend.graph.schema import IN_SECTION, REFERS_TO

    with read_only_session() as session:
        row = session.run(
            "MATCH (s:Section {id:$id, plane:'campaign', campaign:$c}) "
            "RETURN s.text AS text",
            {"id": request.section_id, "c": request.campaign},
        ).single()
        if row is None:
            raise HTTPException(404, f"no section {request.section_id!r} here")
        body = row["text"] or ""
        # THE NAMES THE SCAN ALREADY FOUND, handed over rather than
        # rediscovered. They are the closed set the answer may use, which is
        # both what makes the question narrow enough to answer well and what
        # makes an out-of-scope edge impossible rather than merely dropped.
        #
        # SCANNED ONLY, matching what `derive_edges` will accept back. A
        # declared mention says the manifest contains something; it does not
        # say the prose names it, and a name the passage never uses is one the
        # model can only relate by guessing.
        names = tuple(
            r["name"]
            for r in session.run(
                f"""
                MATCH (m:Mention)-[:{IN_SECTION}]->(:Section {{id:$s}})
                WHERE m.{SCANNED} = true
                MATCH (m)-[:{REFERS_TO}]->(e:Entity)
                RETURN DISTINCT e.name AS name ORDER BY e.name
                """,
                {"s": request.section_id},
            )
        )
    if not body.strip():
        return {"written": 0, "dropped": {}, "note": "nothing written yet to read"}

    model = request.model or settings.openai_model
    # `read_back` refuses fewer than two names itself, so there is no guard
    # here to fall out of step with it.
    edges, error = await generator.read_back(
        AsyncOpenAI(api_key=settings.openai_api_key),
        body=body,
        names=names,
        model=model,
    )
    if error:
        raise HTTPException(502, f"could not read it back: {error}")

    with neo4j_session() as session:
        return session.execute_write(
            lambda tx: homebrew.derive_edges(
                tx, slug=request.campaign, section_id=request.section_id, edges=edges
            )
        )



class NestRequest(BaseModel):
    campaign: str
    section_id: str
    #: What it now sits inside. Empty puts it at the top level.
    parent: str = ""


@router.post("/nest")
def nest(http: Request, request: NestRequest) -> dict:
    """Put a section INSIDE another, or take it out of one.

    SEQUENCE IS NOT TOUCHED. `/move` reorders; this re-parents; and a story has
    both axes. Conflating them is what made "The Sea Battle Encounter" -- a
    fight during The Sea Battle -- placeable only as its sibling, landing
    before the scene it happens inside.

    CHECKED AGAINST THE ONTOLOGY, and refused in a sentence rather than a code:
    this reaches a person, and "an encounter goes inside a scene, not inside an
    encounter" is the whole explanation.
    """
    guard(http, request.campaign)
    with neo4j_session() as session:
        rows = {
            dict(r)["id"]: dict(r)
            for r in session.run(
                "MATCH (s:Section) WHERE s.id IN $ids "
                "RETURN s.id AS id, s.kind AS kind, s.depth AS depth, "
                "s.plane AS plane",
                {"ids": [request.section_id, request.parent] if request.parent
                        else [request.section_id]},
            )
        }
        child = rows.get(request.section_id)
        if child is None:
            raise HTTPException(404, f"no section {request.section_id!r}")
        if request.parent:
            parent = rows.get(request.parent)
            if parent is None:
                raise HTTPException(404, f"no section {request.parent!r}")
            refusal = ontology.refuse(
                ontology.level_of(parent["kind"] or "", parent["depth"]),
                ontology.level_of(child["kind"] or "", child["depth"]),
            )
            if refusal:
                raise HTTPException(422, refusal)
        try:
            return session.execute_write(
                lambda tx: store.set_parent(
                    tx, request.campaign, request.section_id, request.parent
                )
            )
        except ValueError as refused:
            raise HTTPException(404, str(refused)) from refused


class RescanRequest(BaseModel):
    campaign: str


@router.post("/rescan")
def rescan_campaign(http: Request, request: RescanRequest) -> dict:
    """Read every stored section's prose again, for this campaign.

    NEW WRITES AND EDITS SCAN THEMSELVES, so this is for what predates that --
    and for the day a name is added to a book's `global_names` and becomes
    scannable outside its own chapter, which is not a campaign event at all.
    Both cases are "the graph could see more of this prose than it does", and
    neither announces itself.

    Idempotent by construction: `rescan` reconciles rather than appends, so
    running it twice is running it once.
    """
    guard(http, request.campaign)
    with neo4j_session() as session:
        sections = [
            r["id"]
            for r in session.run(
                "MATCH (:Campaign {slug:$c})-[:HAS_SECTION]->(s:Section) "
                "RETURN s.id AS id ORDER BY s.id",
                {"c": request.campaign},
            )
        ]
        totals = {"sections": len(sections), "scanned": 0, "dropped": 0}
        for section_id in sections:
            result = session.execute_write(
                lambda tx, s=section_id: homebrew.rescan(
                    tx, slug=request.campaign, section_id=s
                )
            )
            totals["scanned"] += result["scanned"]
            totals["dropped"] += result["dropped"]
    return totals


class EditRequest(BaseModel):
    campaign: str
    section_id: str
    body: str


@router.post("/edit")
def edit_section(http: Request, request: EditRequest) -> dict:
    """Rewrite the prose of something this campaign already stored.

    Refuses anything that is not this campaign's, which includes the book.
    404 rather than 403: whether an id exists elsewhere is not this caller's
    business.
    """
    guard(http, request.campaign)
    with neo4j_session() as session:
        try:
            return session.execute_write(
                lambda tx: homebrew.edit(
                    tx,
                    slug=request.campaign,
                    section_id=request.section_id,
                    body=request.body,
                )
            )
        except homebrew.NotEditable as refused:
            raise HTTPException(status_code=404, detail=str(refused)) from refused


@router.post("/skip")
def skip(http: Request, request: OrderRequest) -> dict:
    """Cut a section from the running order, RECORDING that it was cut."""
    guard(http, request.campaign)
    with neo4j_session() as session:
        def run(tx):
            links, start = store.read_chain(tx, request.campaign)
            in_chain = frozenset(walk(links, start, bound=len(links) + 2).order)
            if request.section_id not in in_chain:
                return {"changed": 0, "noop": "already out of the running order"}
            plan = remove_plan(links, start, request.section_id)
            result = store.apply_rewire(
                tx, request.campaign, plan, in_chain - {request.section_id}
            )
            store.mark_skipped(tx, request.campaign, request.section_id)
            return result

        return session.execute_write(run)


@router.post("/unskip")
def unskip(http: Request, request: OrderRequest) -> dict:
    """Put a cut section back at its BOOK position, not at the end.

    The same rule reconciliation uses, deliberately: a section the DM has
    expressed no opinion about where to put goes where the book puts it.
    """
    guard(http, request.campaign)
    with read_only_session() as session:
        found = {c.slug: c for c in store.read_campaigns(session)}
        campaign = found.get(request.campaign)
        spine = (
            [s for b in campaign.books for s in store.spine_order(session, b)]
            if campaign
            else []
        )

    with neo4j_session() as session:
        def run(tx):
            links, start = store.read_chain(tx, request.campaign)
            in_chain = frozenset(walk(links, start, bound=len(links) + 2).order)
            after = position_for(spine, in_chain, request.section_id)
            from backend.campaign.chain import insert_plan

            plan = insert_plan(links, start, request.section_id, after)
            result = store.apply_rewire(
                tx, request.campaign, plan, in_chain | {request.section_id}
            )
            store.clear_skipped(tx, request.campaign, request.section_id)
            return result

        return session.execute_write(run)


@router.post("/move")
def move(http: Request, request: OrderRequest) -> dict:
    """Put a section somewhere else in the running order."""
    guard(http, request.campaign)
    with neo4j_session() as session:
        def run(tx):
            links, start = store.read_chain(tx, request.campaign)
            in_chain = frozenset(walk(links, start, bound=len(links) + 2).order)
            plan = move_plan(links, start, request.section_id, request.after)
            if plan.noop:
                return {"changed": 0, "noop": plan.noop}
            return store.apply_rewire(tx, request.campaign, plan, in_chain)

        try:
            return session.execute_write(run)
        except store.ChainCorrupted as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

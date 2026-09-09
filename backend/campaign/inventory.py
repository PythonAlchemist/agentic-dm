"""Who is carrying what, and who was carrying it before.

AN EDGE, NOT A LIST ON A CHARACTER. "The party's inventory" is the obvious
shape and the wrong one: an item moves -- the Sunsword is Ismark's, then the
party's, then dropped in the crypt -- and a list on a holder makes every move
two writes that can half-fail, leaving an item in two inventories or none. As
an edge it is one relationship whose ends ARE the answer.

TIME IS TWO PROPERTIES, NOT TWO GRAPHS. `since_session` and `until_session`
turn the current holding into a query -- `until_session IS NULL` -- and keep
every previous one where a DM can read it. "Who had the Sunsword in session
three" is then a question the graph can answer, which is precisely why sessions
had to exist as nodes before this could be built.

CLOSING IS PART OF HANDING OVER, IN ONE TRANSACTION. An item with two open
holders is not a state a DM can see and fix; the graph would just answer
"who has it" twice. So `give` closes whatever was open before it opens the
new one, and the eleventh invariant catches any that a hand-written Cypher
leaves behind.

THE PARTY IS AN ENTITY. `hb:<slug>:the-party`, a `:FACTION` in the campaign
plane, minted the first time something is given to it. That is what makes
"the party has it" the same shape as "Ismark has it" rather than a special
case every read has to know about -- and it means the party can be pinned on
a map, portrayed, and mentioned like anything else.

CANON IS NOT TOUCHED. The Sunsword is the book's; who is carrying it is this
table's. The edge carries the campaign, points AT the canon node, and changes
nothing on it -- the same ruling `assets.portray` makes about a portrait.
"""

from __future__ import annotations

PARTY = "the-party"


def party_id(slug: str) -> str:
    return f"hb:{slug}:{PARTY}"


#: A campaign entity is a campaign entity by its `plane` and `campaign`
#: properties, not by an edge to the `:Campaign` -- that is how every other
#: element in `homebrew.py` is written, and a second convention here would be
#: a second thing `delete_campaign` has to know about.
ENSURE_PARTY = """
MATCH (c:Campaign {slug:$slug})
MERGE (p:Entity {id:$id})
ON CREATE SET p:FACTION, p.name = 'The party', p.plane = 'campaign',
              p.campaign = $slug, p.status = 'authored',
              p.kind = 'faction'
RETURN p.id AS id, p.name AS name
"""

#: Close whatever is open, then open the new one. Two statements, one
#: transaction, because between them the item has no holder and a reader
#: arriving there would be told nobody has it.
#:
#: `coalesce($at, '')` IS LOad-BEARING. In Cypher, setting a property to NULL
#: REMOVES it, so closing an undated holding with a NULL stamp left
#: `until_session IS NULL` true and closed nothing at all -- the item stayed
#: open under both holders, and the graph answered "who has it" twice. An empty
#: string is the honest record: this holding ended, and nobody knows when.
CLOSE = """
MATCH (:Entity)-[h:HOLDS {campaign:$slug}]->(:Entity {id:$item})
WHERE h.until_session IS NULL
SET h.until_session = coalesce($at, '')
RETURN count(h) AS n
"""

OPEN = """
MATCH (holder:Entity {id:$holder}), (item:Entity {id:$item})
CREATE (holder)-[h:HOLDS {campaign:$slug, since_session:$at,
                          note:$note}]->(item)
RETURN holder.name AS holder, item.name AS item, h.since_session AS since
"""

#: THE SAME CREATE, BUT THE ANSWER PRINTS UNDER THE NAME THE TABLE LEARNED IT
#: BY -- the same coalesce PARTY_LEDGER makes on `g.as_name`. `POST
#: /inventory/give` hands this row straight back as its response body, and
#: `_may_move` admits a seated player moving the party's own item, so `OPEN`'s
#: true names were the last channel PARTY_LEDGER's fix left open: the same
#: leak closed on the read side, surviving on the write side. This is a
#: second query for that path, not a replacement -- the DM's own call still
#: wants `OPEN`'s true names, because an alias is something the DM chose to
#: show the table, never something hidden from the DM.
OPEN_PLAYER = """
MATCH (c:Campaign {slug:$slug})
MATCH (holder:Entity {id:$holder}), (item:Entity {id:$item})
CREATE (holder)-[h:HOLDS {campaign:$slug, since_session:$at,
                          note:$note}]->(item)
WITH c, holder, item, h
OPTIONAL MATCH (c)-[gh:REVEALED]->(holder)
OPTIONAL MATCH (c)-[gi:REVEALED]->(item)
WITH h,
     CASE WHEN coalesce(gh.as_name, '') <> '' THEN gh.as_name
          ELSE holder.name END AS holder_name,
     CASE WHEN coalesce(gi.as_name, '') <> '' THEN gi.as_name
          ELSE item.name END AS item_name
RETURN holder_name AS holder, item_name AS item, h.since_session AS since
"""

#: What a holder is carrying now. `until_session IS NULL` IS the word "now",
#: and putting it in the pattern rather than in a caller's filter is what makes
#: a stale holding impossible to read as a current one.
HELD_BY = """
MATCH (holder:Entity {id:$holder})-[h:HOLDS {campaign:$slug}]->(item:Entity)
WHERE h.until_session IS NULL
RETURN item.id AS item_id, item.name AS name, item.plane AS plane,
       [l IN labels(item) WHERE l <> 'Entity'] AS labels,
       h.since_session AS since_session, coalesce(h.note, '') AS note
ORDER BY item.name
"""

#: What the PARTY is holding, for the people holding it.
#:
#: A PLAYER'S INVENTORY IS THE PARTY'S, NOT THE TABLE'S. The full ledger names
#: every holder, so a player reading it would learn that somebody called Strahd
#: is carrying a tome -- an NPC's pockets are the DM's material, and the
#: sentence "party inventory" already says whose this is.
#: THE ITEM PRINTS UNDER THE NAME THE TABLE LEARNED IT BY -- the same ruling
#: CAST_PLAYER makes on `g.as_name`. An item handed to the party under an
#: alias -- or before ever being revealed -- showed its true `item.name`;
#: the grant's `as_name` now wins. An item with no grant has no alias to
#: honour and keeps its name, which is the DM's own act of handing it over.
PARTY_LEDGER = """
MATCH (c:Campaign {slug:$slug})
MATCH (holder:Entity {id:$party})-[h:HOLDS {campaign:$slug}]->(item:Entity)
WHERE h.until_session IS NULL
OPTIONAL MATCH (c)-[gi:REVEALED]->(item)
RETURN holder.id AS holder_id, holder.name AS holder,
       item.id AS item_id,
       CASE WHEN coalesce(gi.as_name, '') <> '' THEN gi.as_name
            ELSE item.name END AS name,
       item.plane AS plane,
       h.since_session AS since_session, coalesce(h.note, '') AS note
ORDER BY name
"""

#: Everything this table is holding, whoever is holding it.
LEDGER = """
MATCH (holder:Entity)-[h:HOLDS {campaign:$slug}]->(item:Entity)
WHERE h.until_session IS NULL
RETURN holder.id AS holder_id, holder.name AS holder,
       item.id AS item_id, item.name AS name, item.plane AS plane,
       h.since_session AS since_session, coalesce(h.note, '') AS note
ORDER BY holder.name, item.name
"""

#: Every hand this item has passed through, oldest first.
PROVENANCE = """
MATCH (holder:Entity)-[h:HOLDS {campaign:$slug}]->(:Entity {id:$item})
RETURN holder.id AS holder_id, holder.name AS holder,
       h.since_session AS since_session, h.until_session AS until_session
ORDER BY h.since_session, holder.name
"""

#: The same `coalesce`, for the same reason: a NULL stamp would un-set the
#: property and leave the holding open.
DROP = """
MATCH (:Entity {id:$holder})-[h:HOLDS {campaign:$slug}]->(:Entity {id:$item})
WHERE h.until_session IS NULL
SET h.until_session = coalesce($at, '')
RETURN count(h) AS n
"""


def ensure_party(tx, *, slug: str) -> dict:
    """The party, minted on demand.

    A `MATCH` ON THE CAMPAIGN, NEVER A `MERGE`, the ruling `ownership.claim`
    and `roles.seat` both make: a typo in a slug must not conjure a table with
    a party standing in it.
    """
    row = tx.run(ENSURE_PARTY, {"slug": slug, "id": party_id(slug)}).single()
    if row is None:
        raise ValueError(f"no table {slug!r} to have a party")
    return dict(row)


def give(tx, *, slug: str, item: str, holder: str, at_session: str = "",
         note: str = "", for_player: bool = False) -> dict:
    """Hand an item to somebody, closing whoever had it.

    `at_session` IS WHEN, AND IT MAY BE EMPTY. A DM recording history from
    memory does not always know which session; an empty stamp records the fact
    without inventing a date, and "who had it in session three" simply does not
    return it rather than returning it wrongly.

    `for_player` PICKS THE RETURN, NOT THE WRITE. The CREATE is identical
    either way; only whether the response prints `OPEN`'s true names or
    `OPEN_PLAYER`'s aliased ones depends on who is asking. A seated player
    moving the table's own item must not be handed a true name back in the
    response body that the read side already withholds from them.
    """
    if holder == party_id(slug):
        ensure_party(tx, slug=slug)
    closed = tx.run(CLOSE, {"slug": slug, "item": item,
                            "at": at_session or None}).single()["n"]
    query = OPEN_PLAYER if for_player else OPEN
    row = tx.run(query, {"slug": slug, "item": item, "holder": holder,
                        "at": at_session or None, "note": note}).single()
    if row is None:
        raise ValueError(f"no holder {holder!r} or item {item!r}")
    return {**dict(row), "took_from": closed}


def drop(tx, *, slug: str, item: str, holder: str, at_session: str = "") -> int:
    """Put it down. The holding closes; it is not deleted.

    A DELETED EDGE WOULD BE A DELETED FACT. That the party carried the Sunsword
    for six sessions is true whether or not they still do, and a graph that
    forgets it cannot answer the only interesting question about an item.
    """
    return tx.run(DROP, {"slug": slug, "item": item, "holder": holder,
                         "at": at_session or None}).single()["n"]


def held_by(tx, *, slug: str, holder: str) -> list[dict]:
    return [dict(r) for r in tx.run(HELD_BY, {"slug": slug, "holder": holder})]


def ledger(tx, *, slug: str) -> list[dict]:
    """Everything this table is carrying, by holder. The DM's view."""
    return [dict(r) for r in tx.run(LEDGER, {"slug": slug})]


def party_ledger(tx, *, slug: str) -> list[dict]:
    """What the party is carrying. The players'."""
    return [dict(r) for r in tx.run(PARTY_LEDGER,
                                    {"slug": slug, "party": party_id(slug)})]


def provenance(tx, *, slug: str, item: str) -> list[dict]:
    """Every hand it has passed through. The reason time is a property."""
    return [dict(r) for r in tx.run(PROVENANCE, {"slug": slug, "item": item})]


#: TWO GATES, BECAUSE AN ITEM'S HISTORY HAS TWO SECRETS: which item has a
#: history at all, and whose hands are named in it. Both are checked here, and
#: for a while only the second one was.
#:
#: THE ITEM GATE. A player is told a history only for an item their table has
#: some claim on: one the party holds or has ever held (an open OR a closed
#: `HOLDS` edge from the party -- "we had it once" is exactly the case
#: provenance exists to answer), or one the table has been shown via
#: `REVEALED`. Without this clause the query accepted ANY `$item` and filtered
#: only the holders, so a seated player could name an item the party has never
#: seen -- `SEARCH_PLAYER` returns `e.id` for every revealed entity and every
#: entity in a `reference = true` book, so the ids are obtainable -- and learn
#: that a revealed NPC has been carrying it since session 2. Narrower than
#: handing over the whole ledger, and the same class of leak.
#:
#: THE HOLDER GATE. A holder appears only if it is the party --
#: unconditionally, since the party is never itself a secret -- or the table
#: has been told it exists via `REVEALED`. An NPC who held this before the
#: party did and was never revealed is withheld, so "before this" cannot
#: announce Strahd's custody to a party that has never met him.
#:
#: NOT "THE SAME BOUNDARY `read_inventory` DRAWS", WHICH IS WHAT THIS COMMENT
#: USED TO CLAIM. `read_inventory`'s player branch returns `party_ledger` --
#: rows the party holds NOW, and nothing else. This one deliberately reaches
#: further: a closed party holding, and a revealed item, both have histories a
#: player may read, and neither appears in that ledger. The two answers are
#: related but not equal, and asserting they were equal is what stopped the
#: missing item gate from being noticed.
#:
#: A KNOWN OVER-CUT, RECORDED RATHER THAN FIXED: a PC of this campaign that
#: was never `REVEALED` is withheld here too, treated like any other
#: unrevealed NPC. `read_inventory` sets no precedent either way -- it never
#: surfaces a PC-held row to a player at all, so there is nothing to match --
#: and a PC arguably is not a secret from its own table the way an NPC is.
#: Harmless today because nothing mints a campaign PC, so no real row is
#: over-withheld yet; the next reader who adds one should decide on purpose
#: whether a table's own characters need a grant to appear in their own
#: item's history, rather than inheriting this query's narrower answer by
#: accident. The same reader should note that the item gate above has a PC
#: shaped hole of its own: an item only ever held by this table's PCs is not
#: "party held", so it would fall outside both clauses.
#: THE HOLDER PRINTS UNDER THE NAME THE TABLE MET THEM BY -- the same
#: coalesce CAST_PLAYER makes on `g.as_name`. A holder handed over before
#: ever being revealed, or revealed with no alias, has no grant here and
#: keeps `holder.name`.
PROVENANCE_PLAYER = """
MATCH (c:Campaign {slug:$slug}), (item:Entity {id:$item})
WHERE (c)-[:REVEALED]->(item)
   OR EXISTS {
     MATCH (:Entity {id:$party})-[:HOLDS {campaign:$slug}]->(item)
   }
MATCH (holder:Entity)-[h:HOLDS {campaign:$slug}]->(item)
WHERE holder.id = $party OR (c)-[:REVEALED]->(holder)
OPTIONAL MATCH (c)-[gh:REVEALED]->(holder)
WITH holder, h,
     CASE WHEN coalesce(gh.as_name, '') <> '' THEN gh.as_name
          ELSE holder.name END AS holder_name
RETURN holder.id AS holder_id, holder_name AS holder,
       h.since_session AS since_session, h.until_session AS until_session
ORDER BY h.since_session, holder_name
"""


def provenance_player(tx, *, slug: str, item: str) -> list[dict]:
    """Every hand this item passed through that a player may be told about.

    Empty unless the table has a claim on the item itself -- the party holds
    or once held it, or it has been revealed -- and then only the holders the
    table may be told about. See `PROVENANCE_PLAYER` above for both gates.
    This is `provenance`'s player-safe twin, the way `party_ledger` is
    `ledger`'s."""
    return [dict(r) for r in tx.run(PROVENANCE_PLAYER,
                                    {"slug": slug, "item": item,
                                     "party": party_id(slug)})]


#: The same shape as every other `HOLDS` query in this file: both ends are
#: `:Entity` matched by `id`, and the edge -- not the item -- carries the
#: campaign. An item has no `slug` of its own to filter on; the table it is
#: shared at is a property of the holding, not of the thing held.
#:
#: `until_session IS NULL` IS LOAD-BEARING HERE TOO. Without it a party that
#: once held an item and handed it off keeps a CLOSED `HOLDS` edge behind --
#: `give` never deletes one, only stamps it -- and a query that does not
#: filter on "still open" would tell a player they may move an item the party
#: gave away sessions ago. This is the boundary of what a player may move, so
#: it has to ask what the party holds NOW, the same question every other
#: current-holding query in this file asks.
PARTY_HOLDS = """
MATCH (:Entity {id:$party})-[h:HOLDS {campaign:$slug}]->(:Entity {id:$item})
WHERE h.until_session IS NULL
RETURN count(*) AS n
"""


def party_holds(tx, *, slug: str, item: str) -> bool:
    """Whether the party -- rather than one person -- is carrying this.

    THE BOUNDARY OF WHAT A PLAYER MAY MOVE. The shared haul is the table's to
    divide; an item in an NPC's pocket or on the DM's own list is not, and the
    difference is exactly which holder the HOLDS edge starts from.
    """
    row = tx.run(PARTY_HOLDS, {"slug": slug, "party": party_id(slug), "item": item}).single()
    return bool(row and row["n"])


#: THE OTHER HALF OF THE SAME PREDICATE. Spec 6 binds a player's reach to items
#: held "by the party OR BY A PC OF THAT CAMPAIGN", and `party_holds` alone is
#: only the first clause. Without this one the feature contradicts itself in the
#: ordinary case: a player takes a party item, `give` CLOSES the party's holding
#: and OPENS one from their PC, `party_holds` goes false -- and handing it back
#: to the pile, or across the table to another player, is refused. Dividing a
#: haul worked; undividing it did not.
#:
#: `:Entity:PC` WITH A `campaign` PROPERTY is the shape `roles.py` documents
#: ("that is an `:Entity:PC` in the campaign plane") and the shape every
#: campaign-plane node `homebrew.py` mints wears: a label for the kind, the slug
#: in a property. `graph/operations.py` has an older PC writer that sets
#: `entity_type:'PC'` and no `campaign` at all -- deliberately NOT matched here,
#: because a node carrying no campaign cannot be said to be a PC OF this one,
#: and admitting it would reopen exactly the unbounded reach `of_this_table`
#: below exists to close.
#:
#: `until_session IS NULL` FOR THE REASON `PARTY_HOLDS` CARRIES IT: `give`
#: stamps a holding closed rather than deleting it, so without the filter a PC
#: who handed something to an NPC three sessions ago still authorises moving it.
PC_HOLDS = """
MATCH (:Entity:PC {campaign:$slug})-[h:HOLDS {campaign:$slug}]->(:Entity {id:$item})
WHERE h.until_session IS NULL
RETURN count(*) AS n
"""


def pc_holds(tx, *, slug: str, item: str) -> bool:
    """Whether a PC of THIS table is carrying this.

    SCOPED BY `campaign`, NOT JUST BY THE LABEL. The graph holds two published
    books and every table's characters at once, so "a PC" without "of this
    campaign" would let one table's players move another table's gear.
    """
    row = tx.run(PC_HOLDS, {"slug": slug, "item": item}).single()
    return bool(row and row["n"])


#: The same question asked of an id rather than of a holding.
IS_PC = """
MATCH (:Entity:PC {id:$holder, campaign:$slug})
RETURN count(*) AS n
"""


def of_this_table(tx, *, slug: str, holder: str) -> bool:
    """Whether this id is the party, or a PC of this campaign.

    THE DESTINATION NEEDS THE SAME PREDICATE THE SOURCE DOES, and `give`'s own
    `OPEN` cannot supply it: it matches a holder by `id` alone, with no plane
    and no campaign, so "hand the party's item to somebody" reaches ANY
    `:Entity` in a graph that holds two published books -- `cos:strahd-von-
    zarovich` included. Under a ledger whose whole design is that a holding is
    stamped closed and never deleted, that is a move nobody can take back
    through this API.

    So a player may put a thing down only where a player may pick one up. A
    caller who came through `guard` owns the table and keeps the DM's latitude:
    handing the party's sword to an NPC is a real thing a DM does.
    """
    if holder == party_id(slug):
        return True
    row = tx.run(IS_PC, {"slug": slug, "holder": holder}).single()
    return bool(row and row["n"])

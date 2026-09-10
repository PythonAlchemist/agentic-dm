/**
 * The lab's view of the FastAPI backend.
 *
 * A PORT, NOT A REDESIGN. The contract is unchanged, and every provenance
 * field survives it deliberately: which path found each passage, how many
 * guessed relationships were withheld, whether a question resolved a name of
 * its own or inherited one from the conversation, and how old each price is.
 * Those are what make this a thing you can trust rather than a dashboard, and
 * they are exactly what a rewrite loses if nobody is watching for it.
 */

/**
 * Where the backend is, from wherever this page was opened.
 *
 * DERIVED RATHER THAN CONFIGURED, because the answer depends on who is asking.
 * The DM opens `localhost:3000` and the API is on `localhost`; a player opens
 * `192.168.1.x:3000` on their phone and the API is on that same address. A
 * single baked-in host is wrong for one of them, and wrong in the worst way:
 * the page renders, then every request fails against a machine that is not
 * serving anything. Reading the host off the URL the browser already followed
 * makes both cases correct with nothing to keep in sync.
 *
 * `NEXT_PUBLIC_API_BASE` still wins, and a real deployment sets it -- there the
 * API is a different host entirely and cannot be guessed from the page's own.
 *
 * THE SERVER BRANCH IS A PLACEHOLDER, NOT A FALLBACK. Client components are
 * prerendered on the server, so this module is evaluated once with no `window`;
 * that copy of the value is never used, because every call below runs from an
 * effect or an event handler in the browser, where the module is evaluated
 * again with a real location.
 */
const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE ??
  (typeof window === 'undefined'
    ? 'http://127.0.0.1:8000/api'
    : `${window.location.protocol}//${window.location.hostname}:8000/api`)

/**
 * The reader token, and the single door every request goes through.
 *
 * WHY A TOKEN AT ALL: the graph holds the prose of two published books, so the
 * deployment is gated and each reader is a person the DM confirmed owns them.
 * `backend/api/auth.py` is the other half and explains the rest.
 *
 * EVERY REQUEST GOES THROUGH `send`, rather than each call site remembering to
 * attach a header. Five sites is few enough to edit by hand and exactly few
 * enough that the sixth, added later, would be the one that forgot -- and a
 * forgotten header here is not a bug that shows up as a header problem, it is
 * a login screen appearing at random.
 */
const TOKEN_KEY = 'agentic-dm.reader-token'

let token = ''
//: Whether `auth.load()` has run in this browser. Not "is there a token" --
//: an empty token is a legitimate answer on an open deployment, and retrying
//: the read on every request would make `clear()` meaningless.
let loaded = false
let refusedHandler: (() => void) | null = null

const SESSION_KEY = 'agentic-dm.session'

/** This browser's own conversation, kept across reloads.
 *
 *  IT USED TO BE THE CONSTANT `'lab'`, WHICH WAS FINE FOR ONE PERSON ON
 *  LOCALHOST AND IS NOT FINE NOW. The API holds `_SESSIONS: dict[str, DMAgent]`
 *  keyed on this, and the agent carries the conversation, so every reader of
 *  the deployment shared one history: what one of them asked arrived in the
 *  next one's context, and any reader's Reset emptied it for all of them.
 *
 *  PERSISTED RATHER THAN GENERATED PER LOAD, because the id is also the
 *  bookmark -- a refresh should return to the conversation, not start a new
 *  one and strand the old agent in the API's memory.
 */
export function sessionId(): string {
  if (typeof window === 'undefined') return 'lab'
  let found = window.localStorage.getItem(SESSION_KEY)
  if (!found) {
    found =
      typeof crypto !== 'undefined' && 'randomUUID' in crypto
        ? crypto.randomUUID()
        : `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
    window.localStorage.setItem(SESSION_KEY, found)
  }
  return found
}

export const auth = {
  /** Read back what this browser was given. Guarded for the server render,
   *  where `localStorage` does not exist and touching it throws. */
  load(): string {
    if (typeof window === 'undefined') return ''
    token = window.localStorage.getItem(TOKEN_KEY) ?? ''
    loaded = true
    return token
  },
  set(value: string) {
    token = value.trim()
    loaded = true
    if (typeof window !== 'undefined') window.localStorage.setItem(TOKEN_KEY, token)
  },
  clear() {
    token = ''
    // STILL LOADED. A cleared token is a known answer -- "this browser has
    // none" -- and marking it unloaded would make the next request read the
    // key back off disk and undo the clear.
    loaded = true
    if (typeof window !== 'undefined') window.localStorage.removeItem(TOKEN_KEY)
  },
  has(): boolean {
    return token.length > 0
  },
  /** Called when the API refuses us, so the app can show the door again. */
  onRefused(handler: () => void) {
    refusedHandler = handler
  },
  /**
   * Does the API accept what we are holding?
   *
   * ASKED OF THE API RATHER THAN DECIDED HERE, and `/lab/config` is the
   * cheapest thing behind the gate -- it reads a handful of counts and no book
   * text. A frontend that judged its own token would be a gate anyone could
   * walk through with the devtools open.
   */
  /** Whether this token is one of theirs, or why we cannot say.
   *
   *  THREE ANSWERS, NOT TWO. `ok`/`not ok` told a reader with a perfectly good
   *  token that it had been refused whenever the API was merely down -- a
   *  Railway cold start, a dead Neo4j, no network at all -- which is the one
   *  message that makes somebody stop trying. A refusal is a 401 and nothing
   *  else; every other failure is "we could not ask".
   */
  async check(): Promise<'ok' | 'refused' | 'unreachable'> {
    try {
      const response = await send(`${API_BASE}/lab/config`)
      if (response.ok) return 'ok'
      return response.status === 401 ? 'refused' : 'unreachable'
    } catch {
      // `send` rejects on a network failure. Unhandled, this left the Door's
      // button stuck on "checking..." forever, because the line that cleared
      // it never ran.
      return 'unreachable'
    }
  },
}

/**
 * `fetch`, carrying the token and noticing when it is rejected.
 *
 * A 401 CLEARS THE STORED TOKEN rather than retrying, because the only two
 * ways to get one are a token that was never right and a token that has been
 * revoked -- and in both the answer is to ask for a new one, not to keep
 * sending the old one at every endpoint the page touches.
 */
async function send(url: string, init: RequestInit = {}): Promise<Response> {
  // LOADED HERE, LAZILY, RATHER THAN BY WHOEVER REMEMBERS. React runs a
  // child's effects before its parent's, so every page's own fetches went out
  // before the shell could call `auth.load()` -- and the 401 they earned
  // CLEARED the stored token, which made the Door impossible to get through:
  // enter a good token, reload, and the first render throws it away again.
  //
  // The token is needed exactly here, so it is read exactly here. No screen
  // can now be the one that forgot.
  if (!loaded) auth.load()
  const headers = new Headers(init.headers)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(url, { ...init, headers })
  if (response.status === 401) {
    auth.clear()
    refusedHandler?.()
  }
  return response
}

/**
 * A message worth putting in front of a player, from whatever a failed
 * request threw.
 *
 * TWO SHAPES OF FAILURE, ONE OF THEM WORTH QUOTING. Every helper above throws
 * a plain `new Error(readableDetail(...) || ...)` once the SERVER has
 * answered and said no -- the duplicate-name text, a 403's detail -- and that
 * prose is exactly what a reader should see. `fetch` itself throws something
 * else entirely when the browser never reached the server at all: a
 * `TypeError` ("Failed to fetch", "Load failed", "NetworkError…" depending on
 * the browser) carrying no message a reader asked for, only its own
 * constructor name. The old call sites stripped a leading "Error: " off
 * `String(error)` and printed the rest, which could not tell these apart --
 * that strip only ever removes the prefix `Error:` puts on, and `TypeError:`
 * does not match it, so a dropped wifi connection surfaced "TypeError: Failed
 * to fetch" verbatim to whoever was looking (QA findings 2/13, 3/14).
 * Checking `error.name === 'Error'` is checking "did OUR code throw this on
 * purpose", which is true exactly when there is a message worth printing.
 */
export function describeFailure(error: unknown): string {
  if (error instanceof Error && error.name === 'Error') return error.message
  return "Couldn't reach the table. Check your connection and try again."
}

export interface ModelInfo {
  id: string
  label: string
  note: string
  input_per_1m: number | null
  output_per_1m: number | null
  /** `null` means NOBODY HAS CHECKED this rate, and the UI has to say so. */
  last_verified: string | null
}

export interface Depth {
  passages: number
  max_edges: number
  include_proposed: boolean
  passage_width: 'section' | 'sentence'
}

export interface LabConfig {
  models: ModelInfo[]
  default_model: string
  kinds: string[]
  defaults: Depth
  /** Counted from the graph, never written down -- the count went stale twice
   *  and the title was hardcoded to Curse of Strahd until there were two. */
  books: BookInfo[]
}

export interface BookInfo {
  slug: string
  title: string
  chapters: number
  /** Starter subjects from the book's own seed, keyed `ask`/`quest`/`npc`/
   *  `monster`. Empty for a book that names none. */
  examples: Record<string, string>
}

export interface Usage {
  input: number
  output: number
  total: number
}

export interface Cost {
  usd: number | null
  model: string
  last_verified: string | null
  verified: boolean
  /** The model is not in the rate table at all: distinct from an old rate. */
  unpriced: boolean
}

export interface Source {
  source: string
  type: string
  chapter: string
  section: string
  /** Per PASSAGE, not per question -- a mixed result is the normal case. */
  path: string
  citation: string
}

export interface RetrievalReport {
  /** How the QUESTION resolved: on a name, or on nothing. */
  path: string
  /** Which path put each passage there. */
  passages_by_path: Record<string, number>
  anchors: string[]
  passages: number
  dropped: number
  accepted_edges: number
  proposed_edges: number
  proposed_withheld: boolean
  loose: boolean
  /** The question resolved nothing; the anchors came from the conversation. */
  carried: boolean
  terms: string[]
  miss_reason: string
}

export interface SubgraphView {
  nodes: {
    id: string
    name: string
    labels: string[]
    how: string
    turn: number
    /** False when no section of the book names this — the node came from
     *  extraction, holds no mention, and there is no sentence to quote. The
     *  panel is where a DM sees what an answer was built on, so it has to be
     *  able to show one of these apart from a thing the book prints. */
    named_by_book?: boolean
  }[]
  edges: {
    source: string
    rel_type: string
    target: string
    status: string
    how: string
    turn: number
  }[]
  /** Pairs of held entities the book names in ONE SENTENCE. A reader's layer,
   *  never sent to the model -- see `lookup.TOGETHER` for why. */
  together?: { source: string; target: string; sentences: number }[]
  passages: number
  turn: number
}

export interface ChatReply {
  message: string
  sources: Source[]
  usage: Usage
  cost: Cost
  retrieval: RetrievalReport | null
  subgraph: SubgraphView | null
  model: string
  /** Draft cards the model asked for. NEVER part of `message`: a generation
   *  that arrived as prose would carry none of the provenance split. */
  generations?: GeneratedReply[]
}

export interface GeneratedReply {
  kind: string
  subject: string
  title: string
  body: string
  from_canon: { claim: string; cite: string }[]
  from_yours?: { claim: string; cite: string }[]
  /** The section this REPLACES, when the DM asked to change something that
   *  already exists. Storing it rewrites rather than mints. */
  revises?: string
  invented: string[]
  /** The third source: what came from the conversation rather than the book or
   *  the model. Present only when chat handed context over. */
  from_context?: string[]
  sources: Source[]
  usage: Usage
  cost: Cost
  retrieval: RetrievalReport | null
  error: string
  raw: string
  model: string
  /** Set on a card the chat agent asked for: the canon section it goes after. */
  anchor?: string
  /** Chapters this generation is actually about, heaviest first. The picker
   *  leads with them instead of listing the whole book flat. */
  relevant_chapters?: string[]
  carried?: string[]
  /** What the generation says it contains. Absent on a single-artifact card,
   *  which is every card that existed before clusters. */
  elements?: ClusterElement[]
  /** Declared but NOT stored: measured at 27% type-impossible against a 20%
   *  gate, so they are shown and counted rather than written. */
  edges?: unknown[]
  /** Manifest entries thrown away, by reason. */
  manifest_dropped?: Record<string, number>
  /** Set on a draft ABOUT something that already exists. Store routes to
   *  `/expand`, which mints nothing -- the minting path would raise. */
  expands?: string
}

export interface SectionRead {
  section_id: string
  /** The entity this section is ABOUT, when it is about one. A write-up of
   *  Captain Saltmarrow names her, so she is among its mentions -- which is
   *  right for underlining her in her own prose and wrong for listing her as
   *  something she is connected to. */
  describes: string | null
  heading: string
  text: string
  plane: 'canon' | 'campaign'
  kind: string | null
  chapter: string | null
  from_canon: { claim: string; cite: string }[]
  /** Claims that cite the DM's OWN sections, re-filed off `from_canon`. */
  from_yours: { claim: string; cite: string }[]
  from_context: string[]
  invented: string[]
  edited: boolean | null
  cites: string[]
  /** One hop out from everything this prose names: what those things are
   *  connected to. The prose does not say it; the graph does. */
  connections: {
    from: string
    /** Both ends by id, so a guess can be addressed well enough to reject. */
    from_id: string
    rel: string
    to: string
    to_id: string
    plane: 'canon' | 'campaign'
    status: string | null
  }[]
  /** Which entities this prose names, from the mention triangle — not from
   *  matching strings, so the highlight agrees with what retrieval believes. */
  mentions: {
    entity_id: string
    name: string
    kind: string | null
    plane: 'canon' | 'campaign'
    surface: string
  }[]
}

export interface EntityRead {
  entity_id: string
  name: string
  kind: string | null
  plane: 'canon' | 'campaign'
  /** Whether any section of the book actually names this. False for entities
   *  the extractor described rather than found — `Side Room 2`, or a common
   *  noun it title-cased. They are kept deliberately, so the card has to say
   *  which kind it is showing. Meaningless on the campaign plane. */
  named_by_book: boolean
  role: string | null
  invented: string[]
  labels: string[]
  own_section: string | null
  named_in: {
    section_id: string
    heading: string
    plane: string
    /** What that section actually says about it, quoted exactly. */
    says: string[]
  }[]
  /** What it is connected to. The card never needed these — it answers "who is
   *  this again" — but a profile is where a DM grooms an entity's
   *  relationships, and `status` travels so a guess can never be rendered as a
   *  derived fact. */
  connections: {
    dir: 'in' | 'out'
    rel: string
    status: string | null
    other: string
    other_id: string
    other_labels: string[]
    other_plane: 'canon' | 'campaign'
  }[]
}

export interface CampaignElement {
  entity_id: string
  name: string
  kind: string
  role: string | null
  introduced_in: string | null
  /** The section written ABOUT it. Null means it is still only a name. */
  own_section: string | null
}

export interface ClusterElement {
  name: string
  kind: string
  role?: string
  from_canon?: { claim: string; cite: string }[]
  invented?: string[]
}

export interface PlannedElement extends ClusterElement {
  entity_id: string
  collides_with: string
}

export interface ClusterCollision {
  name: string
  kind: string
  canon_id: string
  choices: string[]
}

export interface ClusterPlan {
  campaign: string
  elements: PlannedElement[]
  collisions: ClusterCollision[]
  dropped: Record<string, number>
  /** Relationships that survived the type check, between things this cluster
   *  mints. Written on approval. */
  edges: { source: string; target: string; rel_type: string }[]
  /** Reason -> count for the ones that did not, so a card can say WHY rather
   *  than appearing to have lost them. */
  edges_dropped: Record<string, number>
  /** Relationships the model wrote backwards, held in the direction that
   *  would be legal. Offered, never applied. */
  edges_reversible: {
    source: string
    target: string
    rel_type: string
    /** Sent BY the server so the client never re-folds it. */
    key: string
  }[]
  storable: boolean
}

export interface CampaignInfo {
  slug: string
  name: string
  books: string[]
  sections: number
}

export interface OrderRow {
  /** What this sits INSIDE, or "". Containment, which is a different axis
   *  from the order — see `backend/campaign/ontology.py`. */
  parent: string
  /** chapter | section | subsection | scene | encounter */
  level: string
  section_id: string
  heading: string
  origin: 'canon' | 'campaign'
  skipped: boolean
  /** Which chapter it belongs to, so a picker can group by adventure. */
  chapter?: string
}

export interface StoredResult {
  entity_id: string
  section_id: string
  citations: number
  chain_changes: number
  anchored_after: string
}

async function getJSON<T>(path: string): Promise<T> {
  const response = await send(`${API_BASE}${path}`)
  if (!response.ok) throw new Error(`${path} failed: ${response.status}`)
  return response.json()
}

/** Posts to a path OUTSIDE `/lab`, which `post` below prefixes. */
async function postTo<T>(path: string, body: unknown): Promise<T> {
  const response = await send(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    // A DETAIL IS NOT ALWAYS A STRING. FastAPI returns a list for a validation
    // error and this route returns an object for a collision, and both used to
    // reach the card as the literal text "[object Object]" -- which told a DM
    // that something failed and nothing about what.
    throw new Error(readableDetail(body) || `${path} failed: ${response.status}`)
  }
  return response.json()
}

function readableDetail(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (!detail) return ''
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((entry) => (entry as { msg?: string })?.msg ?? JSON.stringify(entry))
      .join('; ')
  }
  const named = detail as { message?: string }
  return named.message ?? JSON.stringify(detail)
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await send(`${API_BASE}/lab${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    // The backend's own message, not a generic failure. A 500 here usually
    // carries the real reason -- a dead Neo4j, a missing key -- and swallowing
    // it costs an afternoon.
    const detail = await response.text()
    throw new Error(`${response.status}: ${detail}`)
  }
  return response.json()
}

export const labAPI = {
  async config(): Promise<LabConfig> {
    const response = await send(`${API_BASE}/lab/config`)
    if (!response.ok) throw new Error(`config failed: ${response.status}`)
    return response.json()
  },

  chat(
    message: string,
    model: string,
    depth: Depth,
    sessionId: string,
    book: string,
    campaign: string | null,
    /** A section or entity id the DM has open. Biases retrieval; never
     *  narrows it. */
    focus = '',
  ) {
    return post<ChatReply>('/chat', {
      message, model, depth, session_id: sessionId, book, campaign,
      focus,
    })
  },

  generate(
    kind: string,
    subject: string,
    model: string,
    depth: Depth,
    book: string,
    campaign: string | null,
    /** The draft being replaced and the one thing to change. Both or neither. */
    revision?: { previous: string; note: string },
  ) {
    return post<GeneratedReply>('/generate', {
      kind,
      subject,
      model,
      depth,
      book,
      campaign,
      previous: revision?.previous ?? '',
      note: revision?.note ?? '',
    })
  },

  campaigns(): Promise<{ campaigns: CampaignInfo[] }> {
    return getJSON('/homebrew/campaigns')
  },

  runningOrder(campaign: string): Promise<{ sections: OrderRow[] }> {
    return getJSON(`/homebrew/running-order?campaign=${encodeURIComponent(campaign)}`)
  },

  /** Approve a card into the graph. The card is the gate; this is the write. */
  store(body: {
    campaign: string
    kind: string
    title: string
    body: string
    generated_body: string
    from_canon: { claim: string; cite: string }[]
    from_yours: { claim: string; cite: string }[]
    invented: string[]
    from_context: string[]
    sources: Source[]
    anchor: string | null
    model: string
  }): Promise<StoredResult> {
    return postTo<StoredResult>('/homebrew/store', body)
  },

  /** What storing WOULD do. Called on every card edit; writes nothing. */
  planCluster(body: Record<string, unknown>): Promise<ClusterPlan> {
    return postTo<ClusterPlan>('/homebrew/plan-cluster', body)
  },

  storeCluster(body: Record<string, unknown>): Promise<StoredResult> {
    return postTo<StoredResult>('/homebrew/store-cluster', body)
  },

  section(sectionId: string, campaign: string | null): Promise<SectionRead> {
    const scope = campaign ? `&campaign=${encodeURIComponent(campaign)}` : ''
    return getJSON(`/homebrew/section?section_id=${encodeURIComponent(sectionId)}${scope}`)
  },

  /** What the graph holds about one thing, for a reader who clicked its name. */
  entity(entityId: string, campaign: string | null): Promise<EntityRead> {
    const scope = campaign ? `&campaign=${encodeURIComponent(campaign)}` : ''
    return getJSON(`/homebrew/entity?entity_id=${encodeURIComponent(entityId)}${scope}`)
  },

  /** Rewrite stored prose. Refuses anything that is not this campaign's,
   *  which includes the book. */
  editSection(campaign: string, sectionId: string, body: string) {
    return postTo<{ section_id: string; edited: boolean; changed: boolean }>(
      '/homebrew/edit',
      { campaign, section_id: sectionId, body },
    )
  },

  /** Read a stored section back and propose the relationships in its prose.
   *  Costs a model call, so it runs AFTER a write rather than inside one, and
   *  what it writes is `proposed` — a guess, dimmed and labelled, never mixed
   *  in with what the DM asserted. */
  deriveEdges(campaign: string, sectionId: string) {
    return postTo<{ written: number; dropped: Record<string, number> }>(
      '/homebrew/derive-edges',
      { campaign, section_id: sectionId },
    )
  },

  /** Put a section immediately after another in the running order.
   *  Sequence only — what it sits inside is untouched. */
  move(campaign: string, sectionId: string, after: string) {
    return postTo<{ changed: number; noop?: string }>('/homebrew/move', {
      campaign,
      section_id: sectionId,
      after,
    })
  },

  /** Put a section INSIDE another, or pass '' to pull it to the top level.
   *  Containment only — the order is untouched. */
  nest(campaign: string, sectionId: string, parent: string) {
    return postTo<{ section_id: string; parent: string }>('/homebrew/nest', {
      campaign,
      section_id: sectionId,
      parent,
    })
  },

  /** Ask a draft what things it contains, after the fact. The write path
   *  annotates a quest or scene as it is generated; when that finds nothing
   *  the DM is left with one entity and no way to ask again. */
  findElements(
    body: string,
    subject: string,
    kind: string,
    book: string,
    campaign: string | null,
    model: string,
  ) {
    return post<{
      elements: GeneratedReply['elements']
      edges: GeneratedReply['edges']
      dropped: Record<string, number>
    }>('/find-elements', { body, subject, kind, book, campaign, model })
  },

  /** Say no to a guess, so it stays said. Deleting one only removes it until
   *  the next read-back proposes it again. */
  rejectEdge(campaign: string, source: string, relType: string, target: string) {
    return postTo<{ rejected: number; note?: string }>('/homebrew/reject-edge', {
      campaign,
      source,
      rel_type: relType,
      target,
    })
  },

  /** Change the one line a stub is made of. */
  setRole(campaign: string, entityId: string, role: string) {
    return postTo<{ entity_id: string; role: string }>('/homebrew/role', {
      campaign,
      entity_id: entityId,
      role,
    })
  },

  elements(campaign: string): Promise<{ elements: CampaignElement[]; unwritten: number }> {
    return getJSON(`/homebrew/elements?campaign=${encodeURIComponent(campaign)}`)
  },

  draftExpansion(campaign: string, entityId: string): Promise<GeneratedReply> {
    return postTo<GeneratedReply>('/homebrew/draft-expansion', {
      campaign,
      entity_id: entityId,
    })
  },

  expand(body: Record<string, unknown>): Promise<StoredResult> {
    return postTo<StoredResult>('/homebrew/expand', body)
  },

  skip(campaign: string, sectionId: string) {
    return postTo('/homebrew/skip', { campaign, section_id: sectionId })
  },

  unskip(campaign: string, sectionId: string) {
    return postTo('/homebrew/unskip', { campaign, section_id: sectionId })
  },

  reset(sessionId: string) {
    return send(`${API_BASE}/lab/reset?session_id=${encodeURIComponent(sessionId)}`, {
      method: 'POST',
    })
  },
}

/**
 * The table's own API: who sits at it, what it played, and what it may see.
 *
 * A SEPARATE OBJECT FROM `labAPI`, because it is a separate audience. The lab
 * is one person's research console and every one of its calls assumes the
 * reader is the DM. These are read by players, and the difference has to be
 * visible in the code and not only in the routes.
 *
 * NOTHING HERE ASKS FOR A VIEW. There is no `asDM` parameter to pass, because
 * the server derives the audience from the seat -- see `_for_player` in
 * `backend/api/routes/table.py`. `preview` is the exception that proves it:
 * it can only ever narrow a DM to what the table sees.
 */

export interface Seat {
  reader: string
  role: 'dm' | 'player'
}

export interface Whoami {
  reader: string
  role: string
  identified: boolean
}

export interface SessionRow {
  id: string
  number: number
  title: string
  /** DM payload only. */
  status?: string
  held_on: string
  /** DM payload only. */
  planned?: number
  /** DM payload only. */
  covered?: number
  open?: boolean
}

export interface Scene {
  id: string
  heading: string
}

export interface SessionDiff {
  planned: Scene[]
  covered: Scene[]
  /** Meant and not reached. */
  missed: Scene[]
  /** Reached and never planned -- where a campaign actually leaves the book. */
  unplanned: Scene[]
}

export interface MapRow {
  id: string
  name: string
  place_id: string
  place: string
  asset_id: string
  origin: string
}

export interface Pin {
  entity_id: string
  /** What THIS reader may call it. A player sees the alias when the DM set
   *  one, and the true name is not in the payload at all. */
  name: string
  labels: string[]
  x: number
  y: number
  /** DM view only. */
  plane?: string
  note?: string
  /** The pin is face-up on the map. */
  revealed?: boolean
  /** The table has been told this thing exists. BOTH are needed for a player
   *  to see the pin, and neither implies the other: a party can know Strahd
   *  for ten sessions without being shown where he is. */
  known?: boolean
  as_name?: string
}

export interface Portrait {
  id: string
  origin: string
  media_type: string
  primary: boolean
  /** "the book's art", "yours", "imagined" -- written beside the property
   *  that decides it so the two cannot drift. */
  caption: string
}

export interface Vitals {
  hp_current: number
  hp_max: number
  temp: number
  hit_dice_left: number
  saves_ok: number
  saves_fail: number
  conditions: string[]
  notes: string
}

export interface CharacterRow {
  id: string
  name: string
  /** Display-shaped for a non-DM (the /seats ruling): never compare it to
   *  `Whoami.reader` -- that is what `mine` is for, computed server-side. */
  player: string
  active: boolean
  mine: boolean
  vitals: Vitals
}

export interface CharacterOne extends CharacterRow {
  by: string
  at: string
  /** Whether the last writer is the reader looking; the room shows the
   *  attribution line exactly when this is false and `by` is non-empty. */
  by_me: boolean
}

function query(params: Record<string, string | boolean | undefined>): string {
  const pairs = Object.entries(params).filter(([, v]) => v !== undefined && v !== '')
  return pairs.map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&')
}

export interface Found {
  entity_id: string
  name: string
  plane: string
  labels: string[]
  named_by_book: boolean
}

export interface Held {
  item_id: string
  name: string
  plane: string
  since_session: string | null
  note: string
  /** Present on the whole-table ledger, absent when asking about one holder. */
  holder?: string
  holder_id?: string
}

export interface HeldBefore {
  holder_id: string
  holder: string
  since_session: string | null
  /** `null` while they still have it; `""` when it ended and nobody wrote
   *  down when. */
  until_session: string | null
}

export interface Sitting {
  id: string
  on: string
  note: string
  yes: number
  no: number
  maybe: number
  seated: number
  /** Counted apart from `no`, always. Silence is not a refusal. */
  unanswered: number
  /** This reader's own answer, or `''`. The payload never names anyone else's. */
  mine: 'yes' | 'no' | 'maybe' | ''
  /** DM payload only: who said what. Absent from a player's rows.
   *  Named `who_said`, not `who` -- `Sittings.tsx` already has a `who:
   *  Whoami` prop for the viewer's own identity, and the two are not the
   *  same thing. */
  who_said?: { yes: string[]; no: string[]; maybe: string[] }
}

export interface BookRow {
  slug: string
  title: string
  chapters: number
}

export interface Settings {
  slug: string
  name: string
  /** DM payload only. */
  owner?: string
  books: string[]
  /** DM payload only. */
  premise?: string
}

export interface Grant {
  id: string
  name: string
  labels: string[]
  /** What the table was told it is called, when that differs. */
  as_name: string
  at_session: string
}

export interface Known {
  question: string
  anchors: { entity_id: string; name: string; labels: string[] }[]
  passages: { section_id: string; heading: string; text: string; origin: string }[]
  why: string
}

export interface LogNight {
  number: number
  title: string
  held_on: string
  /** `plane` is '' for a node the graph never gave one -- see `cast/page.tsx`'s
   *  and `Tonight.tsx`'s own "no plane, no mark" rule for `CastMember.plane`. */
  learned: { id: string; name: string; kind: 'scene' | 'who'; plane: string }[]
}

/** One row of the Cast room. `portrait` is an asset id or '' — the backend
 *  joins it so the room does not fire one /portraits call per member. */
export type CastMember = {
  id: string
  name: string
  kind: string
  as_name: string
  at_session: string
  blurb: string
  portrait: string
  /** Where the FIGURE came from -- 'campaign' for a DM-authored NPC, the
   *  book's own plane otherwise. Not to be confused with `as_name`, which is
   *  a property of the reveal (what the DM chose to call them), not of the
   *  figure itself. */
  plane: string
}

export const tableAPI = {
  /** The adventure so far. Open to everyone at the table: it reports grants,
   *  and a grant IS the permission. */
  log(campaign: string): Promise<{ log: LogNight[] }> {
    return getJSON(`/table/log?${query({ campaign })}`)
  },

  /** What this table has been told, quoted back. No model in the loop: these
   *  are the passages they were actually shown. */
  ask(campaign: string, q: string): Promise<Known> {
    return getJSON(`/table/ask?${query({ campaign, q })}`)
  },

  /** Everything this table has been shown. The DM's audit of their own game --
   *  readable in one screen, which a list of what they do NOT know would
   *  never be.
   *
   *  DISTINCT FROM `reveal` ABOVE, WHICH IS A PIN. A pin's `revealed` says
   *  "this token is on the map the players are looking at"; a grant says "this
   *  table knows this thing exists". A party can know Strahd exists without
   *  knowing where he is, and can find a body on a map without being told
   *  whose. Same word, two claims, and collapsing them would leak one through
   *  the other. */
  revealed(campaign: string): Promise<{ revealed: Grant[] }> {
    return getJSON(`/table/revealed?${query({ campaign })}`)
  },

  tellTable(campaign: string, target: string, asName = '', atSession = '') {
    return postTo<{ id: string; as_name: string }>('/table/reveal', {
      campaign, target, as_name: asName, at_session: atSession,
    })
  },

  conceal(campaign: string, target: string) {
    return send(`${API_BASE}/table/reveal?${query({ campaign, target })}`, {
      method: 'DELETE',
    })
  },

  books(): Promise<{ books: BookRow[] }> {
    return getJSON('/table/books')
  },

  settings(campaign: string): Promise<Settings> {
    return getJSON(`/table/settings?${query({ campaign })}`)
  },

  /** Make a table. The reader who makes it owns it. */
  createTable(campaign: string, name: string, book = '') {
    return postTo<Settings>('/table/create', { campaign, name, book })
  },

  saveSettings(body: {
    campaign: string
    name?: string
    book?: string
    premise?: string
  }) {
    return postTo<Settings>('/table/settings', body)
  },

  dropBook(campaign: string, book: string) {
    return send(`${API_BASE}/table/settings/book?${query({ campaign, book })}`, {
      method: 'DELETE',
    })
  },

  sittings(campaign: string): Promise<{ sittings: Sitting[] }> {
    return getJSON(`/table/sittings?${query({ campaign })}`)
  },

  propose(campaign: string, on: string, note = '') {
    return postTo<{ id: string; on: string }>('/table/sitting', {
      campaign, on, note,
    })
  },

  withdraw(campaign: string, sitting: string) {
    return send(`${API_BASE}/table/sitting?${query({ campaign, sitting })}`, {
      method: 'DELETE',
    })
  },

  /** Note what this does NOT take: who is answering. The server reads that
   *  from the seat, so nobody can answer on somebody else's behalf. */
  answerSitting(campaign: string, sitting: string, answer: 'yes' | 'no' | 'maybe') {
    return postTo<{ answer: string }>('/table/sitting/answer', {
      campaign, sitting, answer,
    })
  },

  /** `hb:<campaign>:the-party` -- an entity like any other, which is why
   *  there is no separate party-inventory call. */
  partyId(campaign: string): string {
    return `hb:${campaign}:the-party`
  },

  inventory(campaign: string, holder = ''): Promise<{ held: Held[] }> {
    return getJSON(`/table/inventory?${query({ campaign, holder })}`)
  },

  provenance(campaign: string, item: string): Promise<{ held_by: HeldBefore[] }> {
    return getJSON(`/table/inventory/provenance?${query({ campaign, item })}`)
  },

  give(campaign: string, item: string, holder: string, atSession = '') {
    return postTo<{ holder: string; item: string }>('/table/inventory/give', {
      campaign, item, holder, at_session: atSession,
    })
  },

  drop(campaign: string, item: string, holder: string, atSession = '') {
    return postTo<{ dropped: number }>('/table/inventory/drop', {
      campaign, item, holder, at_session: atSession,
    })
  },

  /** Every character at the table, under its seat. `mine`/`active` are the
   *  server's answers; the client never compares reader strings. */
  characters(campaign: string): Promise<{ characters: CharacterRow[] }> {
    return getJSON(`/table/characters?${query({ campaign })}`)
  },

  character(campaign: string, pc: string): Promise<CharacterOne> {
    return getJSON(`/table/character?${query({ campaign, pc })}`)
  },

  createCharacter(campaign: string, name: string, hpMax: number) {
    return postTo<{ id: string; name: string; active: boolean }>(
      '/table/character', { campaign, name, hp_max: hpMax })
  },

  /** Own seat only -- the server refuses everyone else, DM included. */
  chooseCharacter(campaign: string, pc: string) {
    return postTo<{ id: string; name: string }>(
      '/table/character/active', { campaign, pc })
  },

  writeVitals(campaign: string, pc: string, patch: Partial<Vitals>) {
    return postTo<{ vitals: Vitals }>(
      '/table/character/state', { campaign, pc, ...patch })
  },

  /** Something to pin, portray, or open. Scoped to the books this table drew
   *  on plus what it wrote -- a name belongs to the adventure that says it. */
  search(campaign: string, q: string, label = ''): Promise<{ found: Found[] }> {
    return getJSON(`/table/search?${query({ campaign, q, label })}`)
  },

  /** The URL of an asset's bytes. Content-addressed, so it never means
   *  different pixels later. */
  assetURL(assetId: string): string {
    return `${API_BASE}/table/asset/${encodeURIComponent(assetId)}`
  },

  whoami(campaign: string): Promise<Whoami> {
    return getJSON(`/table/me?${query({ campaign })}`)
  },

  seats(campaign: string): Promise<{ seats: Seat[] }> {
    return getJSON(`/table/seats?${query({ campaign })}`)
  },

  seat(campaign: string, reader: string, role: string) {
    return postTo<Seat>('/table/seat', { campaign, reader, role })
  },

  unseat(campaign: string, reader: string) {
    return send(`${API_BASE}/table/seat?${query({ campaign, reader })}`, {
      method: 'DELETE',
    })
  },

  sessions(campaign: string): Promise<{ sessions: SessionRow[] }> {
    return getJSON(`/table/sessions?${query({ campaign })}`)
  },

  openSession(campaign: string, title = '', heldOn = '') {
    return postTo<SessionRow>('/table/session', {
      campaign, title, held_on: heldOn,
    })
  },

  plan(campaign: string, session: string, section: string) {
    return postTo<{ planned: number }>('/table/session/plan', {
      campaign, session, section,
    })
  },

  cover(campaign: string, session: string, section: string) {
    return postTo<{ covered: number }>('/table/session/cover', {
      campaign, session, section,
    })
  },

  /** What was actually said. Writes sections and mentions; mints nothing. */
  transcript(campaign: string, session: string, content: string) {
    return postTo<{
      replaced: number
      sections: number
      mentions: number
      turns: number
    }>('/table/session/transcript', { campaign, session, content })
  },

  /** Planned scenes the recording appears to have reached. A list to press,
   *  never an edge somebody else wrote for you. */
  touched(campaign: string, sessionId: string): Promise<{
    touched: { section_id: string; heading: string; names: string[]; shared: number }[]
  }> {
    return getJSON(`/table/session/touched?${query({ campaign, session_id: sessionId })}`)
  },

  diff(campaign: string, sessionId: string): Promise<SessionDiff> {
    return getJSON(`/table/session/diff?${query({ campaign, session_id: sessionId })}`)
  },

  maps(campaign: string): Promise<{ maps: MapRow[] }> {
    return getJSON(`/table/maps?${query({ campaign })}`)
  },

  createMap(campaign: string, name: string, place: string, asset: string) {
    return postTo<{ id: string; name: string }>('/table/map', {
      campaign, name, place, asset,
    })
  },

  cast(campaign: string): Promise<{ cast: CastMember[] }> {
    return getJSON(`/table/cast?${query({ campaign })}`)
  },

  /** `preview` asks for the player's view of a map you run. It cannot ask for
   *  the other direction. */
  /** The atlas. A player sees only maps of places they have been told about
   *  -- listing maps is listing place names. */
  pins(campaign: string, mapId: string, preview = false): Promise<{
    pins: Pin[]
    as_player: boolean
  }> {
    return getJSON(`/table/map/pins?${query({ campaign, map_id: mapId, preview })}`)
  },

  pin(campaign: string, map: string, entity: string, x: number, y: number) {
    return postTo<Pin>('/table/map/pin', { campaign, map, entity, x, y })
  },

  unpin(campaign: string, mapId: string, entity: string) {
    return send(
      `${API_BASE}/table/map/pin?${query({ campaign, map_id: mapId, entity })}`,
      { method: 'DELETE' },
    )
  },

  reveal(campaign: string, map: string, entity: string, revealed: boolean, asName = '') {
    return postTo<{ revealed: boolean }>('/table/map/reveal', {
      campaign, map, entity, revealed, as_name: asName,
    })
  },

  portraits(entityId: string, campaign: string): Promise<{ portraits: Portrait[] }> {
    return getJSON(`/table/portraits?${query({ entity_id: entityId, campaign })}`)
  },

  /** Ask for a picture. Stores nothing -- the bytes come back to be looked
   *  at, and `keepPortrait` is the apply. */
  draftPortrait(campaign: string, entityId: string, note = '') {
    return postTo<{ prompt: string; generator: string; image: string }>(
      '/table/portrait/draft', { campaign, entity_id: entityId, note })
  },

  /** Store the draft the DM chose. The route can only stamp it `generated`. */
  keepPortrait(body: {
    campaign: string
    entityId: string
    prompt: string
    generator: string
    image: string
  }) {
    return postTo<Portrait>('/table/portrait/keep', {
      campaign: body.campaign, entity_id: body.entityId,
      prompt: body.prompt, generator: body.generator, image: body.image,
    })
  },

  /** Send the bytes. The route cannot record them as anything but yours. */
  async upload(campaign: string, file: File): Promise<Portrait> {
    const form = new FormData()
    form.append('file', file)
    // NO `Content-Type` HEADER. `fetch` sets it with the multipart boundary,
    // and setting it by hand produces a body the server cannot parse.
    const response = await send(
      `${API_BASE}/table/asset/upload?${query({ campaign })}`,
      { method: 'POST', body: form },
    )
    if (!response.ok) {
      throw new Error(readableDetail(await response.json().catch(() => null))
        || `upload failed: ${response.status}`)
    }
    return response.json()
  },

  portray(campaign: string, entity: string, asset: string) {
    return postTo<{ portrayed: number }>('/table/portray', {
      campaign, entity, asset,
    })
  },
}

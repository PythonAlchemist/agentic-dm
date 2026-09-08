# Table — Design Specification

One promise: a reader can always tell what the published book says from what a model
invented. A hue names a SOURCE (`web/src/lib/palette.ts`); nothing else may borrow it;
chrome is carried by contrast alone. Everything below serves that.

Light, as of the Daylight port (see §7 — the gate this document set has been met).
All ratios are WCAG contrast against **ground `#f4efe7`**, **surface `#faf7f2`** and
**overlay `#ffffff`**, computed, not estimated. On paper the overlay is the strict
case: the body wash runs the ground up into white, and the brightest point is the
worst case for dark text.

---

## 1. Verdict

**A wins.** The product is a table at night, not a terminal: A's warm ground, single
light source (radial wash + top-lit border, no shadows), and Literata for the book's
own voice are the identity we ship. A's neutrals were the only ones verified exact
(ink 15.1:1) and they survive re-measurement below.

Taken from **C**, wholesale: the chrome ladder (§3) — the concrete answer to why the
product looks unfinished — remapped onto A's warm neutrals; the disciplined type scale
with a role per step (§4); the 4px grid and fixed row heights (§5); the Library
treatment (sticky chapter headers, hairlines between chapters only, chapter-tick rail,
`/` to filter); "elevation is lightness, never shadow" (which A independently agrees
with). Taken from **B**: the 16px floor and ~65ch cap on book prose; the 42rem prose
column with the saved width becoming a provenance/sidenote rail; horizontal rules
instead of boxes.

**Overruled, and why:**

- ~~**All three designers on the source hues.**~~ **CORRECTED — this ruling was
  wrong.** The comparison was run against emerald-500 and amber-400 while the
  product was painted in emerald-300 and amber-200, so it measured a palette the
  app never had. Measured properly, what shipped had a worst pair of **dE 8.8**
  (`yours` vs `invented` under deuteranopia — amber and rose collapsing, the two
  the promise exists to keep apart). The designers were right that a problem
  existed; C's diagnosis, that `invented` needed to move toward magenta so its
  blue channel separates it, was the correct one. The hues are now searched
  values with a worst pair of **dE 36.2**, every pair above 36, contrast
  7.76–9.17 on surface, and `web/src/lib/__tests__/hues.test.ts` computes this
  from `globals.css` on every run so a number in a comment can no longer be the
  only thing holding it. Superseded text follows for the record:

  Each moved a hue "for colour blindness"
  and each made it worse. Measured worst-pair separation under deuteranopia/protanopia
  (CIELab dE): current emerald/amber/sky/rose **29.9 / 35.0**; A's teal set 16.6 / 22.2;
  B's magenta set 24.2 / **10.2** (book and invented near-identical under protanopia —
  the exact pair the promise exists to keep apart). C's set, measured to close the gap
  (Viénot 1999 simulation): worst pairs 24.7 / 17.8 — competitive, not better than the
  incumbent, and switching costs a re-teach of colours already deployed across 32 files.
  **The current four hues stay.** A and B also diagnosed the wrong at-risk pair: it is
  **book vs table** (green vs blue), not book vs invented — so the redundant non-colour
  channel (§6) is load-bearing precisely there: serif-vs-grotesk and §-vs-❝ separate
  book from table even where hue fails.
- **B on a mandatory light theme.** All four source hues fail 3:1 on B's cream
  (2.31 / 1.52 / 1.52 / 1.72). See §7: deferred, not rejected.
- **C on the cool ground** (`#0B0B0D` is the wrong character) and on Source Serif 4
  (one serif in the product: Literata, which carries optical sizing).
- **A on its type scale** (12/13/14/16/19/24 has no 11px label step and no read-aloud
  step; the merged scale in §4 replaces it) and on its teal (above).
- **B on Literata-for-everything.** The serif is a provenance channel: it marks the
  book's voice and nothing else. Setting app headings in it would spend the strongest
  non-colour signal on decoration.

---

## 2. Tokens

Replace the `:root`/`@theme` block in `src/app/globals.css` with:

```css
@theme {
  /* Ground ladder — elevation is lightness, running upward into white. */
  --color-ground:   #f4efe7;  /* page */
  --color-surface:  #faf7f2;  /* panel, card        1.07:1 vs ground */
  --color-overlay:  #ffffff;  /* popover, menu      1.15 / 1.07 */
  --color-line:     #e6e0d6;  /* hairline rules     1.15 / 1.07 */

  /* Ink ladder — three text roles, assigned, not accidental.
     Ratios are ground / surface / overlay; overlay is the strict case. */
  --color-ink:       #1c1917; /* primary text      15.28 / 16.37 / 17.49 */
  --color-ink-dim:   #534e46; /* secondary text     7.21 /  7.72 /  8.25 */
  --color-ink-faint: #726a5f; /* meta, timestamps   4.65 /  4.98 /  5.33 */
  --color-chrome:    #1c1917; /* focus ring, primary fill  15.28 / 17.49 */

  /* THE FOUR SOURCES, ON PAPER. Nothing else may use these (palette.ts is
     the contract). A second searched set — not the dark hues lightened. */
  --color-book:     #11767e;  /* the published book        4.68 / 5.02 / 5.36 */
  --color-yours:    #b74d01;  /* written for this campaign 4.50 / 4.82 / 5.15 */
  --color-table:    #0866d9;  /* said at the table         4.69 / 5.02 / 5.37 */
  --color-invented: #b1438b;  /* the model supplied it     4.54 / 4.86 / 5.19 */

  --radius-md: 6px;           /* the one radius (§5) */

  /* Type steps (size / line-height); roles in §4. */
  --text-label: 0.6875rem;  --text-label--line-height: 1rem;
  --text-meta:  0.75rem;    --text-meta--line-height:  1.125rem;
  --text-ui:    0.8125rem;  --text-ui--line-height:    1.25rem;
  --text-body:  0.875rem;   --text-body--line-height:  1.375rem;
  --text-canon: 1rem;       --text-canon--line-height: 1.625rem;
  --text-aloud: 1.125rem;   --text-aloud--line-height: 1.75rem;
  --text-title: 1.25rem;    --text-title--line-height: 1.75rem;
}

@theme inline {
  --font-sans:  var(--font-geist-sans);
  --font-mono:  var(--font-geist-mono);
  --font-serif: var(--font-literata);
}
```

`body` gets ground + ink + A's single light source:

```css
body {
  background:
    radial-gradient(64rem 32rem at 50% -6rem, rgb(255 255 255 / 0.8), transparent 72%),
    var(--color-ground);
  color: var(--color-ink);
  font-family: var(--font-geist-sans), ui-sans-serif, system-ui, sans-serif;
}
```

Surfaces carry the lit edge instead of a shadow — every `bg-surface` panel and
`bg-overlay` popover adds `border-t border-[rgb(244_240_232/0.08)]`. `box-shadow`
is banned product-wide (invisible on near-black; C is right).

Rules for the ladder: `line` is for hairlines only, never text. `ink-faint` is the
floor — nothing readable may be darker. Retire the accidental
`neutral-500`/`neutral-600` text everywhere; every text colour is one of ink /
ink-dim / ink-faint / a source hue, chosen on purpose. Source hues are used **solid**
— the `/80` opacity variants in `palette.ts` composite differently over every surface
and are dropped.

Update `palette.ts` to point its semantic names at these tokens
(`text-book`, `text-yours`, `text-table`, `text-invented`); the file and its comment
remain the audit trail.

---

## 3. The chrome ladder

Hueless chrome reads as interactive through **lightness steps of ink over the ground
ladder** — never a hue, never a shadow. Exact values:

| State | Treatment | Resolved on ground / surface |
|---|---|---|
| rest | transparent bg; text `ink-dim` (rows, nav) or `ink` (content) | — |
| hover | bg `rgb(28 25 23 / 0.05)`; text steps up one (dim→ink) | `#e9e4dd` / `#efece7` |
| selected | bg `rgb(28 25 23 / 0.09)`; text `ink`; `font-weight: 500` | `#e1dcd4` / `#e6e3de` |
| focus-visible | `outline: 1.5px solid var(--color-chrome); outline-offset: 1px` | ring 15.28:1 vs ground |
| primary action | bg `chrome`, text `ground` (15.28:1), weight 500; hover bg `#2e2926`; disabled opacity 40% | **once per screen** |
| grip / divider | rest `line`; hover `ink-faint` | — |

The hover and selected fills are ink-toned alpha so they warm both ground and surface
consistently — on paper the same alphas settle a row into the page rather than lifting
it out of the dark, which is the ladder inverting, not changing — define them once as utilities (`.chrome-hover`, `.chrome-selected`) or
inline arbitrary values; do not hand-pick per-surface hexes. Selection is *always*
fill + weight, never colour. `CHROME` in `palette.ts` is rewritten to exactly these
five entries.

---

## 4. Type

Faces (`next/font/google` in `layout.tsx`):

- `Geist` → `--font-geist-sans` — the apparatus: all UI, labels, app prose. (wired)
- `Geist_Mono` → `--font-geist-mono` — numbers, dice, timestamps, IDs, keys. (wired)
- `Literata` → `--font-literata` — **verbatim book text only**, loaded with
  `{ variable: '--font-literata', subsets: ['latin'], style: ['normal','italic'] }`
  (variable face; optical size axis comes free).

**The rule for the serif:** Literata appears exactly when the words are the published
book's words — section prose, read-aloud text, an inline quotation from the book.
Paraphrase, summary, your material, table talk, and model output are never serif.
The face itself is a provenance channel (§6) and this is why B's
serif-for-everything is overruled.

The scale — 7 steps replacing the current 9, each with one role:

| Step | Size/leading | Face, weight, tracking | Role |
|---|---|---|---|
| `text-label` | 11/16 | Geist Mono 500, uppercase, tracking `0.08em` | keys, column heads, source labels |
| `text-meta` | 12/18 | Geist 400 | timestamps, counts, captions, sidenotes |
| `text-ui` | 13/20 | Geist 400 (500 selected) | **the default**: rows, buttons, nav, inputs |
| `text-body` | 14/22 | Geist 400 | app prose: chat, descriptions, your notes |
| `text-canon` | 16/26 | Literata 400 | book prose. **The floor — book text never smaller.** |
| `text-aloud` | 18/28 | Literata 400, italic allowed | read-aloud / boxed text, presented at the table |
| `text-title` | 20/28 | Geist 600, tracking `-0.01em` | screen titles |

Migration: `text-sm` → `text-ui` or `text-body` by role; `text-[11px]` → `text-label`;
`text-xs` → `text-meta`. Numbers always Geist Mono at the surrounding step's size,
`tabular-nums`.

---

## 5. Space and composition

- **Grid:** 4px. Allowed spacing steps: 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64
  (Tailwind 1–16; nothing off-scale, no 5s or 7s).
- **Page widths — exactly three,** replacing today's five:
  - **Reading** (`s/[id]` section reader, Told, What we know entries): a `42rem`
    prose column, left-set inside a `max-w-5xl` shell; the remaining right width is
    the **provenance rail** (sidenotes: citations, source labels, ⚠ reliability notes)
    at `text-meta`. Book prose never exceeds this column (~65ch).
  - **Panel** (`max-w-3xl`): Library, Party, Setup/Settings, Log, Your table, entity pages.
  - **Full**: Play, the map, `/lab`. Internal columns manage their own measure.
- **Row heights** (fixed, content centred): 28px dense meta rows · **32px default
  list row** (Library) · 44px touch rows (every player-facing list, Party roster).
- **Radius: `6px`, one value.** Codemod `rounded` (75×) and `rounded-lg` (8×) →
  `rounded-md`; `rounded-full` survives only for avatars, portrait thumbs, and pills.
- **Border policy:** hairline `line` rules **between groups, never around things**.
  Cards/panels are `bg-surface` + the lit top edge — no 1px full borders, no boxes
  around prose (B), no hairline under every row ("547 hairlines is grey fog" — C).
  Between-chapter rules only in the Library; whitespace separates rows.
- **Illustrations** (286): bleed to the prose column width, `rounded-md`, with a
  bottom scrim (`linear-gradient(transparent, rgb(19 17 16 / 0.5))`) so captions in
  `text-meta` sit legibly on them (A).

---

## 6. Provenance grammar

Every source is marked by **hue + a redundant non-colour channel, always both** —
hue never works alone (A's refusal, kept). Because the measured at-risk pair is
book/table, their non-colour channels must differ in *kind*, and they do: face and
glyph.

| Source | Hue | Glyph | Extra channel |
|---|---|---|---|
| book | `--color-book` | `§` | **Literata**, plus a citation (chapter · section) |
| yours | `--color-yours` | `✎` | — |
| table | `--color-table` | `❝` | attribution (speaker · session) |
| invented | `--color-invented` | `◇` | **dashed** border in block form |

Three contexts, exactly:

1. **List row** — a `2px` left edge in the source hue spanning the row height
   (`border-l-2`, dashed for invented), plus the glyph + source word as a trailing
   `text-label` in the hue (`§ BOOK`, `◇ INVENTED`). Row text stays ink/ink-dim;
   never tint a whole row.
2. **Block of prose** — `border-l-2` in the hue (dashed for invented), `pl-4`; a
   header line above the text: glyph + source word in `text-label` in the hue, with
   the citation (book) or attribution (table) beside it in `text-meta` ink-faint.
   Book blocks are set `text-canon`/`text-aloud` Literata; all other blocks Geist
   `text-body`. Invented blocks additionally end with a `text-meta` ink-faint line:
   "invented — nothing stands behind this."
3. **Inline mention** — the span in the source hue with the glyph prefixed
   (`§ Strahd's brides`, `◇ the innkeeper's name`); `title`/popover names the source
   in full. The glyph is mandatory; a hue-only inline span is a bug.

Reliability stays off this axis (palette.ts): ⚠ + ink-dim, no hue, ever.

---

## 7. Light theme: shipped

**The gate this section set has been met, and the theme has shipped.** For the record,
the gate was: the light source set passes ≥4.5:1 on paper **and** worst-pair dE ≥ the
incumbent's 29.9/35.0 under the same simulation, and every component reads tokens.

Measured, against exactly that:

| Gate | Required | Daylight |
|---|---|---|
| contrast on paper | ≥ 4.5:1 | **4.50 – 5.37** (all four, on all three ground steps) |
| worst pair, deuteranopia | ≥ 29.9 | **42.6** (yours/invented) |
| worst pair, protanopia | ≥ 35.0 | **42.2** (book/invented) |
| components read tokens | no hardcoded neutrals | met by the §8 migration |

The hues are a **second searched set** (`#11767e` / `#b74d01` / `#0866d9` / `#b1438b`),
not the dark ones lightened — the dark set fails 3:1 on paper, which is what deferred
this in the first place. Each keeps its family so nothing has to be re-learned.

**What it cost.** On black the sources carried 7.76–9.17. On paper they carry
4.50–5.37, because a hue still recognisable as green, amber, blue or rose bottoms out
around 5.4 against this ground before it turns to mud. That is above the floor and
nowhere near the old headroom: `yours` at 4.50 on ground is the tightest token in the
product, and darkening the ground breaks it. The consequence is that §6's redundant
non-colour channels are now load-bearing rather than merely principled — a reader who
cannot use the hues loses less than a reader on the dark theme did, because the hues
themselves are doing proportionally less.

**The dark theme is not deleted, it is unshipped.** Its values are in `globals.css`
history and in the Figma file as a second variable mode (`Dark (original)`), and every
screen can be flipped to it. Bringing it back is a token swap plus revisiting the
floors in `hues.test.ts`, which assert light-theme values and say so.

**There is still no brand accent token.** A fifth hue was searched for; the best
tasteful candidate reached only dE 28.0 against the four sources, because the wheel is
full at green/amber/blue/rose. An accent (`#7a1f3d`) exists for brand surfaces — logo,
marketing, landing — and lives in Figma until there is a surface to put it on. It is
deliberately absent from `globals.css`: a token here would be borrowed by a component
within the week, and then a hue would be naming something other than a source.

---

## 8. Per-screen change list (work top to bottom)

**0. Foundation** — `globals.css` (§2 tokens, body, lit-edge utility, chrome-ladder
utilities), `layout.tsx` (add Literata), `palette.ts` (retarget SOURCE/CHROME to
tokens; keep the comment), codemod radii and type steps. Everything after is
per-screen application.

1. **Library** (548 sections; worst offender) — panel width; rows 32px `text-ui`;
   delete per-row hairlines, keep one `line` rule between chapters; sticky chapter
   headers (`bg-surface` + lit edge); chapter-tick scroll rail; `/` focuses filter;
   rows with DM/table/model annotations get the §6 row edge; selected row = chrome
   ladder, not a hue.
2. **Section reader** (`s/[id]`, shared by Library/Told links) — reading layout:
   42rem Literata `text-canon` column, provenance rail with citation + ⚠ sidenotes,
   read-aloud passages as §6 book blocks at `text-aloud`, illustrations per §5.
3. **Play** — full width; running order rows on the chrome ladder (selected = fill +
   weight); read-aloud in book grammar; every model contribution rendered in invented
   grammar before the DM can speak it; the screen's one primary action gets the
   chrome fill.
4. **Prep** — full-width working layout, internal columns on the 4px grid;
   `GenerationCard` output is invented-grammar blocks until accepted as yours
   (then re-marked ✎ yours — the transition is the product's whole point made
   visible); primary = Generate, once.
5. **Told** — reading layout; every told item is a §6 block with its source edge;
   timestamps `text-meta` mono in the rail.
6. **Party (DM)** — panel width; 44px roster rows; portraits `rounded-md`; stats in
   mono `tabular-nums`; no source hues anywhere on this screen unless a fact is
   being attributed.
7. **Map** (`m/[id]`) — full width; pins are chrome (ink on ground ladder), selection
   via ladder; a pin only takes a source hue when it *marks a source claim* (e.g. an
   invented location is `◇` + rose pin); labels `text-label`.
8. **Setup / Settings** — panel width; form labels `text-label` ink-dim; inputs
   `bg-surface` with focus ring per §3; destructive actions are ink + ⚠ confirmation,
   never red (red is nobody's hue, but a fifth hue is still a hue — contrast + ⚠).
9. **Player: Your table + Party** — panel width, 44px rows (phones); identical tokens,
   restricted content; the player's one primary action chrome-filled.
10. **Player: Log** — panel width; each entry in §6 row grammar (this is where the
    promise faces players); timestamps mono `text-meta`.
11. **Player: What we know** — the promise's proving ground: search input with §3
    focus ring; every result carries full §6 grammar; book-derived entries render
    their quoted text in Literata with citations; model-derived entries are
    unmissably ◇/dashed/rose.

`/lab` inherits tokens only; its dense layout is out of scope.

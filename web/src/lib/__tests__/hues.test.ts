import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { describe, expect, it } from 'vitest'

/**
 * The four source hues, measured rather than asserted.
 *
 * THIS TEST EXISTS BECAUSE THE MEASUREMENT WAS WRONG ONCE. Three designers
 * each proposed moving a hue for colour blindness and all three were overruled
 * on a simulation run against colours the product did not use — emerald-500
 * and amber-400, while the app was painted in emerald-300 and amber-200. What
 * actually shipped had a worst pair of dE 8.8: `yours` against `invented`,
 * the DM's own material against a model's invention.
 *
 * A number in a comment cannot fail. This can.
 */

const CSS = readFileSync(join(process.cwd(), 'src/app/globals.css'), 'utf8')

function token(name: string): [number, number, number] {
  const found = CSS.match(new RegExp(`--color-${name}:\\s*#([0-9a-f]{6})`, 'i'))
  if (!found) throw new Error(`no --color-${name} in globals.css`)
  const hex = found[1]
  return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16)) as [number, number, number]
}

const linear = (c: number) => {
  const v = c / 255
  return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
}
const encode = (c: number) => {
  const v = Math.max(0, Math.min(1, c))
  return v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055
}

/** Viénot 1999 simulation of the two common colour blindnesses. */
function simulate(rgb: number[], kind: 'deuter' | 'protan'): number[] {
  const [r, g, b] = rgb.map(linear)
  const m =
    kind === 'deuter'
      ? [[0.625, 0.375, 0], [0.7, 0.3, 0], [0, 0.3, 0.7]]
      : [[0.567, 0.433, 0], [0.558, 0.442, 0], [0, 0.242, 0.758]]
  return m.map((row) => Math.round(encode(row[0] * r + row[1] * g + row[2] * b) * 255))
}

function lab(rgb: number[]): [number, number, number] {
  const [r, g, b] = rgb.map(linear)
  const X = 0.4124 * r + 0.3576 * g + 0.1805 * b
  const Y = 0.2126 * r + 0.7152 * g + 0.0722 * b
  const Z = 0.0193 * r + 0.1192 * g + 0.9505 * b
  const f = (t: number) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116)
  return [116 * f(Y) - 16, 500 * (f(X / 0.9505) - f(Y)), 200 * (f(Y) - f(Z / 1.089))]
}

const distance = (a: number[], b: number[]) => {
  const [l1, a1, b1] = lab(a)
  const [l2, a2, b2] = lab(b)
  return Math.hypot(l1 - l2, a1 - a2, b1 - b2)
}

const luminance = (c: number[]) =>
  0.2126 * linear(c[0]) + 0.7152 * linear(c[1]) + 0.0722 * linear(c[2])

const contrast = (a: number[], b: number[]) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

const SOURCES = ['book', 'yours', 'table', 'invented'] as const

/** Every surface a source or a word can land on.
 *
 *  `overlay` IS THE STRICT CASE, and only since the move to paper. The body
 *  wash runs the ground up into white at the top of the page, and on paper the
 *  brightest point is the WORST case for dark text — the exact inverse of the
 *  dark theme, where the wash could only ever help. Measuring the ground alone
 *  would pass a token that fails where the page is brightest.
 */
const SURFACES = ['ground', 'surface', 'overlay'] as const

/** The separation floor, unchanged by the theme. Below about 20 a pair starts
 *  reading as one colour; the palette this replaced sat at 8.8, and the paper
 *  set measures 42.2. */
const SEPARATION = 25

/** The contrast floor — and the one number the move to paper cost.
 *
 *  THIS ASSERTION USED TO BE `> 7`. On a near-black ground the four sources
 *  carried 7.76–9.17 and cleared it with room to spare. Paper cannot: a hue
 *  still recognisable as green, amber, blue or rose bottoms out around 5.4
 *  against this ground before it turns to mud. The floor is now WCAG AA for
 *  normal text and the shipped tokens sit at 4.50–5.37 — above it, with none
 *  of the old headroom. `yours` at 4.50 on ground is the tightest token in the
 *  product.
 *
 *  LOWERING THIS AGAIN IS NOT A FIX. It is the whole trade of the light theme,
 *  written down once so the next person meets it deliberately. If a token
 *  fails, move the token.
 */
const TEXT_FLOOR = 4.5

describe('the four source hues', () => {
  it('every pair stays apart under deuteranopia and protanopia', () => {
    for (const kind of ['deuter', 'protan'] as const) {
      for (let i = 0; i < SOURCES.length; i++) {
        for (let j = i + 1; j < SOURCES.length; j++) {
          const d = distance(simulate(token(SOURCES[i]), kind), simulate(token(SOURCES[j]), kind))
          expect(
            d,
            `${SOURCES[i]} vs ${SOURCES[j]} under ${kind}anopia is dE ${d.toFixed(1)}`,
          ).toBeGreaterThan(SEPARATION)
        }
      }
    }
  })

  it('each one is readable on every surface it can land on', () => {
    for (const source of SOURCES) {
      for (const surface of SURFACES) {
        const c = contrast(token(source), token(surface))
        expect(c, `${source} on ${surface} is ${c.toFixed(2)}`).toBeGreaterThanOrEqual(TEXT_FLOOR)
      }
    }
  })

  it('the ink ladder clears the text floor on every surface', () => {
    // `ink-faint` is the dimmest thing allowed to carry words. The first paper
    // draft put it at #7a7266, which measured 4.15 on ground and failed here.
    for (const ink of ['ink', 'ink-dim', 'ink-faint'] as const) {
      for (const surface of SURFACES) {
        const c = contrast(token(ink), token(surface))
        expect(c, `${ink} on ${surface} is ${c.toFixed(2)}`).toBeGreaterThanOrEqual(TEXT_FLOOR)
      }
    }
  })

  it('the ground ladder still climbs', () => {
    // Elevation is lightness, and on paper it runs upward into white. Two
    // steps collapsed in the first draft — surface and overlay were both
    // #ffffff, which left a popover indistinguishable from the panel under it.
    const steps = SURFACES.map((s) => luminance(token(s)))
    for (let i = 1; i < steps.length; i++) {
      expect(steps[i], `${SURFACES[i]} is not lighter than ${SURFACES[i - 1]}`).toBeGreaterThan(
        steps[i - 1],
      )
    }
  })

  it('the theme is light, and says so', () => {
    // A guard, not a preference. Every floor above is written for dark text on
    // a pale ground; flipping the palette back to dark without revisiting them
    // would leave the assertions measuring the wrong thing, which is the exact
    // failure this file was written to catch.
    expect(luminance(token('ground'))).toBeGreaterThan(luminance(token('ink')))
  })
})

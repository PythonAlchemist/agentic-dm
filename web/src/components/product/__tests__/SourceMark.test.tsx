// @vitest-environment jsdom
/**
 * The promise, in the smallest component that carries it.
 */
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { SourceMark } from '@/components/product/SourceMark'

describe('a source mark', () => {
  it('names its source in words, not only in colour', () => {
    render(<SourceMark source="book" />)
    expect(screen.getByText(/BOOK/)).toBeTruthy()
  })

  it('carries a glyph as well, so colour is never the only channel', () => {
    const { container } = render(<SourceMark source="table" />)
    expect(container.textContent).toContain('❝')
    expect(container.textContent).toContain('TABLE')
  })

  it('refuses to render the invented mark, which is the DM\'s alone', () => {
    // backend/player/reader.py:130 nulls `invented` for players and says why:
    // authorship is "corrosive to the person playing". If a payload ever
    // carries it anyway, the component must not be the thing that shows it.
    // @ts-expect-error deliberately outside the union
    const { container } = render(<SourceMark source="invented" />)
    expect(container.textContent).toBe('')
  })
})

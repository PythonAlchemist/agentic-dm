// @vitest-environment jsdom
/**
 * The shared memory, reachable from wherever you are.
 */
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/components/product/WhatWeKnow', () => ({
  WhatWeKnow: () => <div>what we know panel</div>,
}))

import { AskOverlay } from '@/components/product/AskOverlay'

describe('the ask overlay', () => {
  it('is closed until asked for', () => {
    render(<AskOverlay campaign="p13-home" />)
    expect(screen.queryByText('what we know panel')).toBeNull()
  })

  it('opens on its keyboard gesture and closes on escape', () => {
    render(<AskOverlay campaign="p13-home" />)
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    expect(screen.getByText('what we know panel')).toBeTruthy()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByText('what we know panel')).toBeNull()
  })

  it('also opens on ctrl, because not every table is on a Mac', () => {
    render(<AskOverlay campaign="p13-home" />)
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    expect(screen.getByText('what we know panel')).toBeTruthy()
  })

  it('says it quotes rather than generates', () => {
    render(<AskOverlay campaign="p13-home" />)
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    // The panel's own promise, on its face: /api/table/ask has no model in the
    // loop, and a player should be able to see that without being told.
    expect(screen.getByText(/quoted, not generated/i)).toBeTruthy()
  })
})

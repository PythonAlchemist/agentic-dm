// @vitest-environment jsdom
/**
 * The shared memory, reachable from wherever you are.
 */
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

// A REAL INPUT AND BUTTON, NOT A BARE DIV -- QA finding 15 is about focus
// landing somewhere and Tab staying inside the panel, neither of which a
// contentless mock could exercise. `WhatWeKnow`'s own retrieval behaviour is
// covered by its own module; this file only needs its SHAPE (an input plus a
// button) to stand in for it.
vi.mock('@/components/product/WhatWeKnow', () => ({
  WhatWeKnow: () => (
    <div>
      what we know panel
      <input aria-label="ask" />
      <button>look it up</button>
    </div>
  ),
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

  // FINDING 15: the panel was a plain `<div>` -- no `role`, no `aria-modal`,
  // no label -- so a screen reader had no idea anything had opened.
  it('announces itself as a labelled dialog', () => {
    render(<AskOverlay campaign="p13-home" />)
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    const dialog = screen.getByRole('dialog', { name: /what we know/i })
    expect(dialog.getAttribute('aria-modal')).toBe('true')
  })

  // FINDING 15: `⌘K` opened the panel and left focus on `<body>` -- a
  // keyboard user had to reach for the mouse right after using a keyboard
  // shortcut to get there.
  it('moves focus into the question input on open', () => {
    render(<AskOverlay campaign="p13-home" />)
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    expect(document.activeElement).toBe(screen.getByLabelText('ask'))
  })

  // FINDING 15: closing returned focus to nothing in particular. A keyboard
  // user who opened the overlay from some button should land back on it.
  it('returns focus to whatever opened it, on close', () => {
    render(
      <div>
        <button>opener</button>
        <AskOverlay campaign="p13-home" />
      </div>,
    )
    const opener = screen.getByRole('button', { name: 'opener' })
    opener.focus()
    expect(document.activeElement).toBe(opener)
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    expect(document.activeElement).not.toBe(opener)
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(document.activeElement).toBe(opener)
  })

  // A focus trap fell out cleanly alongside the rest of this fix: Tab from
  // the panel's last focusable element wraps back to its first, rather than
  // walking off the edge into the room behind the overlay.
  it('traps Tab within the panel instead of leaking to the page behind it', () => {
    render(<AskOverlay campaign="p13-home" />)
    fireEvent.keyDown(window, { key: 'k', metaKey: true })
    const dialog = screen.getByRole('dialog')
    const close = screen.getByRole('button', { name: 'close' })
    close.focus()
    expect(document.activeElement).toBe(close)
    fireEvent.keyDown(dialog, { key: 'Tab' })
    // The input comes right after "close" in DOM order (the input sits
    // inside the mocked `WhatWeKnow`, mounted below the header), so a
    // forward Tab from the LAST element wraps to the FIRST rather than
    // escaping the dialog. Exercise the wrap the other direction, which
    // does not depend on how many focusable elements sit in between.
    const focusable = dialog.querySelectorAll('a[href], button, input, textarea, select')
    const first = focusable[0] as HTMLElement
    const last = focusable[focusable.length - 1] as HTMLElement
    last.focus()
    fireEvent.keyDown(dialog, { key: 'Tab' })
    expect(document.activeElement).toBe(first)
    first.focus()
    fireEvent.keyDown(dialog, { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(last)
  })
})

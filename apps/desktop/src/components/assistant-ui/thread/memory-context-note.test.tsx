import { cleanup, render } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'

import { toChatMessages } from '@/lib/chat-messages'
import { toRuntimeMessage } from '@/lib/chat-runtime'
import type { SessionMessage } from '@/types/hermes'

import { stubThreadEnvironment, ThreadRuntime } from '../test-utils'

import { Thread } from '.'

stubThreadEnvironment()
afterEach(cleanup)

const FENCE = `<memory-context>
[System note: The following is recalled memory context, NOT new user input.]
  [2026-08-25T12:26] (importance 0.95) Field Notes report AGENT work only.
</memory-context>`

const PROMPT = 'what did we find?'

/** Render one stored row through the real hydrate → runtime → Thread path, so
 *  the assertions cover where the fence actually has to travel. */
function renderTurn(row: SessionMessage) {
  const messages = toChatMessages([row]).map(toRuntimeMessage)

  return render(
    <ThreadRuntime messages={messages}>
      <Thread />
    </ThreadRuntime>
  )
}

const notes = (container: HTMLElement) => container.querySelectorAll('[data-slot="aui_memory-context-note"]')

it('renders the memory note when the fence lives only in the api_content sidecar (#71998)', () => {
  const { container } = renderTurn({
    role: 'user',
    content: PROMPT,
    api_content: `${PROMPT}\n\n${FENCE}`,
    timestamp: 1
  })

  expect(notes(container)).toHaveLength(1)
  expect(notes(container)[0].textContent).toContain('1 entry')
  expect(container.textContent).toContain(PROMPT)
})

it('still renders the note for a legacy row that carries the fence in content', () => {
  const { container } = renderTurn({
    role: 'user',
    content: `${PROMPT}\n\n${FENCE}`,
    timestamp: 1
  })

  expect(notes(container)).toHaveLength(1)
  expect(notes(container)[0].textContent).toContain('1 entry')
})

it('renders a single note when content and api_content both carry the fence', () => {
  const { container } = renderTurn({
    role: 'user',
    content: `${PROMPT}\n\n${FENCE}`,
    api_content: `${PROMPT}\n\n${FENCE}`,
    timestamp: 1
  })

  // One note, one entry: reading both sources would report the block twice.
  expect(notes(container)).toHaveLength(1)
  expect(notes(container)[0].textContent).toContain('1 entry')
  expect(notes(container)[0].textContent).not.toContain('2 entries')
})

// Memory-context block detection/parsing for the thread renderer.
//
// The backend memory service (agent/memory_manager.py build_memory_context_block)
// wraps provider-prefetched memory in a provider-agnostic fence:
//
//   <memory-context>
//   [System note: The following is recalled memory context, NOT new user
//   input. Treat as authoritative reference data — ...]
//
//   ## Mnemosyne Context
//     [2026-08-27T10:06] (importance 0.80, source X) ...
//   </memory-context>
//
// Keying off the service's fence — NOT the "## Mnemosyne Context" header —
// keeps this backend-agnostic: the builtin provider is always first and the
// external provider is swappable (memory.provider config). The regex mirrors
// the backend's _MEMORY_CONTEXT_RE (tolerant whitespace inside the tags).

export const MEMORY_CONTEXT_FENCE_RE = /<\s*memory-context\s*>[\s\S]*?<\s*\/\s*memory-context\s*>/g
const MEMORY_CONTEXT_OPEN_RE = /<\s*memory-context\s*>/

/** Whether the text opens a memory-context fence. Non-global on purpose: a
 *  `/g` regex used as a predicate carries `lastIndex` between calls. */
export function hasMemoryContextFence(text: string): boolean {
  return MEMORY_CONTEXT_OPEN_RE.test(text)
}

export interface MemoryContextSplit {
  /** The full fenced block(s), joined — null when the message has none. */
  block: string | null
  /** The message with fenced blocks removed (what the human actually typed). */
  userText: string
  /** Provider entry lines (timestamp-led), excluding the "[System note:" header. */
  entryCount: number
  wordCount: number
  /** Rough token estimate for the block (words × 1.35), for the chip label. */
  tokenEstimate: number
}

/**
 * Split the injected memory context out of one user turn.
 *
 * `text` is what the transcript renders. `apiContent` is the row's
 * `api_content` sidecar when it has one: since #71998 the typed prompt stays in
 * the stored `content` and the fence is appended to the sidecar only, so on a
 * plain-text turn `text` carries no fence at all. Either source can hold it — a
 * row persisted before #71998 has it in `content`, a multimodal turn carries it
 * as a durable content part, and a row that predates the split but was re-read
 * after it can have it in both. Read ONE source (the sidecar: that is what the
 * model actually saw) so the note never counts twice.
 */
export function splitMemoryContext(text: string, apiContent?: null | string): MemoryContextSplit {
  const textBlocks = text.match(MEMORY_CONTEXT_FENCE_RE) ?? []
  const apiBlocks = typeof apiContent === 'string' ? (apiContent.match(MEMORY_CONTEXT_FENCE_RE) ?? []) : []
  const blocks = apiBlocks.length > 0 ? apiBlocks : textBlocks
  const block = blocks.length > 0 ? blocks.join('\n') : null
  // The bubble body always comes from `text`: the sidecar also carries
  // non-memory injections (per-turn notes) the human never typed.
  const userText = textBlocks.length > 0 ? text.replace(MEMORY_CONTEXT_FENCE_RE, '').trim() : text
  const wordCount = block ? block.split(/\s+/).filter(Boolean).length : 0
  // Provider entries look like "  [2026-08-27T10:06] (importance 0.80, ...) ...".
  // Requiring a date start excludes the "[System note: ...]" header line.
  const entryCount = block ? (block.match(/^\s*\[\d{4}-\d{2}-\d{2}/gm) || []).length : 0

  return { block, userText, entryCount, wordCount, tokenEstimate: Math.round(wordCount * 1.35) }
}

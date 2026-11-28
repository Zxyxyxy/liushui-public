import type { ChatArtifact, ChatMessage } from './api'

export type ConversationFile = ChatArtifact & { key: string; ordinal: number }
export type FilePanelState = { initialized: boolean; known: string[]; selected: string; open: boolean }
export const emptyFilePanel = (): FilePanelState => ({ initialized: false, known: [], selected: '', open: false })

/** Only explicit tool results become files. Ordinary replies and uploads stay in the conversation. */
export function conversationFiles(messages: ChatMessage[]): ConversationFile[] {
  const files = new Map<string, ConversationFile>()
  messages.forEach((message, messageIndex) => {
    if (message.role !== 'assistant') return
    message.artifacts?.forEach((artifact, artifactIndex) => {
      if (!artifact.output.trim()) return
      const key = artifact.output_id || `message-${messageIndex}-result-${artifactIndex}`
      files.set(key, { ...artifact, key, ordinal: files.get(key)?.ordinal ?? files.size + 1 })
    })
  })
  return [...files.values()]
}

/** History primes the file list silently. Only a newly received result opens the desktop panel. */
export function syncFilePanel(state: FilePanelState, files: ConversationFile[], autoOpen: boolean): FilePanelState {
  const keys = files.map((file) => file.key)
  const latest = keys.at(-1) ?? ''
  if (!state.initialized) return { initialized: true, known: keys, selected: latest, open: false }
  const added = keys.filter((key) => !state.known.includes(key))
  const selected = added.at(-1) ?? (keys.includes(state.selected) ? state.selected : latest)
  const open = !!latest && (state.open || (added.length > 0 && autoOpen))
  if (selected === state.selected && open === state.open && keys.join('\u001f') === state.known.join('\u001f')) return state
  return { initialized: true, known: keys, selected, open }
}

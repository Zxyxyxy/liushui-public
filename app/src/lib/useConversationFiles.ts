import { useEffect, useMemo, useState } from 'react'
import type { ChatArtifact, ChatMessage } from './api'
import { conversationFiles, emptyFilePanel, syncFilePanel } from './conversationFiles'

export function useConversationFiles(messages: ChatMessage[], ready: boolean, wide: boolean) {
  const files = useMemo(() => ready ? conversationFiles(messages) : [], [messages, ready])
  const [state, setState] = useState(emptyFilePanel)
  useEffect(() => {
    setState((current) => ready ? syncFilePanel(current, files, wide) : emptyFilePanel())
  }, [files, ready, wide])
  const active = files.find((file) => file.key === state.selected) ?? files.at(-1)
  return {
    files,
    active,
    open: ready && !!active && state.open,
    close: () => setState((current) => ({ ...current, open: false })),
    toggle: () => setState((current) => ({ ...current, open: !current.open })),
    select: (key: string) => setState((current) => ({ ...current, selected: key, open: true })),
    preview: (artifact: ChatArtifact) => {
      const file = files.findLast((item) => artifact.output_id
        ? item.output_id === artifact.output_id
        : item.output === artifact.output && item.skill_id === artifact.skill_id)
      if (file) setState((current) => ({ ...current, selected: file.key, open: true }))
    },
  }
}

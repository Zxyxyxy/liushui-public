import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { SCENES, SCENE_MAP } from '../data/scenes'
import { SCENE_CHAT, SCENE_ORDER } from '../data/sceneChat'
import type { SceneId } from '../data/types'

type PublicScene = { id: SceneId; name: string; short: string; tagline: string; icon: string; enabled: boolean; sort: number; greeting: string; samples: string[]; placeholder: string; version: number; skill_order: string[] }
const Ctx = createContext<{ version: number; reload: () => Promise<void> }>({ version: 0, reload: async () => {} })

export function SceneCatalogProvider({ children }: { children: ReactNode }) {
  const [version, setVersion] = useState(0)
  const reload = async () => {
    try {
      const response = await fetch(`${import.meta.env.VITE_API_BASE_URL || '/api'}/scenes`)
      const data = await response.json() as { success: boolean; items: PublicScene[] }
      if (!response.ok || !data.success || !Array.isArray(data.items)) return
      const ordered = data.items.filter(s => !!SCENE_MAP[s.id]).sort((a, b) => a.sort - b.sort)
      for (const item of ordered) {
        Object.assign(SCENE_MAP[item.id], { name: item.name, short: item.short, tagline: item.tagline, icon: item.icon, enabled: item.enabled, skillOrder: item.skill_order })
        Object.assign(SCENE_CHAT[item.id], { greeting: item.greeting, samples: item.samples, placeholder: item.placeholder })
      }
      SCENES.sort((a, b) => ordered.findIndex(s => s.id === a.id) - ordered.findIndex(s => s.id === b.id))
      SCENE_ORDER.splice(0, SCENE_ORDER.length, ...ordered.map(s => s.id))
      setVersion(v => v + 1)
    } catch { /* Keep the bundled defaults while the API is unavailable. */ }
  }
  useEffect(() => {
    void reload()
    const onFocus = () => { void reload() }
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [])
  return <Ctx.Provider value={{ version, reload }}>{children}</Ctx.Provider>
}

export function useSceneCatalog() { return useContext(Ctx) }

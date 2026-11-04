import { useEffect, useState } from 'react'
import { Navigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../store/AuthContext'
import { wsApi } from '../lib/api'
import { isSceneId } from '../data/sceneChat'

/** 场景页记下的「上次用的工作台」，导航上点「工作台」时回到它 */
export const LAST_SCENE_KEY = 'liushui.scene.last'

function lastScene(): string {
  try {
    const v = localStorage.getItem(LAST_SCENE_KEY)
    return v && isSceneId(v) ? v : 'job'
  } catch {
    return 'job'
  }
}

/**
 * /workspace：导航上的「工作台」入口，也兼容旧链接。
 * 带 ?id= 的按那个工作台的类型跳到对应场景，?target= 原样带过去（打开那条记录）；
 * 不带的回到上次用的那个工作台，第一次来是求职。
 */
export function WorkspaceRedirect() {
  const { user, ready } = useAuth()
  const [params] = useSearchParams()
  const id = params.get('id')
  const target = params.get('target')
  const [to, setTo] = useState<string | null>(null)

  useEffect(() => {
    if (!ready) return
    const tail = target ? `?target=${encodeURIComponent(target)}` : ''
    if (!user || !id) { setTo(`/s/${lastScene()}${tail}`); return }
    let alive = true
    wsApi.list().then((list) => {
      if (alive) setTo(`/s/${list?.find((w) => w.id === id)?.kind ?? lastScene()}${tail}`)
    })
    return () => { alive = false }
  }, [ready, user, id, target])

  return to ? <Navigate to={to} replace /> : null
}

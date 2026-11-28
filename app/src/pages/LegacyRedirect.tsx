import { Navigate, useLocation, useParams, useSearchParams } from 'react-router-dom'

/**
 * 旧地址统一跳到工作台（/workspace）对应的位置，旧的分享链接、收藏、浏览器历史都不会失效：
 *   /chat              → /workspace
 *   /chat/:id          → /workspace?thread=:id
 *   /s/:scene?thread=  → /workspace?scene=:scene&thread=
 *   /v2?...            → /workspace?...（副本 demo 已扶正）
 *   /demo/:scene       → /workspace?scene=:scene
 * 路由 state（首页带的那句话、工具详情带的工具）原样带过去。
 */
export function LegacyRedirect() {
  const { threadId, scene } = useParams()
  const [params] = useSearchParams()
  const loc = useLocation()
  const q = new URLSearchParams(params)
  if (threadId) q.set('thread', threadId)
  if (scene && !q.has('thread')) q.set('scene', scene)
  const s = q.toString()
  return <Navigate to={`/workspace${s ? `?${s}` : ''}`} state={loc.state} replace />
}

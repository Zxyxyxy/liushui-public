import { useEffect, useState } from 'react'
import type { Post } from '../data/types'
import { postApi } from './api'
import { useAuth } from '../store/AuthContext'

/**
 * 从服务端取一组帖子。登录状态变了会重取（「我赞过 / 收藏过」跟着账号走）。
 * posts 为 null 表示还在加载；failed 表示取不到。
 */
export function usePosts(q: Parameters<typeof postApi.list>[0] = {}) {
  const { user, ready } = useAuth()
  const [posts, setPosts] = useState<Post[] | null>(null)
  const [failed, setFailed] = useState(false)
  const key = JSON.stringify(q)

  useEffect(() => {
    if (!ready) return
    let alive = true
    setFailed(false)
    postApi.list(q).then((r) => {
      if (!alive) return
      if (r) setPosts(r)
      else { setPosts([]); setFailed(true) }
    })
    return () => { alive = false }
  }, [key, user?.id, ready]) // eslint-disable-line react-hooks/exhaustive-deps

  return { posts, failed, setPosts }
}

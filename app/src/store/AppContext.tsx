import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import type { LedgerEntry } from '../data/types'
import { fetchCredits, postApi, wsApi } from '../lib/api'
import { useAuth } from './AuthContext'

const STORAGE_KEY = 'liushui.v1'

// 工作台、运行记录、帖子的点赞收藏都在服务端（跟账号走），浏览器里只留工具收藏
interface Persisted {
  favorites: string[]
}

const INITIAL: Persisted = {
  favorites: [],
}

/** 旧版存在浏览器里的帖子点赞、收藏：登录后迁到账号下一次 */
const LEGACY_MARKS_KEY = 'liushui.posts.legacy'
const MARKS_MIGRATED_KEY = 'liushui.posts.migrated'

/** 旧版存在浏览器里的工作台数据：登录后搬到账号下一次，然后从浏览器删掉 */
const LEGACY_KEY = 'liushui.ws.legacy'
const MIGRATED_KEY = 'liushui.ws.migrated'

export interface Toast {
  id: number
  text: string
  tone: 'ok' | 'info' | 'warn'
}

interface AppValue extends Persisted {
  /** 积分以服务端账本为准：这里只是展示用的副本，不在前端加减 */
  credits: number
  spent: number
  ledger: LedgerEntry[]
  /** 重新向服务端取一次余额和流水（运行、退款之后调用） */
  refreshCredits: () => Promise<void>
  toggleFavorite: (toolId: string) => void
  isFavorite: (toolId: string) => boolean
  reset: () => void
  toasts: Toast[]
  toast: (text: string, tone?: Toast['tone']) => void
}

const Ctx = createContext<AppValue | null>(null)

function load(): Persisted {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return INITIAL
    const parsed = JSON.parse(raw) as Record<string, unknown>
    // 旧版的工作台数据先单独存起来：下面会把 STORAGE_KEY 改写成只含偏好的新格式，
    // 而用户可能还没登录，要等登录后才能搬到账号下
    if (Array.isArray(parsed.workspaces) || Array.isArray(parsed.runs)) {
      if (!localStorage.getItem(LEGACY_KEY)) {
        localStorage.setItem(LEGACY_KEY, JSON.stringify({ workspaces: parsed.workspaces, runs: parsed.runs }))
      }
    }
    // 旧版的帖子点赞、收藏同理：先单独存起来，登录后迁到账号
    const liked = Array.isArray(parsed.likedPosts) ? parsed.likedPosts : []
    const saved = Array.isArray(parsed.savedPosts) ? parsed.savedPosts : []
    if ((liked.length || saved.length) && !localStorage.getItem(LEGACY_MARKS_KEY)) {
      localStorage.setItem(LEGACY_MARKS_KEY, JSON.stringify({ liked, saved }))
    }
    return {
      favorites: Array.isArray(parsed.favorites) ? (parsed.favorites as string[]) : [],
    }
  } catch {
    return INITIAL
  }
}

export function AppProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const [state, setState] = useState<Persisted>(load)
  const [toasts, setToasts] = useState<Toast[]>([])
  const [credits, setCredits] = useState(0)
  const [spent, setSpent] = useState(0)
  const [ledger, setLedger] = useState<LedgerEntry[]>([])

  const refreshCredits = useCallback(async () => {
    const info = await fetchCredits()
    if (!info) return
    setCredits(info.balance)
    setSpent(info.spent)
    setLedger(
      info.ledger.map((l) => ({
        id: l.id,
        date: l.date,
        title: l.title,
        amount: l.amount,
        kind: l.amount > 0 ? ('earn' as const) : ('spend' as const),
      })),
    )
  }, [])

  // 登录、换账号、退出：余额跟着账号走。退出后清零，不留上一个人的余额
  useEffect(() => {
    if (!user) {
      setCredits(0)
      setSpent(0)
      setLedger([])
      return
    }
    refreshCredits()
  }, [user?.id, refreshCredits]) // eslint-disable-line react-hooks/exhaustive-deps

  // 旧版浏览器工作台：登录后把用户自己保存过的记录搬到账号下（演示数据由服务端过滤掉），只做一次
  useEffect(() => {
    if (!user) return
    let payload: Record<string, unknown> | null = null
    try {
      if (localStorage.getItem(MIGRATED_KEY) === user.id) return
      const raw = localStorage.getItem(LEGACY_KEY)
      payload = raw ? (JSON.parse(raw) as Record<string, unknown>) : null
    } catch { /* ignored */ }
    const done = () => {
      try { localStorage.setItem(MIGRATED_KEY, user.id); localStorage.removeItem(LEGACY_KEY) } catch { /* ignored */ }
    }
    if (!payload) { done(); return }
    wsApi.importLocal(payload).then((r) => {
      if (!r) return   // 失败就下次再试，不标记
      done()
      if (r.todos + r.runs > 0) toast(`已把浏览器里的 ${r.todos} 条待办、${r.runs} 条运行记录搬到你的账号下`, 'info')
    })
  }, [user?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  // 旧版浏览器里的帖子点赞、收藏：登录后迁到账号下，只做一次
  useEffect(() => {
    if (!user) return
    let marks: { liked?: string[]; saved?: string[] } | null = null
    try {
      if (localStorage.getItem(MARKS_MIGRATED_KEY) === user.id) return
      const raw = localStorage.getItem(LEGACY_MARKS_KEY)
      marks = raw ? JSON.parse(raw) : null
    } catch { /* ignored */ }
    const done = () => {
      try { localStorage.setItem(MARKS_MIGRATED_KEY, user.id); localStorage.removeItem(LEGACY_MARKS_KEY) } catch { /* ignored */ }
    }
    if (!marks) { done(); return }
    postApi.importLocal(marks.liked ?? [], marks.saved ?? []).then((r) => { if (r) done() })
  }, [user?.id])

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
    } catch {
      /* 隐私模式下写入失败不影响使用 */
    }
  }, [state])

  const toast = useCallback((text: string, tone: Toast['tone'] = 'ok') => {
    const id = Date.now() + Math.random()
    setToasts((t) => [...t, { id, text, tone }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3200)
  }, [])

  const toggleFavorite = useCallback(
    (toolId: string) => {
      setState((s) => {
        const has = s.favorites.includes(toolId)
        toast(has ? '已取消收藏' : '已加入收藏', has ? 'info' : 'ok')
        return {
          ...s,
          favorites: has ? s.favorites.filter((f) => f !== toolId) : [toolId, ...s.favorites],
        }
      })
    },
    [toast],
  )

  const isFavorite = useCallback((toolId: string) => state.favorites.includes(toolId), [state.favorites])

  const reset = useCallback(() => {
    setState(INITIAL)
    toast('本地偏好已重置', 'info')
  }, [toast])

  const value = useMemo<AppValue>(
    () => ({
      ...state,
      credits,
      spent,
      ledger,
      refreshCredits,
      toggleFavorite,
      isFavorite,
      reset,
      toasts,
      toast,
    }),
    [
      state,
      credits,
      spent,
      ledger,
      refreshCredits,
      toggleFavorite,
      isFavorite,
      reset,
      toasts,
      toast,
    ],
  )

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useApp(): AppValue {
  const v = useContext(Ctx)
  if (!v) throw new Error('useApp 必须在 AppProvider 内使用')
  return v
}

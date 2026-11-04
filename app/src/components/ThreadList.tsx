import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useApp } from '../store/AppContext'
import { useAuth } from '../store/AuthContext'
import { deleteThread, renameThread, type ChatThread } from '../lib/api'

/** 按最近更新时间分组：今天 / 昨天 / 近 7 天 / 更早 */
function groupThreads(list: ChatThread[]): { label: string; items: ChatThread[] }[] {
  const dayStart = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const today = dayStart(new Date())
  const groups = [
    { label: '今天', items: [] as ChatThread[] },
    { label: '昨天', items: [] as ChatThread[] },
    { label: '近 7 天', items: [] as ChatThread[] },
    { label: '更早', items: [] as ChatThread[] },
  ]
  for (const t of list) {
    const diff = Math.round((today - dayStart(new Date(t.updated_at))) / 86400000)
    groups[diff <= 0 ? 0 : diff === 1 ? 1 : diff <= 7 ? 2 : 3].items.push(t)
  }
  return groups.filter((g) => g.items.length > 0)
}

/**
 * 历史对话列表：新对话按钮 + 按时间分组的会话，条目可重命名、删除。
 * 会话地址由调用方决定（独立对话页是 /chat/:id，场景页是 /s/:scene?thread=:id）。
 */
export function ThreadList({
  threads,
  setThreads,
  activeId,
  pendingTitle,
  hrefOf,
  newHref,
  onNavigate,
  onDeletedActive,
  showNew = true,
}: {
  threads: ChatThread[]
  setThreads: React.Dispatch<React.SetStateAction<ChatThread[]>>
  activeId?: string
  /** 新会话第一条发出、服务端还没回来时的占位标题 */
  pendingTitle: string | null
  hrefOf: (id: string) => string
  newHref: string
  /** 点了某个链接：手机抽屉要收起来 */
  onNavigate?: () => void
  /** 删的是正在看的那个会话 */
  onDeletedActive: () => void
  /** 顶部「新对话」按钮：只列历史时可以不要 */
  showNew?: boolean
}) {
  const { user } = useAuth()
  const { toast } = useApp()

  const [menuId, setMenuId] = useState<string | null>(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [renamingId, setRenamingId] = useState<string | null>(null)
  const [renameValue, setRenameValue] = useState('')
  const renamingRef = useRef<string | null>(null)

  function startRename(t: ChatThread) {
    setMenuId(null)
    renamingRef.current = t.id
    setRenameValue(t.title || '')
    setRenamingId(t.id)
  }

  async function commitRename() {
    const id = renamingRef.current
    if (!id) return   // Enter 之后输入框卸载会再触发一次 blur，这里挡掉
    renamingRef.current = null
    setRenamingId(null)
    const v = renameValue.trim()
    const old = threads.find((t) => t.id === id)
    if (!v || !old || v === old.title) return
    setThreads((prev) => prev.map((t) => (t.id === id ? { ...t, title: v } : t)))
    const r = await renameThread(id, v)
    if (!r.ok) {
      setThreads((prev) => prev.map((t) => (t.id === id ? { ...t, title: old.title } : t)))
      toast(r.error, 'warn')
    }
  }

  function cancelRename() {
    renamingRef.current = null
    setRenamingId(null)
  }

  async function handleDelete(id: string) {
    if (deleting) return
    setDeleting(true)
    const r = await deleteThread(id)
    setDeleting(false)
    setConfirmDeleteId(null)
    if (!r.ok) { toast(r.error ?? '删除失败', 'warn'); return }
    setThreads((prev) => prev.filter((t) => t.id !== id))
    if (id === activeId) onDeletedActive()
  }

  function renderThread(t: ChatThread) {
    const active = t.id === activeId
    const rowCls = `group relative flex items-center rounded-xl transition-colors ${
      active ? 'bg-water-100' : 'hover:bg-water-100/60'
    }`

    if (renamingId === t.id) {
      return (
        <div key={t.id} className={rowCls}>
          <input
            autoFocus
            value={renameValue}
            maxLength={60}
            onChange={(e) => setRenameValue(e.target.value)}
            onBlur={commitRename}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.nativeEvent.isComposing) commitRename()
              else if (e.key === 'Escape') cancelRename()
            }}
            className="mx-1.5 my-1 w-full rounded-lg border border-water-300 bg-white px-2 py-1 text-sm text-ink-900 outline-none"
          />
        </div>
      )
    }

    if (confirmDeleteId === t.id) {
      return (
        <div key={t.id} className={rowCls}>
          <div className="flex w-full items-center justify-between gap-1 px-3 py-2">
            <span className="truncate text-xs text-ink-500">确认删除？</span>
            <div className="flex shrink-0 gap-1">
              <button
                disabled={deleting}
                onClick={() => handleDelete(t.id)}
                className="rounded-lg bg-red-500 px-2 py-0.5 text-[11px] font-semibold text-white transition-opacity hover:bg-red-600 disabled:opacity-50"
              >
                {deleting ? '…' : '删除'}
              </button>
              <button
                onClick={() => setConfirmDeleteId(null)}
                className="rounded-lg bg-ink-100 px-2 py-0.5 text-[11px] font-semibold text-ink-600 transition-colors hover:bg-ink-200"
              >
                取消
              </button>
            </div>
          </div>
        </div>
      )
    }

    return (
      <div key={t.id} className={rowCls}>
        <Link
          to={hrefOf(t.id)}
          onClick={onNavigate}
          className={`min-w-0 flex-1 truncate px-3 py-2 text-sm ${
            active ? 'font-semibold text-water-800' : 'text-ink-700'
          }`}
        >
          {t.title || '新对话'}
        </Link>
        <button
          onClick={() => setMenuId(menuId === t.id ? null : t.id)}
          aria-label="更多操作"
          className={`mr-1.5 shrink-0 rounded-md px-1.5 py-0.5 text-base leading-none text-ink-400 transition-opacity hover:bg-white hover:text-ink-700 focus-visible:opacity-100 ${
            menuId === t.id || active ? 'opacity-100' : 'opacity-100 md:opacity-0 md:group-hover:opacity-100'
          }`}
        >
          ⋯
        </button>
        {menuId === t.id && (
          <>
            <div className="fixed inset-0 z-30" onClick={() => setMenuId(null)} />
            <div className="glass-deep absolute right-1 top-full z-40 mt-1 w-28 overflow-hidden p-1">
              <button
                onClick={() => startRename(t)}
                className="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs text-ink-700 transition-colors hover:bg-water-100/70"
              >
                重命名
              </button>
              <button
                onClick={() => { setMenuId(null); setConfirmDeleteId(t.id) }}
                className="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs text-red-500 transition-colors hover:bg-red-50"
              >
                删除
              </button>
            </div>
          </>
        )}
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col">
      {showNew && <div className="p-3">
        <Link
          to={newHref}
          onClick={onNavigate}
          className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-water-200 bg-white/80 px-3 py-2 text-sm font-medium text-water-700 transition-colors hover:border-water-300 hover:bg-white"
        >
          <span className="text-base leading-none">＋</span> 新对话
        </Link>
      </div>}
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {!user && <p className="px-2 py-3 text-xs text-ink-300">登录后可查看历史对话</p>}
        {user && threads.length === 0 && !pendingTitle && (
          <p className="px-2 py-3 text-xs text-ink-300">暂无历史对话</p>
        )}
        {pendingTitle && !activeId && (
          <div className="mb-1 flex items-center gap-2 rounded-xl bg-water-100 px-3 py-2">
            <span className="min-w-0 flex-1 truncate text-sm font-semibold text-water-800">{pendingTitle}</span>
            <span className="inline-block h-3 w-3 shrink-0 animate-[spin_1s_linear_infinite] rounded-full border-2 border-water-200 border-t-water-500" />
          </div>
        )}
        {groupThreads(threads).map((g) => (
          <div key={g.label} className="mb-2">
            <p className="px-3 pb-1 pt-2 text-[11px] font-semibold text-ink-400">{g.label}</p>
            <div className="space-y-0.5">{g.items.map(renderThread)}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

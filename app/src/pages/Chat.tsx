import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { useAuth } from '../store/AuthContext'
import { useSkills } from '../store/SkillsContext'
import { ChatPanel } from '../components/ChatPanel'
import { ThreadList } from '../components/ThreadList'
import { SAMPLE_INTENTS } from '../lib/intent'
import { useChatSession } from '../lib/useChatSession'
import { fetchChatThreads, type ChatThread } from '../lib/api'

/** 从首页带过来的首条消息，经路由 state 传递 */
interface ChatNavState {
  initial?: string
  /** 从首页日报卡片进来：直接展示今天的日报 */
  digest?: boolean
  /** 要在会话里直接打开哪个工具的参数表单 */
  openTool?: string
}

export function Chat() {
  const { threadId } = useParams<{ threadId?: string }>()
  const loc = useLocation()
  const nav = useNavigate()
  const { user, ready, openAuth } = useAuth()
  const { skillsMap } = useSkills()

  const [threads, setThreads] = useState<ChatThread[]>([])
  const [drawer, setDrawer] = useState(false)

  const refreshThreads = useCallback(async () => {
    setThreads(await fetchChatThreads())
  }, [])

  // 从工具详情页 / 旧的运行页链接带着 openTool 进来：技能列表就绪后，在会话里展开该工具的表单
  const wantTool = (loc.state as ChatNavState | null)?.openTool

  const chat = useChatSession({
    threadId,
    onThreadCreated: (id) => nav(`/chat/${id}`, { replace: true }),
    onThreadsChanged: refreshThreads,
    pendingTool: !!wantTool,
  })

  // 会话列表
  useEffect(() => {
    if (!user) { setThreads([]); return }
    let alive = true
    fetchChatThreads().then((t) => { if (alive) setThreads(t) })
    return () => { alive = false }
  }, [user?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  // 已经归了场景的对话在场景页里打开（旧链接、工作台里的「回到对话」都会走到这里）。
  // 改版前没归场景的老对话、以及在这个页面新开的对话，还留在这里
  useEffect(() => {
    const sc = threadId ? threads.find((t) => t.id === threadId)?.scene : undefined
    if (sc) nav(`/s/${sc}?thread=${encodeURIComponent(threadId!)}`, { replace: true })
  }, [threadId, threads]) // eslint-disable-line react-hooks/exhaustive-deps

  // Chat 是同一个组件实例，用户可以多次从不同工具点「开始使用」回来，所以不能用「只打开一次」的
  // 标记；每次路由 state 里带着新的请求就处理一次，处理完立刻清掉 state，既防刷新重开，也让下次生效。
  // 工具都属于某个场景：旧入口带着工具进来时，转到那个场景里打开
  useEffect(() => {
    if (!wantTool || !ready || Object.keys(skillsMap).length === 0) return
    const sc = skillsMap[wantTool]?.scene
    if (sc) { nav(`/s/${sc}`, { replace: true, state: { openTool: wantTool } }); return }
    nav(loc.pathname, { replace: true, state: null })
    if (!user) { openAuth(); return }
    chat.openTool(wantTool)
  }, [wantTool, ready, skillsMap]) // eslint-disable-line react-hooks/exhaustive-deps

  // 首页发起：登录态确认后自动发送首条消息，并立刻清掉路由 state（否则刷新会重发）
  const initial = (loc.state as ChatNavState | null)?.initial
  const wantDigest = !!(loc.state as ChatNavState | null)?.digest
  useEffect(() => {
    if ((!initial && !wantDigest) || !ready || !chat.claimStart()) return
    nav(loc.pathname, { replace: true, state: null })
    if (wantDigest) { chat.openDigest(); return }
    if (user) chat.send(initial)
    else { chat.setQ(initial!); openAuth() }
  }, [initial, wantDigest, ready]) // eslint-disable-line react-hooks/exhaustive-deps

  const sidebar = (
    <ThreadList
      threads={threads}
      setThreads={setThreads}
      activeId={threadId}
      pendingTitle={chat.pendingTitle}
      hrefOf={(id) => `/chat/${id}`}
      newHref="/chat"
      onNavigate={() => setDrawer(false)}
      onDeletedActive={() => nav('/chat', { replace: true })}
    />
  )

  return (
    <div className="mx-auto flex h-full max-w-6xl gap-0 px-0 sm:px-3">
      {/* 左侧历史（桌面常驻，手机抽屉） */}
      <aside className="hidden w-64 shrink-0 border-r border-water-100 bg-white/40 md:block">{sidebar}</aside>
      {drawer && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div className="absolute inset-0 bg-ink-900/30" onClick={() => setDrawer(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 bg-white shadow-xl">{sidebar}</aside>
        </div>
      )}

      {/* 主对话区 */}
      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 px-4 py-2 md:hidden">
          <button
            onClick={() => setDrawer(true)}
            className="rounded-full border border-water-200 bg-white/80 px-3 py-1 text-xs font-medium text-water-700"
          >
            🕘 历史对话
          </button>
          <Link to="/chat" className="rounded-full border border-water-200 bg-white/80 px-3 py-1 text-xs font-medium text-ink-700">
            ＋ 新对话
          </Link>
        </div>

        <div className="min-h-0 flex-1">
          <ChatPanel
            chat={chat}
            emptyState={
              <div className="mt-16 text-center">
                <p className="text-xl font-bold text-ink-900">你现在想<span className="text-flow">完成什么</span>？</p>
                <p className="mt-2 text-sm text-ink-500">直接说你想办的事，我帮你找对的工具、做出结果。</p>
                <div className="mx-auto mt-6 grid max-w-xl gap-2 sm:grid-cols-2">
                  {SAMPLE_INTENTS.slice(0, 4).map((s) => (
                    <button
                      key={s}
                      onClick={() => chat.send(s)}
                      className="glass rounded-2xl px-4 py-3 text-left text-sm leading-relaxed text-ink-700 transition-colors hover:border-water-300 hover:bg-white"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            }
            missingState={
              <div className="glass mx-auto mt-16 max-w-sm p-6 text-center">
                <p className="font-bold text-ink-900">没有找到这个对话</p>
                <p className="mt-1.5 text-xs leading-relaxed text-ink-500">它可能已不存在，或不属于当前账号。</p>
                <Link to="/chat" className="btn-water mt-4 inline-block px-6 py-2.5">开始新对话</Link>
              </div>
            }
          />
        </div>
      </section>
    </div>
  )
}

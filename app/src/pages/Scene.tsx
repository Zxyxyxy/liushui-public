import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useAuth } from '../store/AuthContext'
import { useSkills } from '../store/SkillsContext'
import { ChatPanel } from '../components/ChatPanel'
import { ThreadList } from '../components/ThreadList'
import { SplitHandle } from '../components/SplitHandle'
import { Empty, Tabs } from '../components/ui/Ui'
import { FlowField } from '../components/water/Water'
import { GoalBar, Outputs, Overview, Saved, Stats, hasPipelineData, termsOf } from '../components/workbench/Workbench'
import { useChatSession } from '../lib/useChatSession'
import { fetchChatThreads, wsApi, type ChatArtifact, type ChatThread, type WsFull, type WsKind } from '../lib/api'
import { SCENE_MAP } from '../data/scenes'
import { SCENE_CHAT, SCENE_ORDER, isSceneId } from '../data/sceneChat'
import { LAST_SCENE_KEY } from './WorkspaceRedirect'

/** 从首页、工具详情等处带进场景页的请求，经路由 state 传递 */
interface SceneNavState {
  /** 首页输入框里说的那句话：进来后直接发出去 */
  initial?: string
  /** 要在对话里直接打开哪个工具的参数表单 */
  openTool?: string
}

type LeftTab = 'overview' | 'outputs' | 'stats' | 'saved'
const WIDE_KEY = 'liushui.scene.wide'
// 左边工作台占整宽的比例：用户拖出来的值记在本机，四个场景共用一个
const SPLIT_KEY = 'liushui.scene.split'
const SPLIT_DEFAULT = 0.575
// 两边都留够用的宽度：工作台太窄看板放不下，对话太窄工具表单会挤
const SPLIT_MIN = 0.35
const SPLIT_MAX = 0.72

function readSplit(): number {
  try {
    const v = Number(localStorage.getItem(SPLIT_KEY))
    return v >= SPLIT_MIN && v <= SPLIT_MAX ? v : SPLIT_DEFAULT
  } catch {
    return SPLIT_DEFAULT
  }
}

/**
 * 场景页：左边是这个场景的工作台，右边是只属于这个场景的对话。
 * 地址：/s/:scene，?thread= 打开某个对话，?target= 打开某条记录的详情。
 */
export function ScenePage() {
  const { scene } = useParams<{ scene: string }>()
  if (!isSceneId(scene)) return <Navigate to="/" replace />
  // 换场景整页重来：对话、工作台都是另一套
  return <SceneBody key={scene} scene={scene} />
}

function SceneBody({ scene }: { scene: WsKind }) {
  const { user, ready, openAuth } = useAuth()
  const { skillsMap } = useSkills()
  const nav = useNavigate()
  const loc = useLocation()
  const [params] = useSearchParams()
  const threadId = params.get('thread') ?? undefined
  const meta = SCENE_MAP[scene]
  const copy = SCENE_CHAT[scene]

  // ── 左边：工作台 ──
  const [ws, setWs] = useState<WsFull | null>(null)
  const [wsFailed, setWsFailed] = useState(false)
  const wsIdRef = useRef<string | null>(null)
  const [tab, setTab] = useState<LeftTab>('overview')
  // 对话里的结果刚归到某条记录：在看板上闪一下
  const [highlight, setHighlight] = useState<string | null>(null)
  // 结果进了「工具结果」但没归到具体哪条：标签上给个提示
  const [freshOutputs, setFreshOutputs] = useState(false)
  // 左边铺满整宽（拖看板时更顺手），对话收成右下角一个按钮
  const [wide, setWide] = useState(() => { try { return localStorage.getItem(WIDE_KEY) === '1' } catch { return false } })
  const [mobileTab, setMobileTab] = useState<'work' | 'chat'>(threadId || (loc.state as SceneNavState | null) ? 'chat' : 'work')

  useEffect(() => { try { localStorage.setItem(WIDE_KEY, wide ? '1' : '0') } catch { /* ignored */ } }, [wide])
  // 左右比例：拖动中间的分隔条调整；拖动时只改界面，松手后才写进本机
  const [split, setSplit] = useState(readSplit)
  const splitBox = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const t = window.setTimeout(() => { try { localStorage.setItem(SPLIT_KEY, String(split)) } catch { /* ignored */ } }, 300)
    return () => window.clearTimeout(t)
  }, [split])
  // 记下这次用的工作台：导航上点「工作台」时回到这里
  useEffect(() => { try { localStorage.setItem(LAST_SCENE_KEY, scene) } catch { /* ignored */ } }, [scene])

  const reload = useCallback(async (): Promise<WsFull | null> => {
    const id = wsIdRef.current
    if (!id) return null
    const full = await wsApi.get(id)
    if (full) setWs(full)
    else setWsFailed(true)
    return full
  }, [])

  // 对话里把结果「归到」某条记录后，地址会带上 ?target=：左边刷新一下，那条的结果数才对得上
  const focusTarget = params.get('target')
  useEffect(() => { if (focusTarget) reload() }, [focusTarget, reload])

  // 这个场景的工作台：第一次进来时服务端顺手建好
  useEffect(() => {
    if (!user) { setWs(null); return }
    let alive = true
    ;(async () => {
      const list = await wsApi.list()
      if (!alive) return
      if (!list) { setWsFailed(true); return }
      const id = list.find((w) => w.kind === scene)?.id ?? (await wsApi.create(scene))
      if (!alive) return
      if (!id) { setWsFailed(true); return }
      wsIdRef.current = id
      await reload()
    })()
    return () => { alive = false }
  }, [user?.id, scene, reload])

  // ── 右边：对话 ──
  const [threads, setThreads] = useState<ChatThread[]>([])
  const [legacy, setLegacy] = useState<ChatThread[]>([])
  const [historyOpen, setHistoryOpen] = useState(false)

  const refreshThreads = useCallback(async () => {
    const [mine, old] = await Promise.all([fetchChatThreads(scene), fetchChatThreads('none')])
    setThreads(mine)
    setLegacy(old)
  }, [scene])

  useEffect(() => {
    if (!user) { setThreads([]); setLegacy([]); return }
    refreshThreads()
  }, [user?.id, refreshThreads]) // eslint-disable-line react-hooks/exhaustive-deps

  const wantTool = (loc.state as SceneNavState | null)?.openTool
  const initial = (loc.state as SceneNavState | null)?.initial
  const threadHref = (id: string) => `/s/${scene}?thread=${encodeURIComponent(id)}`

  const chat = useChatSession({
    threadId,
    scene,
    pendingTool: !!wantTool,
    onThreadCreated: (id) => nav(threadHref(id), { replace: true }),
    onThreadsChanged: refreshThreads,
    // 一轮跑完：服务端可能已经把工具结果写进了工作台，左边跟着刷新；归到了某条就闪一下那条
    onTurnDone: async (arts: ChatArtifact[]) => {
      if (!arts.length) return
      const full = await reload()
      const org = arts.find((a) => a.target_org)?.target_org
      const hit = org ? full?.targets.find((t) => t.org === org)?.id : undefined
      if (hit) {
        setTab('overview')
        setHighlight(hit)
        setTimeout(() => setHighlight((h) => (h === hit ? null : h)), 2600)
      } else if (arts.some((a) => a.output_id)) {
        setFreshOutputs(true)
      }
    },
  })

  // 带着要打开的工具进来：技能列表就绪后在对话里展开它的表单，处理完清掉 state 防止刷新重开
  useEffect(() => {
    if (!wantTool || !ready || Object.keys(skillsMap).length === 0) return
    nav(loc.pathname + loc.search, { replace: true, state: null })
    if (!user) { openAuth(); return }
    setMobileTab('chat')
    chat.openTool(wantTool)
  }, [wantTool, ready, skillsMap]) // eslint-disable-line react-hooks/exhaustive-deps

  // 首页说的那句话：登录态确认后发出去
  useEffect(() => {
    if (!initial || !ready || !chat.claimStart()) return
    nav(loc.pathname + loc.search, { replace: true, state: null })
    setMobileTab('chat')
    if (user) chat.send(initial)
    else { chat.setQ(initial); openAuth() }
  }, [initial, ready]) // eslint-disable-line react-hooks/exhaustive-deps

  if (ready && !user) {
    return (
      <div className="mx-auto max-w-3xl px-5 py-20">
        <Empty icon={meta.icon} title={`登录后进入「${meta.name}」`} sub="进度、对话和工具结果都存在你的账号里，换设备也能接着用。" />
        <div className="mt-4 flex justify-center">
          <button onClick={openAuth} className="btn-water px-5 py-2">登录</button>
        </div>
      </div>
    )
  }

  const tabs: { id: LeftTab; label: string; count?: number }[] = [
    { id: 'overview', label: `${termsOf({ kind: scene }).item}与日程`, count: ws?.targets.length },
    { id: 'outputs', label: freshOutputs ? '工具结果 · 新' : '工具结果', count: ws?.outputs.length },
    ...(hasPipelineData(scene) ? [{ id: 'stats' as const, label: termsOf({ kind: scene }).data }] : []),
    { id: 'saved', label: '收藏' },
  ]

  const left = (
    <div className="space-y-4 pb-6">
      {wsFailed && !ws ? (
        <Empty icon="🫧" title="工作台暂时打不开" sub="连不上服务器，稍后刷新试试。" />
      ) : !ws ? (
        <div className="space-y-3">
          {Array.from({ length: 3 }, (_, i) => <div key={i} className="skeleton-water h-24 rounded-water" />)}
        </div>
      ) : (
        <>
          <GoalBar ws={ws} onSaved={reload} />
          <div className="flex items-center gap-2">
            <div className="min-w-0 flex-1">
              <Tabs tabs={tabs} value={tab} onChange={(t) => { setTab(t); if (t === 'outputs') setFreshOutputs(false) }} />
            </div>
            <button
              onClick={() => setWide((w) => !w)}
              className="btn-quiet hidden shrink-0 px-3 py-1.5 text-xs lg:inline-flex"
              title={wide ? '把对话放回右边' : '工作台铺满整宽，拖动看板更方便'}
            >
              {wide ? '收起工作台' : '展开工作台'}
            </button>
          </div>
          <div key={tab}>
            {tab === 'overview' && (
              <Overview ws={ws} reload={async () => { await reload() }} focus={params.get('target')} stacked={!wide} highlight={highlight} />
            )}
            {tab === 'outputs' && <Outputs ws={ws} reload={reload} />}
            {tab === 'stats' && <Stats ws={ws} />}
            {tab === 'saved' && <Saved />}
          </div>
        </>
      )}
    </div>
  )

  const right = (
    <div className="glass-deep flex h-full min-h-0 flex-col overflow-hidden">
      <div className="relative flex shrink-0 items-center gap-2 border-b border-water-100 px-3 py-2.5">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-water-100 to-water-300 text-base">{meta.icon}</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-bold text-ink-900">
            {threadId ? (threads.find((t) => t.id === threadId) ?? legacy.find((t) => t.id === threadId))?.title || '对话' : `新的${meta.short}对话`}
          </p>
          <p className="truncate text-[11px] text-ink-400">只带{meta.name}的进度，别的场景不会混进来</p>
        </div>
        <button onClick={() => setHistoryOpen((o) => !o)} className="btn-quiet shrink-0 px-2.5 py-1.5 text-xs" aria-expanded={historyOpen}>
          历史{threads.length ? ` ${threads.length}` : ''} ▾
        </button>
        <Link to={`/s/${scene}`} onClick={() => setHistoryOpen(false)} className="btn-ghost shrink-0 px-3 py-1.5 text-xs">＋ 新对话</Link>
        {wide && (
          <button onClick={() => setWide(false)} aria-label="收起对话" className="btn-quiet shrink-0 px-2 py-1.5 text-xs">✕</button>
        )}

        {historyOpen && (
          <>
            <div className="fixed inset-0 z-30" onClick={() => setHistoryOpen(false)} />
            <div className="absolute right-2 top-full z-40 mt-1 flex max-h-[60vh] w-72 flex-col overflow-hidden rounded-2xl border border-water-100 bg-white shadow-[var(--shadow-water-lg)]">
              <div className="min-h-0 flex-1 overflow-y-auto">
                <ThreadList
                  threads={threads}
                  setThreads={setThreads}
                  activeId={threadId}
                  pendingTitle={chat.pendingTitle}
                  hrefOf={threadHref}
                  newHref={`/s/${scene}`}
                  showNew={false}
                  onNavigate={() => setHistoryOpen(false)}
                  onDeletedActive={() => nav(`/s/${scene}`, { replace: true })}
                />
                {legacy.length > 0 && (
                  <div className="border-t border-water-100">
                    <p className="px-5 pb-0 pt-3 text-[11px] leading-relaxed text-ink-400">
                      改版前的对话：在这里接着聊，就会归到{meta.name}
                    </p>
                    <ThreadList
                      threads={legacy}
                      setThreads={setLegacy}
                      activeId={threadId}
                      pendingTitle={null}
                      hrefOf={threadHref}
                      newHref={`/s/${scene}`}
                      showNew={false}
                      onNavigate={() => setHistoryOpen(false)}
                      onDeletedActive={() => nav(`/s/${scene}`, { replace: true })}
                    />
                  </div>
                )}
              </div>
              <Link to="/chat" className="shrink-0 border-t border-water-100 px-4 py-2.5 text-center text-xs text-water-700 hover:bg-water-50">
                看全部场景的对话
              </Link>
            </div>
          </>
        )}
      </div>

      <div className="min-h-0 flex-1">
        <ChatPanel
          chat={chat}
          compact
          placeholder={copy.placeholder}
          onProgressApplied={reload}
          emptyState={
            <div className="mt-6 px-1">
              <p className="text-sm leading-relaxed text-ink-600">{copy.greeting}</p>
              <div className="mt-4 grid gap-2">
                {copy.samples.map((s) => (
                  <button
                    key={s}
                    onClick={() => chat.send(s)}
                    className="rounded-2xl border border-water-200/70 bg-white/70 px-3.5 py-2.5 text-left text-sm text-ink-700 transition-colors hover:border-water-400 hover:bg-white"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          }
          missingState={
            <div className="glass mx-auto mt-10 max-w-sm p-6 text-center">
              <p className="font-bold text-ink-900">没有找到这个对话</p>
              <p className="mt-1.5 text-xs leading-relaxed text-ink-500">它可能已被删除，或不属于当前账号。</p>
              <Link to={`/s/${scene}`} className="btn-water mt-4 inline-block px-6 py-2.5">开始新对话</Link>
            </div>
          }
        />
      </div>
    </div>
  )

  return (
    <div className="relative flex h-full flex-col overflow-hidden">
      <FlowField />

      {/* 四个工作台的标签页 */}
      <div className="relative z-10 border-b border-white/60 bg-white/45 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[1480px] items-center px-4 py-2.5">
          <nav
            aria-label="工作台"
            className="no-scrollbar flex gap-1 overflow-x-auto rounded-full border border-water-200/70 bg-white/60 p-1 backdrop-blur"
          >
            {SCENE_ORDER.map((id) => (
              <Link
                key={id}
                to={`/s/${id}`}
                aria-current={id === scene ? 'page' : undefined}
                className={`flex shrink-0 items-center gap-1.5 rounded-full px-4 py-1.5 text-sm font-semibold transition-all duration-300 ${
                  id === scene
                    ? 'bg-gradient-to-r from-water-500 to-water-400 text-white shadow-[0_4px_14px_-4px_rgba(0,180,216,.9)]'
                    : 'text-ink-500 hover:text-water-700'
                }`}
              >
                <span aria-hidden>{SCENE_MAP[id].icon}</span>
                {SCENE_MAP[id].name}
              </Link>
            ))}
          </nav>
        </div>
      </div>

      {/* 手机：工作台和对话之间切 */}
      <div className="relative z-10 flex gap-1 border-b border-white/60 bg-white/35 px-4 py-2 lg:hidden">
        {([['work', '工作台'], ['chat', '对话']] as const).map(([k, label]) => (
          <button
            key={k}
            onClick={() => setMobileTab(k)}
            className={`flex-1 rounded-full py-2 text-sm font-semibold transition-colors ${mobileTab === k ? 'bg-water-500 text-white' : 'text-ink-500'}`}
          >
            {label}
          </button>
        ))}
      </div>

      <div
        ref={splitBox}
        className={`relative z-10 mx-auto grid min-h-0 w-full max-w-[1480px] flex-1 gap-4 px-4 pt-4 ${
          wide ? '' : 'lg:grid-cols-[var(--split-left)_auto_minmax(0,1fr)] lg:gap-0'
        }`}
        style={{ '--split-left': `minmax(0, ${(split * 100).toFixed(1)}%)` } as React.CSSProperties}
      >
        <section className={`min-h-0 overflow-y-auto pr-1 ${mobileTab === 'work' ? 'block' : 'hidden'} lg:block`}>
          {left}
        </section>
        {!wide && (
          <SplitHandle
            ratio={split}
            onChange={setSplit}
            onReset={() => setSplit(SPLIT_DEFAULT)}
            min={SPLIT_MIN}
            max={SPLIT_MAX}
            containerRef={splitBox}
          />
        )}
        <section
          className={[
            'min-h-0 min-w-0 flex-col pb-4',
            mobileTab === 'chat' ? 'flex' : 'hidden',
            // 工作台铺满时对话收起来；正在生成的那一轮不藏，浮在右下角接着显示
            !wide || chat.sending ? 'lg:flex' : 'lg:hidden',
            wide ? 'lg:fixed lg:bottom-4 lg:right-4 lg:z-40 lg:h-[min(640px,calc(100dvh-8rem))] lg:w-[420px]' : '',
          ].join(' ')}
        >
          {right}
        </section>
      </div>

      {/* 工作台铺满时：对话收成右下角的按钮 */}
      {wide && !chat.sending && (
        <button onClick={() => setWide(false)} className="btn-water fixed bottom-6 right-6 z-40 hidden px-5 py-3 shadow-lg lg:inline-flex">
          💬 打开{meta.short}对话
        </button>
      )}
    </div>
  )
}

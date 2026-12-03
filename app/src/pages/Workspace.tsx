import { useSceneCatalog } from '../store/SceneCatalogContext'
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../store/AuthContext'
import { useSkills } from '../store/SkillsContext'
import { ChatPanel } from '../components/ChatPanel'
import { ConversationFilePreviewPanel } from '../components/ConversationFilePreviewPanel'
import { WorkspaceGuide } from '../components/WorkspaceGuide'
import { ProgressReview } from '../components/ProgressReview'
import { needsWorkspaceGuide } from '../lib/workspaceGuide'
import { subscribeProgressChange } from '../lib/progressReview'
import { Empty, Tabs } from '../components/ui/Ui'
import { Events, GoalBar, Materials, Outputs, Overview, Stats, Todos, hasPipelineData, termsOf } from '../components/workbench/Workbench'
import { useChatSession } from '../lib/useChatSession'
import { useConversationFiles } from '../lib/useConversationFiles'
import { SplitHandle } from '../components/SplitHandle'
import '../components/conversation-files.css'
import { classifyScene, fetchChatThreads, trackSkillEntryEvent, wsApi, type ChatArtifact, type ChatThread, type WsFull, type WsKind, type WsOutput } from '../lib/api'
import { SCENE_MAP } from '../data/scenes'
import { SCENE_CHAT, SCENE_ORDER, isSceneId, matchScene } from '../data/sceneChat'

/**
 * 工作台（/workspace）：左侧下拉框选一个场景，仅显示该场景的会话。
 * 左侧「对话 / 工作台」Tab 切换主区；当前场景的下一项日程仍可在侧栏预览。
 * 地址：/workspace?scene=job 新对话、?thread=xxx 打开某段对话、?target=xxx 打开某条记录。
 * 首页带一句话进来（state.initial）会直接发出去；工具详情带工具进来（state.openTool）会展开表单。
 */

type View = 'chat' | 'work'
type WorkTab = 'progress' | 'events' | 'todos' | 'outputs' | 'materials' | 'stats'

const RAIL_KEY = 'liushui.ws.rail'
const VIEW_KEY = 'liushui.ws.view'
const WORK_TAB_KEY = 'liushui.ws.worktab'

const load = <T,>(key: string, ok: (v: string) => boolean, fallback: T, map: (v: string) => T): T => {
  try {
    const v = localStorage.getItem(key)
    return v !== null && ok(v) ? map(v) : fallback
  } catch {
    return fallback
  }
}
const save = (key: string, v: string) => { try { localStorage.setItem(key, v) } catch { /* ignored */ } }

export function Workspace() {
  useSceneCatalog()
  const { user, ready, openAuth, modalOpen } = useAuth()
  const { skillsMap } = useSkills()
  const nav = useNavigate()
  const loc = useLocation()
  const [params, setParams] = useSearchParams()
  const threadId = params.get('thread') ?? undefined
  const sceneParam = params.get('scene') ?? undefined
  // 当前所在的场景：历史对话以对话为准，新对话使用下拉选择，未选择时为 null。
  const [threads, setThreads] = useState<ChatThread[]>([])
  const threadScene = threadId ? threads.find((t) => t.id === threadId)?.scene : undefined
  const scene: WsKind | null = isSceneId(threadScene) ? threadScene : isSceneId(sceneParam) ? sceneParam : null

  const [rail, setRail] = useState(() => load(RAIL_KEY, (v) => v === '0' || v === '1', true, (v) => v === '1'))
  const fileLayoutRef = useRef<HTMLDivElement>(null)
  const [fileLayoutWide, setFileLayoutWide] = useState(false)
  const [chatRatio, setChatRatio] = useState(0.5)
  const [view, setView] = useState<View>(() => load(VIEW_KEY, (v) => v === 'chat' || v === 'work', 'chat', (v) => v as View))
  const [workTab, setWorkTab] = useState<WorkTab>(() => load(WORK_TAB_KEY,
    (v) => ['progress', 'events', 'todos', 'outputs', 'materials', 'stats'].includes(v), 'progress', (v) => v as WorkTab))
  const focusTarget = params.get('target')
  const effectiveView: View = focusTarget ? 'work' : threadId ? 'chat' : view
  const effectiveWorkTab: WorkTab = focusTarget ? 'progress' : workTab
  useEffect(() => save(RAIL_KEY, rail ? '1' : '0'), [rail])
  useEffect(() => save(VIEW_KEY, view), [view])
  useEffect(() => save(WORK_TAB_KEY, workTab), [workTab])
  // 手机：会话栏是抽屉
  const [drawer, setDrawer] = useState(false)
  useEffect(() => {
    if (!drawer) return
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setDrawer(false) }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [drawer])
  const [guideOpen, setGuideOpen] = useState(false)

  // ── 四个工作台：侧栏预览当前场景的下一项，工作台 Tab 展示当前场景的全量 ──
  const [ws, setWs] = useState<Partial<Record<WsKind, WsFull>>>({})
  const wsIds = useRef<Partial<Record<WsKind, string>>>({})
  const reloadWs = useCallback(async (kind?: WsKind) => {
    const kinds = kind ? [kind] : SCENE_ORDER
    const got = await Promise.all(kinds.map(async (k) => [k, wsIds.current[k] ? await wsApi.get(wsIds.current[k]!) : null] as const))
    setWs((cur) => {
      const next = { ...cur }
      for (const [k, f] of got) if (f) next[k] = f
      return next
    })
  }, [])
  useEffect(() => {
    if (!user) { setWs({}); return }
    let alive = true
    wsApi.list().then(async (list) => {
      if (!alive || !list) return
      for (const w of list) if (isSceneId(w.kind)) wsIds.current[w.kind] = w.id
      await reloadWs()
    })
    return () => { alive = false }
  }, [user?.id, reloadWs])
  // 进到还没开过的场景：建好它的工作台
  useEffect(() => {
    if (!user || !scene || wsIds.current[scene]) return
    wsApi.create(scene).then((id) => { if (id) { wsIds.current[scene] = id; reloadWs(scene) } })
  }, [user?.id, scene]) // eslint-disable-line react-hooks/exhaustive-deps

  // ── 会话列表：全部取回来，下拉选择后只展示当前场景 ──
  const [threadsLoadedFor, setThreadsLoadedFor] = useState<string | null>(null)
  const refreshThreads = useCallback(async () => { setThreads(await fetchChatThreads()) }, [])
  useEffect(() => {
    const userId = user?.id
    if (!userId) { setThreads([]); setThreadsLoadedFor(null); return }
    let alive = true
    fetchChatThreads().then((items) => {
      if (!alive) return
      setThreads(items)
      setThreadsLoadedFor(userId)
    })
    return () => { alive = false }
  }, [user?.id])

  // 工作台有新结果但用户不在看它：左侧 Tab 上给个小点
  const [workDot, setWorkDot] = useState(false)
  const [highlight, setHighlight] = useState<string | null>(null)
  useEffect(() => {
    let alive = true
    const unsubscribe = subscribeProgressChange((change) => {
      if (change.userId !== user?.id || !change.applied) return
      // 确认进度可能创建此前没有的工作台，先重新取 id 再刷新视图。
      wsApi.list().then((list) => {
        if (!alive || !list) return
        for (const w of list) if (isSceneId(w.kind)) wsIds.current[w.kind] = w.id
        reloadWs()
        refreshThreads()
        setWorkDot(true)
      })
    })
    return () => { alive = false; unsubscribe() }
  }, [user?.id, reloadWs, refreshThreads])

  const go = useCallback((q: { scene?: string | null; thread?: string | null; target?: string | null }, replace = false) => {
    const next = new URLSearchParams()
    if (q.thread) next.set('thread', q.thread)
    else if (q.scene) next.set('scene', q.scene)
    if (q.target) next.set('target', q.target)
    setParams(next, { replace })
    setDrawer(false)
  }, [setParams])

  type NavState = { openTool?: string; initial?: string; digest?: boolean; entryAttribution?: { id: string; source: 'market_search' | 'market_browse' | 'detail_direct'; skillId: string; scene: string } } | null
  const wantTool = (loc.state as NavState)?.openTool
  const initial = (loc.state as NavState)?.initial
  // 首页日报卡片点「看完整日报」：开一段新对话直接给今天的日报（服务端直接回，不扣积分）
  const wantDigest = !!(loc.state as NavState)?.digest
  const selectedView: View = wantTool || initial || wantDigest ? 'chat' : effectiveView
  // 首次任务的路由 state 会很快被清掉；保留入口意图，不能等会话列表加载后才弹引导。
  const [guideEntryAllowed] = useState(() => !threadId && !focusTarget && !initial && !wantTool && !wantDigest)
  const chat = useChatSession({
    threadId,
    scene: scene ?? undefined,
    pendingTool: !!wantTool,
    onThreadCreated: (id) => go({ thread: id }, true),
    onThreadsChanged: refreshThreads,
    onTurnDone: async (arts: ChatArtifact[]) => {
      if (!arts.length) return
      const kinds = [...new Set(arts.map((a) => a.scene).filter(isSceneId))]
      await Promise.all(kinds.map((k) => reloadWs(k)))
      if (selectedView === 'chat') setWorkDot(true)
      const org = arts.find((a) => a.target_org)?.target_org
      const k = kinds[0]
      const hit = org && k ? ws[k]?.targets.find((t) => t.org === org)?.id : undefined
      if (hit) { setHighlight(hit); window.setTimeout(() => setHighlight((h) => (h === hit ? null : h)), 2600) }
    },
  })

  const files = useConversationFiles(chat.messages, chat.historyReady && !chat.loading, fileLayoutWide)
  const filePreviewOpen = selectedView === 'chat' && files.open
  useEffect(() => {
    const node = fileLayoutRef.current
    if (!node) return
    const measure = () => setFileLayoutWide(node.clientWidth >= 860)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [user?.id])

  function closeFilePreview() {
    files.close()
    requestAnimationFrame(() => document.querySelector<HTMLButtonElement>('[data-file-toggle]')?.focus())
  }

  function continueFile() {
    if (!files.active) return
    const instruction = `请继续修改这份「${files.active.name}」结果：\n\n${files.active.output}\n\n修改要求：\n`
    chat.setQ(chat.q.trim() ? `${chat.q}\n\n${instruction}` : instruction)
    if (!fileLayoutWide) files.close()
    requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>('[data-workspace-composer]')?.focus())
  }

  // 带着工具进来（工具详情页「开始使用」）：进工具所在的场景，在对话里展开表单
  useEffect(() => {
    if (!wantTool || !ready || Object.keys(skillsMap).length === 0) return
    nav(loc.pathname + loc.search, { replace: true, state: null })
    if (!user) { openAuth(); return }
    const target = skillsMap[wantTool]
    const sc = scene && (target?.scenes || [target?.scene]).includes(scene) ? scene : target?.scene
    if (isSceneId(sc) && sc !== scene) go({ scene: sc }, true)
    const entry = (loc.state as NavState)?.entryAttribution
    const attributionId = entry?.skillId === wantTool ? entry.id : (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`)
    const source: 'market_search' | 'market_browse' | 'detail_direct' | 'workspace_direct' = entry?.skillId === wantTool ? entry.source : 'workspace_direct'
    const attribution = { id: attributionId, source, skillId: wantTool, scene: sc || scene || '' }
    void (async () => {
      if (!entry || entry.skillId !== wantTool) {
        await trackSkillEntryEvent(attributionId, wantTool, sc || scene || '', source, 'entry_open', threadId)
      }
      await chat.openTool(wantTool, undefined, undefined, attribution)
    })()
  }, [wantTool, ready, skillsMap]) // eslint-disable-line react-hooks/exhaustive-deps

  // 首页说的那句话：登录态确认后发出去（场景首页已经认好了，地址里带着）
  useEffect(() => {
    if ((!initial && !wantDigest) || !ready || !chat.claimStart()) return
    nav(loc.pathname + loc.search, { replace: true, state: null })
    if (wantDigest) { chat.openDigest(); return }
    if (user) chat.send(initial)
    else { chat.setQ(initial!); openAuth() }
  }, [initial, wantDigest, ready]) // eslint-disable-line react-hooks/exhaustive-deps

  // 新对话还没定场景就发出去：先认场景（关键词 → 模型），认不出就放在「未归类」里照常聊
  const [routing, setRouting] = useState(false)
  async function sendFromEmpty(text: string) {
    const msg = text.trim()
    if (!msg) return
    if (!user) { chat.setQ(msg); openAuth(); return }
    if (scene || threadId) { chat.send(msg); return }
    if (routing) return
    const known: Partial<Record<WsKind, string[]>> = {}
    for (const id of SCENE_ORDER) known[id] = (ws[id]?.targets ?? []).map((t) => t.org)
    setRouting(true)
    const sc = matchScene(msg, known) ?? (await classifyScene(msg))
    setRouting(false)
    if (sc) go({ scene: sc }, true)
    chat.send(msg, undefined, { scene: sc ?? undefined })
  }

  function insertQuickPrompt(prompt: string, targetScene?: WsKind) {
    const draft = chat.q.trim()
    chat.setQ(draft ? `${draft}\n\n${prompt}` : prompt)
    setView('chat')
    if (targetScene && targetScene !== scene) {
      chat.setForm(null)
      go({ scene: targetScene })
    } else {
      setDrawer(false)
    }
    window.requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>('[data-workspace-composer]')?.focus())
  }

  function continueOutput(output: WsOutput) {
    const instruction = output.thread_id
      ? `请基于刚才的「${output.skill_name}」结果继续修改。我的修改要求：\n`
      : `请继续修改以下「${output.skill_name}」内容，并按我的要求调整：\n\n${output.output ?? ''}\n\n修改要求：\n`
    const draft = chat.q.trim()
    chat.setQ(draft ? `${draft}\n\n${instruction}` : instruction)
    if (output.thread_id) go({ thread: output.thread_id })
    setView('chat')
    window.requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>('[data-workspace-composer]')?.focus())
  }

  if (ready && !user) {
    return (
      <div className="mx-auto max-w-3xl px-5 py-20">
        <Empty icon="💬" title="登录后开始" sub="对话、进度和工具结果都存在你的账号里，换设备也能接着用。" />
        <div className="mt-4 flex justify-center">
          <button onClick={openAuth} className="btn-water px-5 py-2">登录</button>
        </div>
      </div>
    )
  }

  const current = threadId ? threads.find((t) => t.id === threadId) : undefined
  const title = selectedView === 'work' ? (scene ? `${SCENE_MAP[scene].name}进展` : '进展') : current?.title || (scene ? `新的${SCENE_MAP[scene].short}对话` : '新对话')

  const railEl = (
    <ConversationRail
      threads={threads}
      ws={ws}
      activeThread={threadId}
      activeScene={scene}
      view={selectedView}
      workDot={workDot}
      switchingDisabled={chat.sending || routing || chat.uploading}
      pendingTitle={chat.pendingTitle}
      onPick={(id) => { setView('chat'); go({ thread: id }) }}
      onNew={(sc) => { setView('chat'); go({ scene: sc }) }}
      onSceneChange={(sc) => { chat.setForm(null); setWorkTab('progress'); setView('chat'); go({ scene: sc }) }}
      onViewChange={(next) => { setView(next); setDrawer(false); if (next === 'work') setWorkDot(false) }}
      onAgendaClick={(tab) => { setWorkTab(tab); setView('work'); setDrawer(false) }}
      onCollapse={() => setRail(false)}
      onCloseDrawer={() => setDrawer(false)}
    />
  )

  return (
    <div data-guide-workspace className="flex h-full min-h-0">
      {/* 会话栏：桌面常驻可收起，手机是抽屉 */}
      {rail && <aside className="hidden w-[272px] shrink-0 border-r border-[#dfe6e9] bg-[#fafcfd] md:block">{railEl}</aside>}
      {drawer && createPortal(
        <div className="fixed inset-0 z-[60] md:hidden">
          <button aria-label="关闭侧栏遮罩" className="absolute inset-0 bg-ink-900/30" onClick={() => setDrawer(false)} />
          <aside aria-label="工作区侧栏" className="absolute inset-y-0 left-0 w-[86vw] max-w-[320px] bg-[#fafcfd] shadow-xl">{railEl}</aside>
        </div>, document.body,
      )}

      <section className="flex min-w-0 flex-1 flex-col">
        {/* 顶栏：当前会话；场景选择和视图 Tab 都在左侧 */}
        <header className="flex shrink-0 flex-wrap items-center gap-2 border-b border-water-100 bg-white/40 px-3 py-2 backdrop-blur">
          {!rail && (
            <button onClick={() => setRail(true)} className="btn-quiet hidden px-2.5 py-1.5 text-xs md:inline-flex" aria-label="展开侧栏">
              ☰ 侧栏
            </button>
          )}
          <button onClick={() => setDrawer(true)} className="btn-quiet px-2.5 py-1.5 text-xs md:hidden" aria-label="打开侧栏">☰</button>
          <div className="min-w-[90px] flex-1">
            <p className="truncate text-sm font-semibold text-ink-900">{title}</p>
            <p className="truncate text-[11px] text-ink-400">
              {scene ? `${SCENE_MAP[scene].icon} ${SCENE_MAP[scene].name}，只带这个场景的进度` : '还没归到场景：发第一句话后自动判断'}
            </p>
          </div>
          {selectedView === 'chat' && files.files.length > 0 && (
            <button data-file-toggle type="button" onClick={files.toggle}
              aria-expanded={filePreviewOpen}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-water-200 bg-white/80 px-2.5 py-1.5 text-xs font-semibold text-water-800 hover:bg-water-50 focus-visible:outline-2 focus-visible:outline-water-700">
              <span aria-hidden="true">▤</span>
              {filePreviewOpen ? '隐藏文件' : '文件预览'}
              <span className="rounded-full bg-water-100 px-1.5 py-0.5 text-[10px] tabular-nums">{files.files.length}</span>
            </button>
          )}
          {ready && user && threadsLoadedFor === user.id && <>
            <WorkspaceGuide key={user.id} userId={user.id}
              onOpenChange={setGuideOpen}
              autoStart={guideEntryAllowed && selectedView === 'chat' && !modalOpen && !threadId && !focusTarget && !initial && !wantTool && !wantDigest
                && !chat.messages.length && !chat.q && !chat.form && !chat.atts.length && !chat.sending && !chat.loading} />
            <ProgressReview key={`progress-${user.id}`} userId={user.id} threads={threads} onOpenThread={(id) => { setView('chat'); go({ thread: id }) }}
              autoStart={guideEntryAllowed && selectedView === 'chat' && !guideOpen && !needsWorkspaceGuide(user.id) && !modalOpen && !drawer
                && !threadId && !focusTarget && !initial && !wantTool && !wantDigest && !routing
                && !chat.q && !chat.form && !chat.atts.length && !chat.sending && !chat.loading} />
          </>}
        </header>

        {/* 主区 */}
        <div ref={fileLayoutRef} className={`conversation-files-layout relative flex min-h-0 flex-1 ${filePreviewOpen ? 'has-file-preview' : ''} ${fileLayoutWide ? 'is-wide' : ''}`}>
          <div className="conversation-chat-pane min-h-0 min-w-0" style={filePreviewOpen && fileLayoutWide ? { flexBasis: `${chatRatio * 100}%` } : undefined}>
              <ChatPanel
                chat={chat}
                onPreview={files.preview}
                bodyOverride={selectedView === 'work' ? (scene ? (
                  <WorkView key={scene} scene={scene} ws={ws[scene]} reload={() => reloadWs(scene)} highlight={highlight}
                    focus={params.get('target')} tab={effectiveWorkTab} setTab={setWorkTab} onContinueOutput={continueOutput} />
                ) : (
                  <Empty icon="📂" title="先选择一个场景" sub="在左侧下拉框选求职、留学、考试或学习提效，查看它的进度、日程和工具结果。" />
                )) : undefined}
                onBeforeSend={selectedView === 'work' ? () => setView('chat') : undefined}
                placeholder={scene ? SCENE_CHAT[scene].placeholder : '说说你想完成的事…'}
                onSend={!scene && !threadId ? sendFromEmpty : undefined}
                compact={selectedView === 'chat' && filePreviewOpen}
                composerActions={selectedView === 'chat' ? (scene ? [scene] : SCENE_ORDER).flatMap((kind) => (
                  SCENE_CHAT[kind].quickActions.map((action) => (
                    <button key={`${kind}-${action.title}`} type="button"
                      title={`${SCENE_MAP[kind].name}：${action.description}`}
                      aria-label={`${SCENE_MAP[kind].name}：${action.title}。点击后填入提示词，不会自动发送。`}
                      onClick={() => insertQuickPrompt(action.prompt, kind)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-full border border-water-200/70 bg-white/80 px-2.5 py-1 text-xs font-medium text-ink-600 transition-colors hover:border-water-400 hover:bg-water-50 hover:text-water-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-water-700">
                      {!scene && <span aria-hidden="true">{SCENE_MAP[kind].icon}</span>}
                      {action.title}
                    </button>
                  ))
                )) : null}
                emptyState={
                  <EmptyChat
                    scene={scene}
                    routing={routing}
                    onAsk={sendFromEmpty}
                    onPickScene={(sc) => go({ scene: sc })}
                  />
                }
                missingState={
                  <div className="glass mx-auto mt-16 max-w-sm p-6 text-center">
                    <p className="font-bold text-ink-900">没有找到这个对话</p>
                    <p className="mt-1.5 text-xs leading-relaxed text-ink-500">它可能已被删除，或不属于当前账号。</p>
                    <button onClick={() => go({ scene })} className="btn-water mt-4 px-6 py-2.5">开始新对话</button>
                  </div>
                }
              />
          </div>
          {filePreviewOpen && files.active && <>
            {fileLayoutWide && <SplitHandle ratio={chatRatio} onChange={setChatRatio} onReset={() => setChatRatio(0.5)}
              min={0.4} max={0.6} containerRef={fileLayoutRef} label="调整对话和文件预览宽度，双击恢复默认" />}
            <ConversationFilePreviewPanel artifacts={files.files} active={files.active} onSelect={files.select}
              onClose={closeFilePreview} onContinue={continueFile} wide={fileLayoutWide} />
          </>}
        </div>
      </section>
    </div>
  )
}

/* ─────────────── 会话栏 ─────────────── */

function ConversationRail({ threads, ws, activeThread, activeScene, view, workDot, switchingDisabled, pendingTitle, onPick, onNew, onSceneChange, onViewChange, onAgendaClick, onCollapse, onCloseDrawer }: {
  threads: ChatThread[]
  ws: Partial<Record<WsKind, WsFull>>
  activeThread?: string
  activeScene: WsKind | null
  view: View
  workDot: boolean
  switchingDisabled: boolean
  pendingTitle: string | null
  onPick: (id: string) => void
  onNew: (scene: WsKind | null) => void
  onSceneChange: (scene: WsKind | null) => void
  onViewChange: (view: View) => void
  onAgendaClick: (tab: WorkTab) => void
  onCollapse: () => void
  onCloseDrawer: () => void
}) {
  const selectId = useId()
  const [expanded, setExpanded] = useState(false)
  const groups = useMemo(() => {
    const by: Record<string, ChatThread[]> = { none: [] }
    for (const id of SCENE_ORDER) by[id] = []
    for (const t of threads) (isSceneId(t.scene) ? by[t.scene] : by.none).push(t)
    return by
  }, [threads])
  const list = groups[activeScene ?? 'none']
  const nextEvents = activeScene ? (ws[activeScene]?.events ?? [])
    .filter((event) => !event.done)
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(0, 2) : []
  // 只显示一个场景的列表；当前对话即使排在后面也要可见。
  const LIMIT = 4
  const showAll = expanded || list.slice(LIMIT).some((t) => t.id === activeThread)

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-4 pb-1 pt-3">
        <label htmlFor={selectId} className="text-sm font-medium text-ink-500">当前场景</label>
        <button onClick={onCollapse} className="btn-quiet hidden px-2 py-1.5 text-xs md:inline-flex" aria-label="收起侧栏" title="收起侧栏">«</button>
        <button onClick={onCloseDrawer} className="btn-quiet px-2 py-1 text-lg leading-none md:hidden" aria-label="关闭侧栏">×</button>
      </div>

      <div className="px-4">
        <div className="relative">
          <select id={selectId} aria-label="切换场景" value={activeScene ?? ''} disabled={switchingDisabled}
            title={switchingDisabled ? '当前操作完成后可切换场景' : '选择当前场景'}
            onChange={(e) => { setExpanded(false); onSceneChange(isSceneId(e.target.value) ? e.target.value : null) }}
            className="h-14 w-full appearance-none rounded-[14px] border border-[#d7e0e4] bg-white px-4 pr-11 text-[15px] font-semibold text-ink-900 outline-none transition-colors hover:border-water-300 focus-visible:border-water-500 focus-visible:ring-2 focus-visible:ring-water-100 disabled:cursor-not-allowed disabled:opacity-60">
            <option value="">未选场景 / 未归类</option>
            {SCENE_ORDER.map((id) => <option key={id} value={id}>{SCENE_MAP[id].name}</option>)}
          </select>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" className="pointer-events-none absolute right-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-ink-700">
            <path d="m5.5 9 6.5 6 6.5-6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>
      </div>

      <div role="tablist" aria-label="工作区视图" aria-orientation="vertical" className="mx-3 mt-5 grid gap-1">
        {([['chat', '对话'], ['work', '进展']] as const).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={view === id} onClick={() => onViewChange(id)}
            onKeyDown={(e) => {
              if (!['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(e.key)) return
              e.preventDefault()
              const next = e.key === 'Home' ? 'chat' : e.key === 'End' ? 'work' : id === 'chat' ? 'work' : 'chat'
              const buttons = e.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="tab"]')
              buttons?.[next === 'chat' ? 0 : 1]?.focus()
              onViewChange(next)
            }}
            className={`relative flex min-h-12 w-full items-center gap-3 rounded-[14px] px-4 text-left text-[15px] font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-water-700 ${view === id ? 'bg-water-100/55 text-water-700' : 'text-ink-500 hover:bg-water-50 hover:text-ink-900'}`}>
            <SidebarIcon name={id === 'chat' ? 'chat' : 'work'} className="h-6 w-6 shrink-0" />
            <span>{label}</span>
            {id === 'work' && workDot && view !== 'work' && <span className="ml-auto h-2 w-2 rounded-full bg-accent-coral" aria-label="有新结果" />}
          </button>
        ))}
      </div>

      <div className="mt-4 min-h-0 flex-1 overflow-y-auto">
        {activeScene && view === 'chat' && nextEvents.length > 0 && (
          <section aria-label="近期日程" className="border-b border-water-100 px-3 py-3">
            <div className="mb-1.5 flex items-baseline justify-between gap-2">
              <h2 className="text-xs font-semibold text-ink-500">近期日程</h2>
              <button type="button" onClick={() => onAgendaClick('events')} className="text-[11px] text-water-700 hover:underline">查看全部</button>
            </div>
            <div className="space-y-1">
              {nextEvents.map((event) => (
                <button key={event.id} type="button" onClick={() => onAgendaClick('events')}
                  className={`block w-full truncate rounded-lg px-2.5 py-2 text-left text-[11px] hover:bg-water-50 ${event.date < new Date().toISOString().slice(0, 10) ? 'text-accent-coral' : 'text-water-800'}`}>
                  {event.date.slice(5)} · {event.title}
                </button>
              ))}
            </div>
          </section>
        )}
        <nav aria-label="当前对话" className="px-3 pb-2 pt-4">
        <p className="truncate px-2 text-sm font-medium text-ink-500">当前对话</p>
        {pendingTitle && !activeThread && (
          <div className="mx-1 mb-2 flex items-center gap-2 rounded-xl bg-water-100 px-3 py-2">
            <span className="min-w-0 flex-1 truncate text-sm font-semibold text-water-800">{pendingTitle}</span>
            <span className="inline-block h-3 w-3 shrink-0 animate-[spin_1s_linear_infinite] rounded-full border-2 border-water-200 border-t-water-500" />
          </div>
        )}

        {!activeScene && <p className="px-2 py-2 text-[11px] leading-relaxed text-ink-400">新对话可自动识别场景。旧对话如未归类，也会留在这里。</p>}
        <div className="mt-2 space-y-1">
          {(showAll ? list : list.slice(0, LIMIT)).map((t) => <ThreadRow key={t.id} t={t} active={t.id === activeThread} onPick={onPick} />)}
          {list.length > LIMIT && <button onClick={() => setExpanded(!showAll)} className="ml-3 py-1 text-[11px] text-ink-400 hover:text-water-700">
            {showAll ? '收起' : `还有 ${list.length - LIMIT} 段`}
          </button>}
          {list.length === 0 && !pendingTitle && <p className="px-2 py-4 text-xs leading-relaxed text-ink-400">{activeScene ? '这个场景还没有对话。' : '暂无未归类对话。'}点下方「新对话」开始。</p>}
        </div>
        </nav>
        <div className="px-3 pb-4 pt-1">
          <button disabled={Boolean(activeScene && SCENE_MAP[activeScene].enabled === false)} onClick={() => onNew(activeScene)} className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm font-medium text-water-700 transition-colors hover:bg-water-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-water-700 disabled:cursor-not-allowed disabled:opacity-50">
            <SidebarIcon name="plus" className="h-5 w-5 shrink-0" />
            新对话
          </button>
        </div>
      </div>
    </div>
  )
}

function ThreadRow({ t, active, onPick }: { t: ChatThread; active: boolean; onPick: (id: string) => void }) {
  return (
    <button
      onClick={() => onPick(t.id)}
      aria-current={active ? 'page' : undefined}
      className={`flex w-full items-center gap-3 truncate rounded-xl px-2.5 py-2.5 text-left text-sm transition-colors ${
        active ? 'bg-water-100 font-semibold text-water-800' : 'text-ink-600 hover:bg-water-50'
      }`}
    >
      <SidebarIcon name="chat" className="h-5 w-5 shrink-0" />
      <span className="min-w-0 flex-1 truncate">{t.title || '新对话'}</span>
    </button>
  )
}

function SidebarIcon({ name, className }: { name: 'chat' | 'work' | 'plus'; className: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className}>
      {name === 'chat' && <><path d="M5 5h14a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3h-8l-6 3V8a3 3 0 0 1 3-3Z" /><path d="M8 10h8M8 14h6" /></>}
      {name === 'work' && <><rect x="3.5" y="3.5" width="7" height="7" rx="1.2" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.2" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.2" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.2" /></>}
      {name === 'plus' && <path d="M12 4v16m-8-8h16" />}
    </svg>
  )
}

/* ─────────────── 空对话 ─────────────── */

function EmptyChat({ scene, routing, onAsk, onPickScene }: {
  scene: WsKind | null
  routing: boolean
  onAsk: (text: string) => void
  onPickScene: (s: WsKind) => void
}) {
  if (scene) {
    if (SCENE_MAP[scene].enabled === false) return <div className="p-8 text-sm text-ink-500">该场景已暂停使用，历史记录仍可查看。</div>
    const copy = SCENE_CHAT[scene]
    return (
      <div className="mx-auto mt-14 max-w-xl px-2">
        <p className="text-lg font-bold text-ink-900">{SCENE_MAP[scene].icon} {SCENE_MAP[scene].name}</p>
        <p className="mt-2 text-sm leading-relaxed text-ink-500">{copy.greeting}</p>
        <div className="mt-5 grid gap-2 sm:grid-cols-2">
          {copy.samples.map((s) => (
            <button key={s} onClick={() => onAsk(s)}
              className="rounded-2xl border border-water-200/70 bg-white/70 px-3.5 py-2.5 text-left text-sm leading-relaxed text-ink-700 transition-colors hover:border-water-400 hover:bg-white">
              {s}
            </button>
          ))}
        </div>
      </div>
    )
  }
  return (
    <div className="mx-auto mt-14 max-w-xl px-2 text-center">
      <p className="text-xl font-bold text-ink-900">这学期想做成什么？</p>
      <p className="mt-2 text-sm leading-relaxed text-ink-500">
        直接在下面说。我会判断它属于哪个场景，左边会多出一段对话，这个场景的进展也会记在这里。
      </p>
      {routing && <p className="mt-4 text-xs text-water-700">正在判断这件事属于哪个场景…</p>}
      <div className="mt-6 grid gap-2 sm:grid-cols-2">
        {SCENE_ORDER.filter(id => SCENE_MAP[id].enabled !== false).map((id) => (
          <button key={id} onClick={() => onPickScene(id)}
            className="rounded-2xl border border-water-200/70 bg-white/70 px-3.5 py-3 text-left transition-colors hover:border-water-400 hover:bg-white">
            <span className="text-sm font-semibold text-ink-900">{SCENE_MAP[id].icon} {SCENE_MAP[id].name}</span>
            <span className="mt-0.5 block text-xs leading-relaxed text-ink-500">{SCENE_MAP[id].tagline}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

/* ─────────────── 工作台视图 ─────────────── */

function WorkView({ scene, ws, reload, highlight, focus, tab, setTab, onContinueOutput }: {
  scene: WsKind; ws?: WsFull; reload: () => Promise<void>; highlight: string | null; focus: string | null
  tab: WorkTab; setTab: (tab: WorkTab) => void
  onContinueOutput: (output: WsOutput) => void
}) {
  useEffect(() => { if (focus) setTab('progress') }, [focus, setTab])
  const tabAvailable = tab !== 'materials' || scene === 'job' || scene === 'abroad'
  const statsAvailable = tab !== 'stats' || hasPipelineData(scene)
  const activeTab: WorkTab = tabAvailable && statsAvailable ? tab : 'progress'
  useEffect(() => { if (activeTab !== tab) setTab(activeTab) }, [activeTab, tab, setTab])
  if (!ws) return <div className="space-y-3">{[0, 1, 2].map((i) => <div key={i} className="skeleton-water h-24 rounded-water" />)}</div>
  const sourceMaterials = ws.outputs.filter((o) => o.skill_id === 'resume-source' || o.skill_id === 'essay-source').length
  const toolResults = ws.outputs.length - sourceMaterials
  const tabs: { id: WorkTab; label: string; count?: number }[] = [
    { id: 'progress', label: `${termsOf({ kind: scene }).item}进度`, count: ws.targets.length },
    { id: 'events', label: '日程', count: ws.events.filter((e) => !e.done).length },
    { id: 'todos', label: '待办', count: ws.todos.filter((t) => !t.done).length },
    { id: 'outputs', label: '工具结果', count: toolResults },
    ...(scene === 'job' || scene === 'abroad' ? [{ id: 'materials' as const, label: '材料库', count: sourceMaterials }] : []),
    ...(hasPipelineData(scene) ? [{ id: 'stats' as const, label: termsOf({ kind: scene }).data }] : []),
  ]
  return (
    <div className="space-y-4">
      {activeTab === 'progress' && <GoalBar ws={ws} onSaved={reload} />}
      <Tabs tabs={tabs} value={activeTab} onChange={setTab} />
      <div key={`${scene}-${tab}`}>
        {activeTab === 'progress' && <Overview ws={ws} reload={reload} focus={focus} highlight={highlight} />}
        {activeTab === 'events' && <Events ws={ws} reload={reload} />}
        {activeTab === 'todos' && <Todos ws={ws} reload={reload} />}
        {activeTab === 'outputs' && <Outputs ws={ws} reload={reload} onContinue={onContinueOutput} />}
        {activeTab === 'materials' && (scene === 'job' || scene === 'abroad') && <Materials ws={ws} reload={reload} />}
        {activeTab === 'stats' && <Stats ws={ws} />}
      </div>
    </div>
  )
}

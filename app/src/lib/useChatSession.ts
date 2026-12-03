import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useApp } from '../store/AppContext'
import { useAuth } from '../store/AuthContext'
import { useSkills } from '../store/SkillsContext'
import { subscribeProgressChange } from './progressReview'
import type { BubbleActions } from '../components/ChatBubble'
import {
  sendChatStream,
  uploadFile,
  deleteUpload,
  checkUploadable,
  wsApi,
  fetchChatHistory,
  progressApi,
  fetchLiveTurn,
  followTurn,
  cancelTurn,
  trackRecommendationEvent,
  trackSkillEntryEvent,
  type ChatArtifact,
  type LiveTurn,
  type ProgressItem,
  type ChatMessage,
  type ChatStep,
  type FormSubmission,
  type StreamEvent,
} from './api'

export interface Attachment {
  key: string
  name: string
  progress: number
  /** 上传成功后服务端给的 id；没有就是还在传或已失败 */
  id?: string
  error?: string
}

export const MAX_ATTACH = 3

interface Failure {
  error: string
  /** 发送失败时保留原文，点「重试」直接重发 */
  text: string
  atts?: Attachment[]
}

export interface ChatSessionOptions {
  /** 当前会话；没有就是新会话 */
  threadId?: string
  /** 新会话第一轮结束、服务端给了编号：调用方负责把地址换成这个会话 */
  onThreadCreated: (id: string) => void
  /** 会话列表可能变了（新建、改标题）：调用方重新取一次 */
  onThreadsChanged?: () => Promise<void>
  /** 页面带着「要打开某个工具」进来、还没处理：切换会话时别把表单清掉 */
  pendingTool?: boolean
  /** 对话所在的场景：新对话建在这个场景下，模型只看这个场景的进度。独立对话页不传 */
  scene?: string
  /** 一轮跑完、服务端可能往工作台写了结果：场景页借此刷新左栏 */
  onTurnDone?: (artifacts: ChatArtifact[]) => void
}

/**
 * 一个对话的全部状态和行为：载入历史、发消息、流式输出、附件、工具表单、进度确认、续接后台生成。
 * 不管路由和会话列表——这两样由用它的页面决定（独立对话页、场景页右栏）。
 */
export function useChatSession({ threadId, onThreadCreated, onThreadsChanged, pendingTool = false, scene, onTurnDone }: ChatSessionOptions) {
  const nav = useNavigate()
  const { user, openAuth } = useAuth()
  const { toast, refreshCredits } = useApp()
  const { skillsMap } = useSkills()

  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [q, setQ] = useState('')
  const [sending, setSending] = useState(false)
  const [loading, setLoading] = useState(false)
  const [missing, setMissing] = useState(false)
  const [failure, setFailure] = useState<Failure | null>(null)
  const [toolProgress, setToolProgress] = useState<string | null>(null)
  // 会话里正在填的工具表单；没有就是 null
  const [form, setForm] = useState<{ skillId: string; prefill?: Record<string, string>; recommendationId?: string } | null>(null)
  // 最近一次表单里手写的输入：给「重新运行」「猜你想做」预填用
  const [lastInputs, setLastInputs] = useState<Record<string, string> | undefined>(undefined)
  const [saveArt, setSaveArt] = useState<ChatArtifact | null>(null)
  // 回答下面待确认的进度：后台识别、存在服务端的待确认队列里（pid 是队列编号），切走刷新也不丢。
  // thread 为空串表示新对话第一轮、还没拿到编号
  const [progress, setProgress] = useState<{ pid: string; thread: string; at: number; items: ProgressItem[] } | null>(null)
  const reviewedProgress = useRef(new Set<string>())
  useEffect(() => {
    reviewedProgress.current.clear()
    return subscribeProgressChange((change) => {
      if (change.userId !== user?.id) return
      reviewedProgress.current.add(change.id)
      setProgress((p) => p?.pid === change.id ? null : p)
    })
  }, [user?.id])
  // 待发送的附件：上传中 / 已就绪 / 失败
  const [atts, setAtts] = useState<Attachment[]>([])
  const uploadsRef = useRef<Record<string, () => void>>({})
  // 新会话第一条消息发出后、服务端还没回来前，会话列表先占一个位
  const [pendingTitle, setPendingTitle] = useState<string | null>(null)

  // 回调每次渲染都可能是新函数，放进 ref 里给异步流程用
  const cbRef = useRef({ onThreadCreated, onThreadsChanged, onTurnDone })
  cbRef.current = { onThreadCreated, onThreadsChanged, onTurnDone }
  const refreshThreads = () => cbRef.current.onThreadsChanged?.() ?? Promise.resolve()

  // 滚动：只在用户贴底时跟随新内容；上翻查看历史时不拽回，并给「回到底部」
  const scrollRef = useRef<HTMLDivElement>(null)
  const stickRef = useRef(true)
  // 一轮回答正常结束后，要把页面滚到这条回答的第一行
  const jumpToAnswerRef = useRef(false)
  const [showJump, setShowJump] = useState(false)

  // 正在读一轮回答：这时不去续接别的任务，免得把正在读的这一轮掐断
  const streamingRef = useRef(false)
  // 当前正在看的会话（新会话记为 'new'）。回复回来时用它判断用户是否已经切走
  const viewRef = useRef<string>(threadId ?? 'new')
  // 本页刚创建的会话 id：路由换成新会话时，消息已在内存里，不必重新拉取
  const ownThread = useRef<string | undefined>(undefined)
  // 页面带来的首条消息只发一次（StrictMode 下 effect 会跑两次）：由 claimStart 置位
  const startedRef = useRef(false)
  // 上一次载入的是哪个账号的哪个会话（`用户id|会话id或new`）：只有它变了才清空消息
  const loadedRef = useRef<string | null>(null)
  // 有「带着要打开的工具进来」的请求还没处理：渲染期间同步过来，载入会话的 effect 要读最新值
  const pendingToolRef = useRef(false)
  pendingToolRef.current = pendingTool
  const recommendationContextRef = useRef<{ id: string; skillId: string } | null>(null)
  const entryAttributionRef = useRef<{ id: string; skillId: string; scene: string; source: 'market_search' | 'market_browse' | 'detail_direct' | 'chat_direct' | 'workspace_direct' } | null>(null)

  // 会话变化：载入历史
  useEffect(() => {
    const key = threadId ?? 'new'
    if (viewRef.current !== key) {
      viewRef.current = key
      // 上一个会话里还在读的那一轮会在下一个事件到来时自己退出，这边不再算它在读
      streamingRef.current = false
      setSending(false)
      setFailure(null)
      // 带着 openTool 进来时，表单是紧接着由另一个 effect 打开的，这里不能把它清掉
      if (!pendingToolRef.current) setForm(null)
      setPendingTitle(null)
      stickRef.current = true
    }
    setMissing(false)

    if (threadId && threadId === ownThread.current) {
      ownThread.current = undefined
      loadedRef.current = `${user?.id}|${threadId}`
      setLoading(false)
      return
    }
    if (!user) return
    const sig = `${user.id}|${threadId ?? 'new'}`
    const same = loadedRef.current === sig
    loadedRef.current = sig
    if (!same) setProgress(null)
    if (!threadId) {
      // 同一个新对话里 effect 重跑时不能清空（开发模式 StrictMode 会把挂载时的 effect 跑两遍）：
      // 首页带来的首条消息这时已经发出、正在生成，清掉后回答无处可写，界面会停在欢迎页
      if (!same) {
        setMessages([])
        // 在新对话里发问后马上离开，服务端那一轮还没落库、没有对话编号：回来时接上它。
        // 回来时再看一眼 startedRef：页面带着首条消息进来时，这个查询和首条消息几乎同时发出，
        // 服务端可能把刚发的这一轮当成「还在生成的」返回来；这时去接它会把自己正在读的那一轮掐断
        if (!startedRef.current) fetchLiveTurn(undefined, scene).then((live) => {
          if (live && viewRef.current === 'new' && !startedRef.current) resume(live)
        })
      }
      setLoading(false)
      return
    }

    let alive = true
    setMessages([])
    setLoading(true)
    Promise.all([fetchChatHistory(threadId), fetchLiveTurn(threadId)]).then(([h, live]) => {
      if (!alive) return
      setLoading(false)
      if (h.length === 0 && !live) setMissing(true)
      else {
        setMessages(h)
        // 上一轮停在「等用户确认表单」：刷新后把表单恢复出来
        const f = h[h.length - 1]?.form
        if (f && !live) {
          setForm({ skillId: f.skillId, prefill: f.prefill, recommendationId: f.recommendationId })
          recommendationContextRef.current = f.recommendationId ? { id: f.recommendationId, skillId: f.skillId } : null
        }
        if (live) resume(live)
        // 这段对话里还有没确认的进度：带出来
        else progressApi.pending(threadId).then((rows) => {
          const row = rows.find((r) => !reviewedProgress.current.has(r.id))
          if (row && alive) setProgress({ pid: row.id, thread: threadId, at: Date.now(), items: row.items })
        })
      }
    })
    return () => {
      alive = false
    }
  }, [threadId, user?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  function onScroll() {
    const el = scrollRef.current
    if (!el) return
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80
    stickRef.current = near
    setShowJump(!near)
  }

  function jumpToBottom() {
    const el = scrollRef.current
    if (!el) return
    stickRef.current = true
    setShowJump(false)
    el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }

  useEffect(() => {
    const el = scrollRef.current
    if (el && stickRef.current) el.scrollTop = el.scrollHeight
  }, [messages, sending, loading, failure, form])

  // 回答生成完：滚到这条回答的第一行，不用用户自己往上翻
  useEffect(() => {
    if (sending || !jumpToAnswerRef.current) return
    jumpToAnswerRef.current = false
    const root = scrollRef.current
    if (!root) return
    const idx = messages.map((m) => m.role).lastIndexOf('assistant')
    const el = root.querySelector<HTMLElement>(`[data-msg-idx="${idx}"]`)
    if (!el) return
    stickRef.current = false
    el.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [sending, messages])

  // AbortController：用于中断当前生成
  const abortRef = useRef<AbortController | null>(null)
  // 当前这一轮在服务端的任务编号：点「停止」时取消用。离开页面只断开本地的读取，不取消服务端
  const jobRef = useRef<string | null>(null)

  function addFiles(list: File[]) {
    if (!user) { openAuth(); return }
    const room = MAX_ATTACH - atts.length
    if (list.length > room) toast(`一条消息最多带 ${MAX_ATTACH} 个文件`, 'warn')
    for (const f of list.slice(0, Math.max(room, 0))) {
      const bad = checkUploadable(f)
      if (bad) { toast(bad, 'warn'); continue }
      const key = `${Date.now()}-${Math.random()}`
      setAtts((a) => [...a, { key, name: f.name, progress: 0 }])
      const { promise, abort } = uploadFile(f, (pct) =>
        setAtts((a) => a.map((x) => (x.key === key ? { ...x, progress: pct } : x))))
      uploadsRef.current[key] = abort
      promise.then((r) => {
        delete uploadsRef.current[key]
        setAtts((a) => {
          if (!a.some((x) => x.key === key)) {
            // 上传期间用户已经移除了它：服务端那份也删掉
            if (r.ok) deleteUpload(r.file.id)
            return a
          }
          return a.map((x) => (x.key === key ? (r.ok ? { ...x, id: r.file.id, progress: 100 } : { ...x, error: r.error }) : x))
        })
      })
    }
  }

  // 离开对话：还没发送的附件在服务端也一并删掉，不留残件
  const attsRef = useRef<Attachment[]>([])
  attsRef.current = atts
  // 离开时断开本地读取。推迟一拍：开发模式的 StrictMode 挂载后会模拟一次卸载再挂回来，
  // 页面带来的首条消息这时已经发出，立刻 abort 会把它掐掉；挂回来时取消这次 abort
  const abortTimer = useRef<number | undefined>(undefined)
  useEffect(() => {
    window.clearTimeout(abortTimer.current)
    return () => { abortTimer.current = window.setTimeout(() => abortRef.current?.abort(), 0) }
  }, [])

  useEffect(() => () => {
    for (const a of attsRef.current) {
      uploadsRef.current[a.key]?.()
      if (a.id) deleteUpload(a.id)
    }
  }, [])

  function removeAtt(a: Attachment) {
    uploadsRef.current[a.key]?.()
    if (a.id) deleteUpload(a.id)
    setAtts((list) => list.filter((x) => x.key !== a.key))
  }

  const uploading = atts.some((a) => !a.id && !a.error)
  const readyIds = atts.filter((a) => a.id).map((a) => a.id!)

  /** 一轮运行出了结果：积分已由服务端扣好、结果已由服务端存进工作台，这里只刷新余额 */
  function settleArtifacts(_arts: ChatArtifact[]) {
    refreshCredits()
  }

  /**
   * 统一的流处理：发消息、重新生成、提交工具表单三种入口都走这里。
   * 先占一个空的助手气泡，之后按事件往里填：token 追加文字，step 更新过程，
   * tool_done 挂结果卡片，skill_choice 挂备选选择，done 收尾。
   */
  async function runStream(
    start: (signal: AbortSignal) => AsyncGenerator<StreamEvent>,
    opts: {
      /** 出错时怎么回滚界面 */
      onError: (message: string) => void
      /** 用户点停止时怎么回滚界面 */
      onAbort: () => void
      /** 新会话第一条的标题占位 */
      pendingTitle?: string
      /** 普通对话（不是表单运行、不是日报）：结束后识别这几轮里的求职进度 */
      checkProgress?: boolean
    },
  ) {
    setProgress(null)
    abortRef.current?.abort()
    const ctrl = new AbortController()
    abortRef.current = ctrl
    streamingRef.current = true
    // 新会话拿到 id 后页面标记会换成新 id，这里的 key 要跟着换，不然收尾时会误以为用户切走了
    let key = viewRef.current
    stickRef.current = true
    setSending(true)
    setToolProgress(null)
    if (opts.pendingTitle && !threadId) setPendingTitle(opts.pendingTitle)
    setMessages((m) => [...m, { role: 'assistant', content: '' }])

    const patchLast = (fn: (last: ChatMessage) => ChatMessage) =>
      setMessages((m) => {
        const last = m[m.length - 1]
        if (last?.role !== 'assistant') return m
        return [...m.slice(0, -1), fn(last)]
      })

    try {
      for await (const ev of start(ctrl.signal)) {
        if (viewRef.current !== key) { refreshThreads(); return }

        if (ev.type === 'job') {
          jobRef.current = ev.job_id ?? null
        } else if (ev.type === 'cancelled') {
          if (viewRef.current === key) opts.onAbort()
          return
        } else if (ev.type === 'token') {
          patchLast((l) => ({ ...l, content: l.content + (ev.text ?? '') }))
        } else if (ev.type === 'step' && ev.id) {
          const step: ChatStep = { id: ev.id, state: ev.state ?? 'running', label: ev.label ?? '', detail: ev.detail }
          patchLast((l) => {
            const cur = l.steps ?? []
            const has = cur.some((x) => x.id === step.id)
            return { ...l, steps: has ? cur.map((x) => (x.id === step.id ? { ...x, ...step, detail: step.detail ?? x.detail } : x)) : [...cur, step] }
          })
        } else if (ev.type === 'tool_start') {
          setToolProgress(`正在使用「${ev.name}」…`)
        } else if (ev.type === 'tool_done') {
          setToolProgress(null)
          if (ev.artifact) patchLast((l) => ({ ...l, artifacts: [...(l.artifacts ?? []), ev.artifact!] }))
        } else if (ev.type === 'research') {
          // 联网研究完成：接收五段结构 + 核对过的事实 + 往年规律
          patchLast((l) => ({
            ...l,
            content: l.content || '',
            sections: ev.sections ?? {},
            facts: ev.facts ?? [],
            inferred: ev.inferred ?? [],
          }))
        } else if (ev.type === 'skill_form' && ev.skill_id) {
          // 模型想用这个工具：不直接运行，把它问到的信息预填成表单，等用户检查后点运行
          setForm({ skillId: ev.skill_id, prefill: ev.prefill })
        } else if (ev.type === 'progress' && ev.id && ev.items?.length && !reviewedProgress.current.has(ev.id)) {
          // 后台识别和回答同时在跑：识别先好就先弹出来，不用等回答写完
          setProgress({ pid: ev.id, thread: threadId ?? '', at: Date.now(), items: ev.items })
        } else if (ev.type === 'skill_choice') {
          patchLast((l) => ({ ...l, choice: { skill_ids: ev.skill_ids ?? [], prefill: ev.prefill ?? {} } }))
        } else if (ev.type === 'done') {
          patchLast((l) => ({
            ...l,
            // 步骤只是这一轮的过程，结果出来后留着当「做了什么」的记录，但不再转圈
            steps: l.steps?.map((x) => (x.state === 'running' ? { ...x, state: 'done' as const } : x)),
            artifacts: ev.artifacts?.length ? ev.artifacts : l.artifacts,
            recommended: ev.recommended?.length ? ev.recommended : undefined,
            recommendationId: ev.recommendation_id || undefined,
            sources: ev.sources?.length ? ev.sources : undefined,
          }))
          if (ev.recommendation_id && ev.intent_route === 'skill' && ev.intent_skill_id) {
            recommendationContextRef.current = { id: ev.recommendation_id, skillId: ev.intent_skill_id }
          }
          jumpToAnswerRef.current = true
          if (!threadId && ev.thread_id) {
            ownThread.current = ev.thread_id
            viewRef.current = ev.thread_id
            key = ev.thread_id
            cbRef.current.onThreadCreated(ev.thread_id)
          }
          refreshThreads().then(() => setPendingTitle(null))
          if (ev.artifacts?.length) settleArtifacts(ev.artifacts)
          cbRef.current.onTurnDone?.(ev.artifacts ?? [])
          // 进度识别在后台和回答同时跑：中途已经推过来的，补上对话编号；还没到的，回答结束后去队列里取一次
          const tid = ev.thread_id || threadId
          if (opts.checkProgress && tid) {
            setProgress((p) => (p && !p.thread ? { ...p, thread: tid } : p))
            const at = Date.now()
            // 识别可能比回答慢几秒：等一会儿再取，取不到就算这一轮没有进度
            window.setTimeout(() => {
              progressApi.pending(tid).then((rows) => {
                const row = rows.find((r) => !reviewedProgress.current.has(r.id))
                if (!row || viewRef.current !== tid) return
                setProgress((p) => (p && p.pid === row.id ? p : { pid: row.id, thread: tid, at, items: row.items }))
              })
            }, 1500)
          }
        } else if (ev.type === 'error') {
          opts.onError(ev.message ?? '未知错误')
        }
      }
    } catch (e: unknown) {
      if ((e as Error)?.name === 'AbortError') {
        if (viewRef.current === key) opts.onAbort()
        return
      }
      opts.onError('连不上服务器，请稍后再试')
    } finally {
      if (abortRef.current === ctrl) streamingRef.current = false
      if (viewRef.current === key) {
        setSending(false)
        setToolProgress(null)
        jobRef.current = null
      }
      // 不管成功、失败还是被停止：服务端可能扣了或退了积分，余额以服务端为准重新取一次
      refreshCredits()
    }
  }

  /** 回到一个还在生成的对话：问题还没落库，先补上显示；回答从服务端已产出的部分接着往下 */
  function resume(live: LiveTurn) {
    if (streamingRef.current) return
    if (live.kind !== 'regenerate') {
      setMessages((m) => [...m, {
        role: 'user', content: live.display,
        attachments: live.attachments.length ? live.attachments : undefined,
        run: live.kind === 'run' ? 'resumed' : undefined,
      }])
    }
    runStream(
      (signal) => followTurn(live.id, signal),
      {
        checkProgress: live.kind === 'message',
        onError: (message) => {
          setMessages((m) => m.filter((x) => !(x.role === 'assistant' && x.content === '' && !x.steps?.length)))
          toast(message, 'warn')
        },
        onAbort: () => { setMessages((m) => m.slice(0, live.kind === 'regenerate' ? -1 : -2)) },
      },
    )
  }

  /** 看今天的 AI 日报：服务端直接回日报（已核对来源），不经过模型、不扣积分 */
  async function openDigest() {
    if (sending || loading) return
    if (!user) { openAuth(); return }
    recommendationContextRef.current = null
    setFailure(null)
    setForm(null)
    setMessages((m) => [...m, { role: 'user', content: '看看今天的 AI 日报' }])
    await runStream(
      (signal) => sendChatStream('', threadId, { signal, digest: true, scene }),
      {
        pendingTitle: '今天的 AI 日报',
        onError: (message) => {
          setMessages((m) => m.filter((x) => !(x.role === 'assistant' && x.content === '' && !x.steps?.length)).slice(0, -1))
          setPendingTitle(null)
          toast(message, 'warn')
        },
        onAbort: () => {
          setMessages((m) => m.slice(0, -2))
          setPendingTitle(null)
        },
      },
    )
  }

  /** opts.scene：新对话在发出前才定下场景（先识别再发）时，用它覆盖这一次的场景 */
  async function send(text?: string, retryAtts?: Attachment[], opts?: { scene?: string }) {
    const msg = (text ?? q).trim()
    // 重试时沿用上一次的附件；正常发送用当前已就绪的附件
    const sentAtts = retryAtts ?? atts.filter((a) => a.id)
    if ((!msg && sentAtts.length === 0) || sending || loading || uploading) return
    if (!user) { setQ(msg); openAuth(); return }
    recommendationContextRef.current = null

    // 上一次发送失败遗留的那条用户消息没有落库，新一轮发出前先丢掉（重试也走这里）
    const dropFailed = failure !== null
    setFailure(null)
    setForm(null)
    setMessages((m) => [...(dropFailed ? m.slice(0, -1) : m), {
      role: 'user',
      content: msg,
      attachments: sentAtts.length ? sentAtts.map((a) => ({ id: a.id!, name: a.name })) : undefined,
    }])
    setQ('')
    setAtts([])

    await runStream(
      (signal) => sendChatStream(msg, threadId, { signal, attachments: sentAtts.map((a) => a.id!), scene: opts?.scene ?? scene }),
      {
        pendingTitle: (msg || `📎 ${sentAtts[0]?.name ?? ''}`).slice(0, 30),
        checkProgress: true,
        onError: (message) => {
          setMessages((m) => m.filter((x) => !(x.role === 'assistant' && x.content === '' && !x.steps?.length)))
          setPendingTitle(null)
          setFailure({ error: message, text: msg, atts: sentAtts })
        },
        // 用户点了停止：这一轮服务端不落库，界面同步回滚，原话放回输入框方便改了再发
        onAbort: () => {
          setMessages((m) => m.slice(0, -2))
          setQ(msg)
          setAtts(sentAtts)
          setPendingTitle(null)
        },
      },
    )
  }

  // 重新生成：regenerate 标志让服务端用最后一条用户消息重跑；失败或停止时原样恢复旧回复
  async function regenerate() {
    if (sending || loading || !threadId) return
    recommendationContextRef.current = null
    const lastUser = messages.map((m) => m.role).lastIndexOf('user')
    if (lastUser < 0) return
    const prev = messages
    setFailure(null)
    setForm(null)
    setMessages(messages.slice(0, lastUser + 1))
    await runStream(
      (signal) => sendChatStream('', threadId, { regenerate: true, signal, scene }),
      {
        onError: (message) => { setMessages(prev); toast(message, 'warn') },
        onAbort: () => setMessages(prev),
      },
    )
  }

  /** 页面要自动发首条消息（或打开日报）：第一次调用返回 true，之后都返回 false */
  function claimStart() {
    if (startedRef.current) return false
    startedRef.current = true
    return true
  }

  /** 点「停止」：先让服务端取消（退积分、不落库），再断开本地读取 */
  function stop() {
    if (jobRef.current) cancelTurn(jobRef.current)
    abortRef.current?.abort()
  }

  // ── 在会话里使用工具 ─────────────────────────────────────────

  /**
   * 打开某个工具的参数表单（会话内，不跳页）。
   * 用户已经点名要用这个工具（详情页、工作台、「猜你想做」、「重新运行」、对比卡片里的「用这个」），
   * 一律直接开它的表单，不再弹对比让用户重选。对比只出现在「模型推荐工具」的那一刻。
   */
  async function openTool(skillId: string, prefill?: Record<string, string>, recommendationId?: string,
    attribution?: { id: string; skillId: string; scene: string; source: 'market_search' | 'market_browse' | 'detail_direct' | 'workspace_direct' }) {
    if (!user) { openAuth(); return }
    if (sending) return
    if (!skillsMap[skillId]) return
    recommendationContextRef.current = recommendationId ? { id: recommendationId, skillId } : null
    if (attribution?.skillId === skillId) entryAttributionRef.current = attribution
    else if (!recommendationId) {
      const context = { id: globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`,
        skillId, scene: scene || skillsMap[skillId].scene, source: 'chat_direct' as const }
      entryAttributionRef.current = context
      void trackSkillEntryEvent(context.id, context.skillId, context.scene, context.source, 'entry_open', threadId)
    } else entryAttributionRef.current = null
    // 求职类工具：用户最近一句话对上工作台里的某条投递，就把它的简历、JD 带进表单（服务端判断，别的工具返回空）
    const hint = [...messages].reverse().find((m) => m.role === 'user' && !m.run)?.content ?? ''
    const ws = await wsApi.prefill(skillId, hint, prefill ?? {})
    const added = ws?.prefill ?? {}
    setForm({ skillId, prefill: Object.keys(added).length ? { ...(prefill ?? {}), ...added } : prefill })
    if (entryAttributionRef.current?.skillId === skillId) {
      const entry = entryAttributionRef.current
      void trackSkillEntryEvent(entry.id, skillId, entry.scene, entry.source, 'chat_loaded', threadId)
    }
    if (recommendationId) void trackRecommendationEvent(recommendationId, skillId, 'form_open')
    if (ws?.from) toast(`已从进展中带入${ws.from}，检查后再运行`, 'info')
    stickRef.current = true
  }

  /** 从对比卡片里选中一个备选：直接用对比时带的预填开表单 */
  function pickChoice(skillId: string, prefill?: Record<string, string>, recommendationId?: string) {
    recommendationContextRef.current = recommendationId ? { id: recommendationId, skillId } : null
    // A recommendation card is a separate attribution path from a previous
    // market/detail entry in the same chat.
    entryAttributionRef.current = null
    if (recommendationId) void trackRecommendationEvent(recommendationId, skillId, 'form_open')
    setForm({ skillId, prefill })
    stickRef.current = true
  }

  /** 提交表单：直接运行这个工具，结果回到会话里 */
  async function submitForm(skillId: string, fields: FormSubmission) {
    const tool = skillsMap[skillId]
    if (!tool || sending) return
    // 手写部分记下来，给「猜你想做」预填；文件内容不回传前端，所以带不过去
    const typed: Record<string, string> = {}
    for (const [k, v] of Object.entries(fields)) if (v.text) typed[k] = v.text
    setLastInputs(typed)
    setForm(null)
    setFailure(null)
    const shown = tool.fields
      .map((f) => {
        const v = fields[f.key]
        if (!v?.text && !v?.uploads?.length) return null
        const val = v.uploads?.length ? '已上传文件' : (v.text ?? '').replace(/\s+/g, ' ').slice(0, 40)
        return `${f.label}：${val}`
      })
      .filter(Boolean)
      .join('\n')
    const recommendation = recommendationContextRef.current?.skillId === skillId
      ? recommendationContextRef.current : null
    const entryAttribution = entryAttributionRef.current?.skillId === skillId ? entryAttributionRef.current : null
    setMessages((m) => [...m, { role: 'user', content: `使用「${tool.name}」\n${shown}`, run: skillId }])

    await runStream(
      (signal) => sendChatStream('', threadId, { signal, runSkill: { skillId, fields, version: tool.version, credits: tool.credits, recommendationId: recommendation?.id, attributionId: entryAttribution?.id }, scene }),
      {
        pendingTitle: `使用「${tool.name}」`,
        onError: (message) => {
          setMessages((m) => m.filter((x) => !(x.role === 'assistant' && x.content === '' && !x.steps?.length)))
          setPendingTitle(null)
          toast(message, 'warn')
          // 失败不扣积分，表单留着让用户改完再来
          setMessages((m) => m.slice(0, -1))
          setForm({ skillId, prefill: typed })
        },
        onAbort: () => {
          setMessages((m) => m.slice(0, -2))
          setForm({ skillId, prefill: typed })
        },
      },
    )
  }

  const actions: BubbleActions = {
    openTool,
    save: (a) => setSaveArt(a),
    // 去写帖页，带上工具和结果，标题、摘要、关联工具先填好
    publish: (a) => nav('/community/new', { state: { toolId: a.skill_id, markdown: a.output } }),
    rerun: (sid) => openTool(sid, lastInputs),
  }

  return {
    threadId,
    // Prevent previewing the previous account/thread while the history effect is catching up.
    historyReady: !!user && (loadedRef.current === `${user.id}|${threadId ?? 'new'}` || (!!threadId && ownThread.current === threadId)),
    // 状态
    messages, q, setQ, sending, loading, missing, failure, toolProgress,
    form, setForm, lastInputs, saveArt, setSaveArt, progress, setProgress, pendingTitle,
    atts, uploading, readyIds,
    // 滚动
    scrollRef, onScroll, showJump, jumpToBottom,
    // 行为
    claimStart, send, regenerate, stop, openDigest, openTool, pickChoice, submitForm, addFiles, removeAtt, actions,
  }
}

export type ChatSession = ReturnType<typeof useChatSession>

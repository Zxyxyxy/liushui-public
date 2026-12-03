import { useSceneCatalog } from '../store/SceneCatalogContext'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { SCENE_MAP } from '../data/scenes'
import { SCENE_ORDER, matchScene } from '../data/sceneChat'
import { usePosts } from '../lib/usePosts'
import { useAuth } from '../store/AuthContext'
import { needsWorkspaceGuide } from '../lib/workspaceGuide'
import { PostCard } from '../components/PostCard'
import { SectionTitle, stag } from '../components/ui/Ui'
import { Bubbles, FlowField, WaveDivider } from '../components/water/Water'
import { AiDigestSection } from '../components/AiDigest'
import {
  classifyScene, fetchChatThreads, wsApi,
  type ChatThread, type WsFull, type WsKind, type WsOutput, type WsSummary, type WsUpcoming,
} from '../lib/api'

/**
 * 首页是「总」：一句话进场景，四张场景卡看各自进度，下面是跨场景的今日 todo 和最近在做。
 * 具体的事都在场景页（/s/:scene）里做。
 */
export function Home() {
  useSceneCatalog()
  const { user } = useAuth()
  const data = useHomeData(user?.id)
  return (
    <div>
      <Hero data={data} />
      <AiDigestSection />
      <SceneCards data={data} />
      {user && <TodayAndRecent data={data} />}
      <HotPosts />
    </div>
  )
}

/* ─────────────── 数据：四个工作台 + 这周的事 + 最近的对话和结果 ─────────────── */

interface HomeData {
  loaded: boolean
  /** 每个场景的工作台全量；用户还没开过这个场景就没有 */
  ws: Partial<Record<WsKind, WsFull>>
  /** 工作台 id → 场景，给「这周要做的」「工具结果」找回场景用 */
  kindOf: Record<string, WsKind>
  upcoming: WsUpcoming[]
  threads: ChatThread[]
  outputs: WsOutput[]
}

const EMPTY: HomeData = { loaded: false, ws: {}, kindOf: {}, upcoming: [], threads: [], outputs: [] }

function useHomeData(userId: string | undefined): HomeData {
  const [data, setData] = useState<HomeData>(EMPTY)
  useEffect(() => {
    if (!userId) { setData(EMPTY); return }
    let alive = true
    ;(async () => {
      const [list, up, threads, outputs] = await Promise.all([
        wsApi.list(), wsApi.upcoming(), fetchChatThreads(), wsApi.outputs(),
      ])
      // 首页只看已经开过的工作台，不替用户新建
      const mine = (list ?? []).filter((w): w is WsSummary & { kind: WsKind } => SCENE_ORDER.includes(w.kind))
      const fulls = await Promise.all(mine.map((w) => wsApi.get(w.id)))
      if (!alive) return
      const ws: HomeData['ws'] = {}
      fulls.forEach((f) => { if (f) ws[f.kind] = f })
      setData({
        loaded: true,
        ws,
        kindOf: Object.fromEntries(mine.map((w) => [w.id, w.kind])),
        upcoming: up?.items ?? [],
        threads,
        outputs: outputs ?? [],
      })
    })()
    return () => { alive = false }
  }, [userId])
  return data
}

const todayIso = () => new Date().toISOString().slice(0, 10)
const daysFrom = (iso: string) =>
  Math.round((new Date(iso.slice(0, 10) + 'T00:00:00').getTime() - new Date(todayIso() + 'T00:00:00').getTime()) / 86400000)

/* ─────────────── 首屏：一句话进场景 ─────────────── */

function Hero({ data }: { data: HomeData }) {
  const { user, ready, modalOpen, openAuth } = useAuth()
  const nav = useNavigate()
  const [q, setQ] = useState('')
  // 认不出场景时让用户自己挑；挑完带着这句话进去
  const [choosing, setChoosing] = useState(false)
  // 关键词没认出来，正在问模型
  const [asking, setAsking] = useState(false)
  const authObserved = useRef(false)
  const lastUserId = useRef<string | null>(null)
  const sceneLoginPending = useRef(false)
  // 只在首页刚完成登录时跳转；已有登录态打开首页仍停留在首页。
  useEffect(() => {
    if (!ready) return
    if (!authObserved.current) {
      authObserved.current = true
      lastUserId.current = user?.id ?? null
      return
    }
    const justLoggedIn = !!user && lastUserId.current !== user.id
    lastUserId.current = user?.id ?? null
    const preserveSceneEntry = sceneLoginPending.current
    if (justLoggedIn) sceneLoginPending.current = false
    if (justLoggedIn && !preserveSceneEntry && !modalOpen && !q && !asking && !choosing && needsWorkspaceGuide(user.id)) {
      nav('/workspace', { replace: true })
    }
  }, [ready, user, modalOpen, q, asking, choosing, nav])
  // 工作台里已经记下的名字：说「微众」「UCL」也能直接认出是哪个场景
  const known = useMemo(() => {
    const out: Partial<Record<WsKind, string[]>> = {}
    for (const id of SCENE_ORDER) out[id] = (data.ws[id]?.targets ?? []).map((t) => t.org)
    return out
  }, [data.ws])
  const matched = useMemo(() => (q.trim() ? matchScene(q, known) : null), [q, known])

  function go(scene: WsKind) {
    const msg = q.trim()
    if (!user) { sceneLoginPending.current = true; openAuth(); return }
    nav(`/workspace?scene=${scene}`, { state: msg ? { initial: msg } : null })
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!q.trim() || asking) return
    if (matched) { go(matched); return }
    if (!user) { openAuth(); return }
    // 关键词没命中：问一次模型；模型也认不出来再让用户选
    setAsking(true)
    const scene = await classifyScene(q.trim())
    setAsking(false)
    if (scene) go(scene)
    else setChoosing(true)
  }

  return (
    <section className="relative overflow-hidden pb-4 pt-10 sm:pt-12">
      <FlowField />
      <Bubbles count={14} />
      <div className="relative mx-auto max-w-3xl px-5 text-center">
        <h1
          className="text-3xl font-bold leading-tight tracking-tight text-ink-900 sm:text-[2.6rem]"
          style={{ animation: 'rise .6s cubic-bezier(.22,1,.36,1) both' }}
        >
          从你这学期要做成的那件事开始
        </h1>
        <p
          className="mx-auto mt-3 max-w-xl text-[15px] leading-relaxed text-ink-500"
          style={{ animation: 'rise .6s cubic-bezier(.22,1,.36,1) .08s both' }}
        >
          说一句你想办的事，我帮你放进对应的场景：在对话里用工具，切到进展看目标、日程和结果。
        </p>

        <form
          onSubmit={submit}
          className="glass-deep mx-auto mt-6 max-w-2xl p-2"
          style={{ animation: 'rise .6s cubic-bezier(.22,1,.36,1) .14s both', boxShadow: 'var(--shadow-water-glow)' }}
        >
          <div className="flex items-end gap-2">
            <input
              value={q}
              onChange={(e) => { setQ(e.target.value); setChoosing(false) }}
              maxLength={2000}
              placeholder="比如「高数期末还有五周」「想投字节的产品实习」"
              className="min-h-[44px] flex-1 bg-transparent px-4 py-3 text-[15px] text-ink-900 outline-none placeholder:text-ink-300"
            />
            <button type="submit" disabled={!q.trim() || asking} className="btn-water mb-1 mr-1 shrink-0 px-6 py-3">
              {asking ? '判断中…' : matched ? `去${SCENE_MAP[matched].short}` : '开始'}
            </button>
          </div>
        </form>

        <div className="mx-auto mt-3 min-h-[2rem] max-w-2xl text-xs">
          {asking ? (
            <p className="pt-1.5 text-ink-400">正在判断这件事属于哪个场景…</p>
          ) : choosing ? (
            <div className="flex flex-wrap items-center justify-center gap-2">
              <span className="text-ink-500">这件事放进哪个场景？</span>
              {SCENE_ORDER.filter(id => SCENE_MAP[id].enabled !== false).map((id) => (
                <button key={id} onClick={() => go(id)} className="chip">
                  <span aria-hidden>{SCENE_MAP[id].icon}</span>{SCENE_MAP[id].name}
                </button>
              ))}
            </div>
          ) : matched ? (
            <p className="pt-1.5 text-water-700">会放进「{SCENE_MAP[matched].name}」，带着这句话直接开聊。</p>
          ) : null}
        </div>
      </div>
    </section>
  )
}

/* ─────────────── 四张场景卡：露出各自的阶段进度 ─────────────── */

function SceneCards({ data }: { data: HomeData }) {
  const { user } = useAuth()
  return (
    <section className="mx-auto max-w-6xl px-5 pt-10">
      <SectionTitle title="四个场景" sub="每个场景里是自己的进度和对话，换场景不会把上一件事弄丢" />
      <div className="grid gap-4 sm:grid-cols-2">
        {SCENE_ORDER.filter(id => SCENE_MAP[id].enabled !== false).map((id, i) => (
          <SceneCard key={id} id={id} index={i} ws={data.ws[id]} showData={!!user && data.loaded} />
        ))}
      </div>
    </section>
  )
}

function SceneCard({ id, index, ws, showData }: { id: WsKind; index: number; ws?: WsFull; showData: boolean }) {
  const meta = SCENE_MAP[id]
  const stages = ws?.stages.filter((s) => s.id !== 'closed') ?? []
  const active = ws?.targets.filter((t) => t.stage !== 'closed') ?? []
  const counts = stages.map((s) => ({ ...s, n: active.filter((t) => t.stage === s.id).length }))
  const next = ws?.events
    .filter((e) => !e.done && e.date.slice(0, 10) >= todayIso())
    .sort((a, b) => a.date.localeCompare(b.date))[0]
  // 考试场景最显眼的是倒计时
  const examDays = id === 'exam' && next ? daysFrom(next.date) : null

  return (
    <Link to={`/workspace?scene=${id}`} className="glass lift stagger flex flex-col p-5" style={stag(index)}>
      <div className="flex items-start gap-3">
        <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-water-100 to-water-200 text-xl">
          {meta.icon}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-base font-bold text-ink-900">{meta.name}</p>
          <p className="mt-0.5 text-xs leading-relaxed text-ink-500">{meta.tagline}</p>
        </div>
        {examDays !== null && (
          <div className="shrink-0 text-right">
            <p className="text-2xl font-bold leading-none tabular-nums text-water-700">{examDays}</p>
            <p className="mt-0.5 text-[11px] text-ink-400">天后开考</p>
          </div>
        )}
      </div>

      {showData && active.length > 0 ? (
        <div className="mt-5">
          {/* 阶段条：宽度按每段里的条目数分，一眼看出卡在哪 */}
          <div className="flex h-1.5 w-full gap-0.5 overflow-hidden rounded-full bg-water-50">
            {counts.filter((c) => c.n > 0).map((c) => (
              <span
                key={c.id}
                className="block h-full bg-gradient-to-r from-water-400 to-water-500"
                style={{ width: `${(c.n / active.length) * 100}%`, opacity: 0.45 + Math.min(c.n, 3) * 0.16 }}
                title={`${c.label} ${c.n}`}
              />
            ))}
          </div>
          <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
            {counts.map((c) => (
              <span key={c.id} className="text-[11px] text-ink-400">
                {c.label}
                <span className={`ml-1 tabular-nums ${c.n > 0 ? 'font-semibold text-ink-700' : 'text-ink-300'}`}>{c.n}</span>
              </span>
            ))}
          </div>
        </div>
      ) : (
        <p className="mt-5 text-xs leading-relaxed text-ink-400">
          {showData ? '还没有记录。进去加一条，或者直接在对话里说一声。' : '登录后这里会显示你在这个场景里的进度。'}
        </p>
      )}

      <p className="mt-auto flex items-center gap-2 border-t border-water-100 pt-3 text-xs text-ink-400" style={{ marginTop: '1rem' }}>
        {showData && active.length > 0 && <span>{active.length} 条在跟</span>}
        {showData && next && (
          <span className="min-w-0 truncate text-water-700">下一项：{next.date.slice(5, 10)} {next.title}</span>
        )}
        <span className="ml-auto shrink-0 text-water-600">进入</span>
      </p>
    </Link>
  )
}

/* ─────────────── 今日 todo + 最近在做 ─────────────── */

function TodayAndRecent({ data }: { data: HomeData }) {
  if (!data.loaded) {
    return (
      <section className="mx-auto grid max-w-6xl gap-4 px-5 pt-10 lg:grid-cols-2">
        <div className="skeleton-water h-48 rounded-water" />
        <div className="skeleton-water h-48 rounded-water" />
      </section>
    )
  }
  return (
    <section className="mx-auto grid max-w-6xl gap-4 px-5 pt-10 lg:grid-cols-2 lg:items-start">
      <TodayTodo data={data} />
      <Recent data={data} />
    </section>
  )
}

const UPCOMING_ICON: Record<string, string> = { deadline: '⏰', test: '📝', interview: '🎤', other: '📌', todo: '☑️' }

function TodayTodo({ data }: { data: HomeData }) {
  // 过期没处理的排最前，其余按日期
  const items = [...data.upcoming].sort((a, b) => a.date.localeCompare(b.date)).slice(0, 7)
  return (
    <div className="glass p-5">
      <div className="mb-3 flex items-baseline justify-between">
        <p className="text-sm font-bold text-ink-900">今日 todo</p>
        <p className="text-[11px] text-ink-400">四个场景里这周要做的事</p>
      </div>
      {items.length === 0 ? (
        <p className="py-4 text-xs leading-relaxed text-ink-400">这周没有截止、考试、面试，也没有到期的待办。</p>
      ) : (
        <div className="space-y-1">
          {items.map((it) => {
            const kind = data.kindOf[it.ws_id]
            const d = daysFrom(it.date)
            const when = d < 0 ? `过期 ${-d} 天` : d === 0 ? '今天' : d === 1 ? '明天' : it.date.slice(5)
            return (
              <Link
                key={it.type + it.id}
                to={kind ? `/workspace?scene=${kind}${it.target_id ? `&target=${encodeURIComponent(it.target_id)}` : ''}` : '/workspace'}
                className="flex items-center gap-2.5 rounded-xl px-2 py-2 transition-colors hover:bg-water-50"
              >
                <span className={`w-14 shrink-0 text-[11px] tabular-nums ${d < 0 ? 'text-accent-coral' : d <= 1 ? 'font-semibold text-water-700' : 'text-ink-400'}`}>
                  {when}
                </span>
                <span className="min-w-0 flex-1 truncate text-sm text-ink-700">
                  {UPCOMING_ICON[it.kind] ?? '📌'} {it.title}
                  {it.org && <span className="text-ink-400"> · {it.org}</span>}
                </span>
                {kind && <span className="shrink-0 text-[11px] text-ink-300">{SCENE_MAP[kind].short}</span>}
              </Link>
            )
          })}
        </div>
      )}
    </div>
  )
}

function Recent({ data }: { data: HomeData }) {
  // 对话和工具结果按时间混在一起；同一个对话里刚出的结果，只留结果那一行
  const outputThreads = new Set(data.outputs.map((o) => o.thread_id).filter(Boolean))
  const rows = [
    ...data.outputs.map((o) => {
      const kind = o.ws_id ? data.kindOf[o.ws_id] : undefined
      return {
        key: 'o' + o.id, at: o.created_at, icon: kind ? SCENE_MAP[kind].icon : '🧩',
        title: o.skill_name, sub: o.hint || '工具结果', kind,
        to: o.thread_id ? `/workspace?thread=${encodeURIComponent(o.thread_id)}` : kind ? `/workspace?scene=${kind}` : '/workspace',
      }
    }),
    ...data.threads.filter((t) => !outputThreads.has(t.id)).map((t) => {
      const kind = SCENE_ORDER.find((k) => k === t.scene)
      return {
        key: 't' + t.id, at: t.updated_at, icon: kind ? SCENE_MAP[kind].icon : '💬',
        title: t.title || '新对话', sub: '对话', kind,
        to: `/workspace?thread=${encodeURIComponent(t.id)}`,
      }
    }),
  ].sort((a, b) => b.at.localeCompare(a.at)).slice(0, 7)

  return (
    <div className="glass p-5">
      <div className="mb-3 flex items-baseline justify-between">
        <p className="text-sm font-bold text-ink-900">最近在做</p>
        <p className="text-[11px] text-ink-400">最近的对话和工具结果，点一下接着做</p>
      </div>
      {rows.length === 0 ? (
        <p className="py-4 text-xs leading-relaxed text-ink-400">还没有对话。在上面说一句你想办的事，或者直接进一个场景。</p>
      ) : (
        <div className="space-y-1">
          {rows.map((r) => (
            <Link key={r.key} to={r.to} className="flex items-center gap-2.5 rounded-xl px-2 py-2 transition-colors hover:bg-water-50">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-white/70 text-sm">{r.icon}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-ink-700">{r.title}</span>
                <span className="block truncate text-[11px] text-ink-300">{r.sub}</span>
              </span>
              <span className="shrink-0 text-[11px] tabular-nums text-ink-300">{r.at.slice(5, 10)}</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}

/* ─────────────── 热门帖子 ─────────────── */

function HotPosts() {
  const { posts } = usePosts()
  const top = [...(posts ?? [])].sort((a, b) => b.likes - a.likes).slice(0, 3)
  if (posts && top.length === 0) return null

  return (
    <section className="relative mt-16">
      <WaveDivider from="#caf0f8" to="#ade8f4" />
      <div className="bg-gradient-to-b from-water-100/60 to-transparent pb-8 pt-4">
        <div className="mx-auto max-w-7xl px-5">
          <SectionTitle
            title="别人是怎么做成的"
            sub="官方示例与用户分享——可以查看结果前后对比，并跳到关联工具"
            action={
              <Link to="/community" className="btn-quiet shrink-0">
                进入社区 →
              </Link>
            }
          />
          <div className="grid gap-4 md:grid-cols-3">
            {top.map((p, i) => (
              <PostCard key={p.id} post={p} index={i} />
            ))}
          </div>
        </div>
      </div>
      <WaveDivider flip from="#ade8f4" to="#caf0f8" />
    </section>
  )
}

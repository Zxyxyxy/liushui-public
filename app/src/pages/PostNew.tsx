import { useSceneCatalog } from '../store/SceneCatalogContext'
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { SCENES } from '../data/scenes'
import type { SceneId } from '../data/types'
import { postApi } from '../lib/api'
import { relatedTools } from '../lib/relatedTools'
import { plainSummary } from '../lib/runResult'
import { useApp } from '../store/AppContext'
import { useAuth } from '../store/AuthContext'
import { useSkills } from '../store/SkillsContext'
import { Empty } from '../components/ui/Ui'

/** 从结果卡片「发布经验帖」跳过来时带的草稿 */
export interface PostDraft {
  toolId?: string
  markdown?: string
}

const DRAFT_KEY = 'liushui.postDraft'
const MAX_TOOLS = 3

/**
 * 写经验帖。两个入口：社区页「写帖子」（空白），结果卡片「发布经验帖」（带上工具和结果摘要）。
 * 写到一半离开会把草稿留在浏览器里，回来接着写；发出去之后清掉。
 */
export function PostNew() {
  useSceneCatalog()
  const { state } = useLocation() as { state?: PostDraft | null }
  const nav = useNavigate()
  const { toast, refreshCredits } = useApp()
  const { user, ready, openAuth } = useAuth()
  const { skills, skillsMap } = useSkills()
  const from = state?.toolId ? skillsMap[state.toolId] : undefined

  const [f, setF] = useState(() => {
    try {
      const saved = localStorage.getItem(DRAFT_KEY)
      if (saved && !state?.toolId) return JSON.parse(saved) as Form
    } catch { /* 没有草稿 */ }
    return blank()
  })
  const [toolQ, setToolQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [postReward, setPostReward] = useState<number | null>(null)

  useEffect(() => { postApi.stats().then((stats) => setPostReward(stats?.post_reward ?? null)) }, [])

  // 从结果卡片过来：工具、场景、标题、摘要先填好
  useEffect(() => {
    if (!from) return
    setF({
      ...blank(),
      title: `用「${from.name}」跑了一次，记录一下过程和结果`,
      scene: from.scene,
      tools: [from.id, ...relatedTools(from, skills, 2).map((t) => t.id)].slice(0, MAX_TOOLS),
      body: state?.markdown ? `${plainSummary(state.markdown, 200)}\n\n` : '',
    })
  }, [from?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    try { localStorage.setItem(DRAFT_KEY, JSON.stringify(f)) } catch { /* 隐私模式 */ }
  }, [f])

  const pickable = useMemo(() => {
    const kw = toolQ.trim()
    return skills
      .filter((t) => !f.tools.includes(t.id))
      .filter((t) => (kw ? `${t.name}${t.promise ?? ''}`.includes(kw) : t.scene === f.scene))
      .slice(0, 8)
  }, [skills, toolQ, f.tools, f.scene])

  const chars = f.body.replace(/\s/g, '').length
  const canSubmit = f.title.trim().length >= 4 && chars >= 20 && !busy

  if (ready && !user) {
    return (
      <div className="mx-auto max-w-3xl px-5 py-20">
        <Empty icon="✍️" title="登录后才能发帖" sub="帖子会挂在你的账号下，之后可以随时删除。" />
        <div className="mt-4 flex justify-center"><button onClick={openAuth} className="btn-water px-5 py-2">登录</button></div>
      </div>
    )
  }

  async function submit() {
    if (!canSubmit) return
    setBusy(true)
    const r = await postApi.create({
      title: f.title.trim(), body: f.body, scene: f.scene, tags: f.tags.split(/[\s,，#]+/).filter(Boolean),
      relatedToolIds: f.tools, anonymous: f.anonymous,
      beforeAfter: f.before.trim() && f.after.trim() ? { before: f.before.trim(), after: f.after.trim() } : undefined,
    })
    setBusy(false)
    if (!r.ok) { toast(r.error, 'warn'); return }
    try { localStorage.removeItem(DRAFT_KEY) } catch { /* ignored */ }
    toast(r.reward ? `帖子已发布，获得 ${r.reward} 积分` : '帖子已发布')
    if (r.reward) refreshCredits()
    nav(`/community/${r.post.id}`, { replace: true })
  }

  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setF((x) => ({ ...x, [k]: e.target.value }))

  return (
    <div className="mx-auto max-w-3xl px-5 pb-12 pt-8">
      <Link to="/community" className="text-xs text-ink-400 hover:text-water-700">← 返回社区</Link>
      <h1 className="mt-3 text-2xl font-bold tracking-tight text-ink-900">写经验帖</h1>
      <p className="mt-1 text-xs text-ink-400">
        手机号、邮箱、证件号会在发布时自动隐去。姓名、学校这类信息请自己检查一遍。
        {postReward !== null && (postReward > 0 ? `每天第一篇送 ${postReward} 积分。` : '当前无发帖积分奖励。')}
      </p>

      <div className="glass-deep mt-5 space-y-4 p-5 sm:p-6">
        <Field label="标题">
          <input value={f.title} onChange={set('title')} maxLength={60} placeholder="一句话说清楚：做了什么、结果怎样"
            className="field" />
        </Field>

        <Field label="场景">
          <div className="flex flex-wrap gap-1.5">
            {SCENES.map((s) => (
              <button key={s.id} type="button" onClick={() => setF((x) => ({ ...x, scene: s.id }))}
                className={`chip ${f.scene === s.id ? 'chip-on' : ''}`}>
                {s.icon} {s.name}
              </button>
            ))}
          </div>
        </Field>

        <Field label="正文" hint={`${chars} 字 · 空一行分段`}>
          <textarea value={f.body} onChange={set('body')} rows={12}
            placeholder={'说说你的情况、怎么做的、结果如何、踩过什么坑。\n\n具体的数字和前后对比最有参考价值。'}
            className="field leading-relaxed" />
        </Field>

        <details className="rounded-2xl bg-water-50/70 p-3" open={!!(f.before || f.after)}>
          <summary className="cursor-pointer text-xs font-semibold text-ink-600">＋ 加一组前后对比（选填）</summary>
          <div className="mt-2.5 grid gap-2 sm:grid-cols-2">
            <textarea value={f.before} onChange={set('before')} rows={3} placeholder="改之前，比如原来的一条简历描述" className="field text-sm" />
            <textarea value={f.after} onChange={set('after')} rows={3} placeholder="改之后" className="field text-sm" />
          </div>
        </details>

        <Field label="用到的工具" hint={`最多 ${MAX_TOOLS} 个，读者看完可以直接用`}>
          <div className="flex flex-wrap gap-1.5">
            {f.tools.map((id) => skillsMap[id] && (
              <button key={id} type="button" title="点一下移除"
                onClick={() => setF((x) => ({ ...x, tools: x.tools.filter((t) => t !== id) }))}
                className="chip chip-on">
                {skillsMap[id].icon} {skillsMap[id].name} ✕
              </button>
            ))}
          </div>
          {f.tools.length < MAX_TOOLS && (
            <div className="mt-2">
              <input value={toolQ} onChange={(e) => setToolQ(e.target.value)} placeholder="搜工具名，不搜就显示当前场景的工具"
                className="field py-1.5 text-xs" />
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {pickable.map((t) => (
                  <button key={t.id} type="button" onClick={() => { setF((x) => ({ ...x, tools: [...x.tools, t.id] })); setToolQ('') }}
                    className="chip">
                    ＋ {t.icon} {t.name}
                  </button>
                ))}
              </div>
            </div>
          )}
        </Field>

        <Field label="标签" hint="选填，空格隔开，最多 5 个">
          <input value={f.tags} onChange={set('tags')} placeholder="秋招 简历 复盘" className="field" />
        </Field>

        <label className="flex cursor-pointer items-start gap-2.5 rounded-2xl bg-water-50/70 p-3">
          <input type="checkbox" checked={f.anonymous} onChange={(e) => setF((x) => ({ ...x, anonymous: e.target.checked }))}
            className="mt-0.5 h-4 w-4 accent-[var(--color-water-500)]" />
          <span className="text-xs leading-relaxed text-ink-700">
            <span className="font-semibold">匿名发布</span>
            <br />
            <span className="text-ink-400">作者显示为「匿名同学」，不显示你的昵称。你仍然可以删除这篇帖子。</span>
          </span>
        </label>
      </div>

      <div className="mt-5 flex gap-2">
        <button onClick={() => nav(-1)} className="btn-ghost flex-1">先不发</button>
        <button onClick={submit} disabled={!canSubmit} className="btn-water flex-[1.4]">
          {busy ? '发布中…' : '发布'}
        </button>
      </div>
      {!canSubmit && !busy && (
        <p className="mt-2 text-center text-[11px] text-ink-400">标题至少 4 个字，正文至少 20 个字</p>
      )}
    </div>
  )
}

interface Form {
  title: string
  scene: SceneId
  body: string
  tools: string[]
  tags: string
  before: string
  after: string
  anonymous: boolean
}

function blank(): Form {
  return { title: '', scene: 'job', body: '', tools: [], tags: '', before: '', after: '', anonymous: true }
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between">
        <label className="text-xs font-semibold text-ink-500">{label}</label>
        {hint && <span className="text-[11px] text-ink-400">{hint}</span>}
      </div>
      {children}
    </div>
  )
}

import { useSceneCatalog } from '../store/SceneCatalogContext'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { SCENE_MAP } from '../data/scenes'
import type { Comment, Post } from '../data/types'
import { postApi } from '../lib/api'
import { usePosts } from '../lib/usePosts'
import { useApp } from '../store/AppContext'
import { useAuth } from '../store/AuthContext'
import { useSkills } from '../store/SkillsContext'
import { PostCard } from '../components/PostCard'
import { CreditPill, Empty, fmt, stag } from '../components/ui/Ui'
import { Bubbles, Ripple } from '../components/water/Water'

export function PostDetail() {
  useSceneCatalog()
  const { id } = useParams()
  const nav = useNavigate()
  const { toast } = useApp()
  const { user, ready, requireLogin } = useAuth()
  const { skillsMap } = useSkills()
  const [post, setPost] = useState<Post | null>(null)
  const [comments, setComments] = useState<Comment[]>([])
  const [missing, setMissing] = useState(false)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!id || !ready) return
    let alive = true
    setMissing(false)
    postApi.get(id).then((r) => {
      if (!alive) return
      if (r) { setPost(r.post); setComments(r.comments) } else setMissing(true)
    })
    return () => { alive = false }
  }, [id, ready, user?.id])

  const { posts: same } = usePosts({ scene: post?.scene ?? '', limit: 4 })

  if (missing) {
    return (
      <div className="mx-auto max-w-3xl px-5 py-20">
        <Empty icon="🫧" title="帖子不存在或已删除" sub="回社区看看别的经验吧。" />
        <div className="mt-4 flex justify-center"><Link to="/community" className="btn-water px-5 py-2">返回社区</Link></div>
      </div>
    )
  }
  if (!post) {
    return <div className="mx-auto max-w-3xl space-y-3 px-5 py-10">{[0, 1, 2].map((i) => <div key={i} className="skeleton-water h-32 rounded-water" />)}</div>
  }

  const scene = SCENE_MAP[post.scene]
  const tools = post.relatedToolIds.map((t) => skillsMap[t]).filter(Boolean)
  const liked = !!post.liked
  const saved = !!post.saved
  const more = (same ?? []).filter((p) => p.id !== post.id).slice(0, 3)

  async function mark(action: 'like' | 'save') {
    if (!post || !requireLogin()) return
    const on = action === 'like' ? !post.liked : !post.saved
    const r = await postApi.mark(post.id, action, on)
    if (!r) { toast('没成功，稍后再试', 'warn'); return }
    setPost((p) => p && { ...p, likes: r.likes, ...(action === 'like' ? { liked: on } : { saved: on }) })
    if (action === 'save') toast(on ? '帖子已收藏' : '已取消收藏', on ? 'ok' : 'info')
  }

  async function removePost() {
    if (!post || !confirm('删除这篇帖子？评论会一起删掉，删了找不回来。')) return
    if (await postApi.remove(post.id)) { toast('帖子已删除', 'info'); nav('/community') }
    else toast('没删成功，稍后再试', 'warn')
  }

  async function share() {
    try {
      await navigator.clipboard.writeText(window.location.href)
      toast('链接已复制')
    } catch {
      toast('复制失败，可以直接复制地址栏的链接', 'warn')
    }
  }

  return (
    <div>
      {/* 封面 */}
      <section className="relative h-56 overflow-hidden sm:h-64" style={{ background: post.cover }}>
        <Bubbles count={16} />
        <svg
          className="absolute bottom-0 left-0 h-16 w-[200%] animate-[wave_18s_linear_infinite]"
          viewBox="0 0 120 12"
          preserveAspectRatio="none"
          aria-hidden
        >
          <path d="M0 7 C 15 1, 30 1, 45 7 S 75 13, 90 7 S 120 1, 120 7 V12 H0Z" fill="rgba(242,252,254,.55)" />
        </svg>
        <svg
          className="absolute bottom-0 left-0 h-12 w-[200%] animate-[wave_12s_linear_infinite_reverse]"
          viewBox="0 0 120 12"
          preserveAspectRatio="none"
          aria-hidden
        >
          <path d="M0 8 C 20 3, 40 3, 60 8 S 100 13, 120 8 V12 H0Z" fill="#f2fcfe" />
        </svg>

        <div className="relative mx-auto flex h-full max-w-3xl flex-col justify-center px-5">
          <Link
            to="/community"
            className="mb-3 self-start rounded-full bg-white/25 px-3 py-1 text-xs font-medium text-white backdrop-blur transition-colors hover:bg-white/40"
          >
            ← 返回社区
          </Link>
          <span className="self-start rounded-full bg-white/85 px-2.5 py-1 text-[11px] font-semibold text-water-700 backdrop-blur">
            {scene.icon} {scene.name}
          </span>
        </div>
      </section>

      <div className="mx-auto max-w-7xl px-5 pb-4">
        <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
          <article className="min-w-0">
            <div className="glass-deep -mt-10 relative p-6 sm:p-8">
              <h1 className="text-2xl font-bold leading-snug tracking-tight text-ink-900 sm:text-3xl">
                {post.title}
              </h1>

              <div className="mt-4 flex flex-wrap items-center gap-3 border-b border-water-100 pb-4">
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-gradient-to-br from-water-100 to-water-300 text-lg">
                  {post.avatar}
                </span>
                <div className="min-w-0">
                  <p className="flex items-center gap-1.5 text-sm font-bold text-ink-900">
                    {post.author}
                    {post.authorBadge && (
                      <span className="rounded bg-water-100 px-1.5 py-px text-[10px] font-medium text-water-700">
                        {post.authorBadge}
                      </span>
                    )}
                  </p>
                  <p className="text-[11px] text-ink-400 tabular-nums">
                    {post.date} · {fmt(post.views)} 浏览
                  </p>
                </div>
                {post.official && (
                  <span className="ml-auto shrink-0 rounded-full bg-water-50 px-2.5 py-1 text-[11px] text-ink-400">官方示例</span>
                )}
                {post.mine && (
                  <button onClick={removePost} className="btn-quiet ml-auto shrink-0 px-3 py-1.5 text-xs text-accent-coral">删除帖子</button>
                )}
              </div>

              {/* 正文 */}
              <div className="mt-5 space-y-4">
                {post.body.map((p, i) => (
                  <p key={i} className="text-[15px] leading-[1.9] text-ink-700">
                    {p}
                  </p>
                ))}
              </div>

              {/* 结果前后对比 */}
              {post.beforeAfter && (
                <div className="mt-6 rounded-2xl border border-water-200/70 bg-water-50/60 p-5">
                  <p className="mb-3 text-sm font-bold text-ink-900">结果前后对比</p>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="rounded-2xl bg-ink-300/8 p-4">
                      <p className="mb-1.5 text-[11px] font-bold text-ink-400">改之前</p>
                      <p className="text-sm leading-relaxed text-ink-500">{post.beforeAfter.before}</p>
                    </div>
                    <div className="rounded-2xl bg-gradient-to-br from-water-100 to-water-200/60 p-4">
                      <p className="mb-1.5 text-[11px] font-bold text-water-700">改之后</p>
                      <p className="text-sm leading-relaxed text-ink-900">{post.beforeAfter.after}</p>
                    </div>
                  </div>
                </div>
              )}

              {/* 标签 */}
              <div className="mt-6 flex flex-wrap gap-1.5">
                {post.tags.map((t) => (
                  <Link key={t} to={`/market?q=${encodeURIComponent(t)}`} className="chip">
                    #{t}
                  </Link>
                ))}
              </div>

              {/* 互动 */}
              <div className="mt-6 flex items-center gap-2 border-t border-water-100 pt-5">
                <Ripple
                  as="button"
                  onClick={() => mark('like')}
                  className={`inline-flex items-center gap-1.5 rounded-full px-5 py-2.5 text-sm font-semibold transition-all duration-300 ${
                    liked
                      ? 'bg-gradient-to-r from-water-500 to-water-400 text-white shadow-[0_8px_20px_-8px_rgba(0,180,216,.9)]'
                      : 'border border-water-200 bg-white/70 text-ink-500 hover:border-water-400 hover:text-water-700'
                  }`}
                >
                  <span className={liked ? 'animate-[bob_1.2s_ease-in-out]' : ''}>♥</span>
                  <span className="tabular-nums">{post.likes}</span>
                </Ripple>
                <button
                  onClick={() => mark('save')}
                  className={`btn-ghost ${saved ? 'border-water-400 bg-water-100 text-water-800' : ''}`}
                >
                  {saved ? '★ 已收藏' : '☆ 收藏'}
                </button>
                <button onClick={share} className="btn-ghost">
                  分享
                </button>
              </div>
            </div>

            {/* 评论 */}
            <div className="glass mt-4 p-6">
              <p className="text-sm font-bold text-ink-900">
                评论 <span className="text-ink-300 tabular-nums">({post.comments})</span>
              </p>

              <form
                onSubmit={async (e) => {
                  e.preventDefault()
                  if (!draft.trim() || busy || !requireLogin()) return
                  setBusy(true)
                  const r = await postApi.comment(post.id, draft.trim())
                  setBusy(false)
                  if (!r.ok) { toast(r.error, 'warn'); return }
                  setComments((c) => [r.comment, ...c])
                  setPost((p) => p && { ...p, comments: p.comments + 1 })
                  setDraft('')
                  toast('评论已发布')
                }}
                className="mt-4 flex gap-3"
              >
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-water-100 text-sm font-bold text-water-700">
                  {user ? user.nickname.slice(0, 1).toUpperCase() : '🐠'}
                </span>
                <div className="min-w-0 flex-1">
                  <textarea
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    rows={2}
                    placeholder={user ? '说点什么，或者问作者一个具体的问题…' : '登录后可以评论'}
                    className="field resize-none"
                  />
                  <div className="mt-2 flex justify-end">
                    <button type="submit" disabled={!draft.trim() || busy} className="btn-water px-5 py-2 text-sm">
                      {busy ? '发布中…' : '发布'}
                    </button>
                  </div>
                </div>
              </form>

              <div className="mt-5 space-y-4">
                {comments.length === 0 && <p className="py-4 text-center text-xs text-ink-400">还没有评论，来说第一句</p>}
                {comments.map((c, i) => (
                  <div
                    key={c.id}
                    className="stagger flex gap-3"
                    style={stag(i)}
                  >
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-water-100 text-base">
                      {c.avatar}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline gap-2">
                        <p className="text-sm font-bold text-ink-900">{c.user}</p>
                        <span className="text-[11px] text-ink-300 tabular-nums">{c.date}</span>
                      </div>
                      <p className="mt-1 text-sm leading-relaxed text-ink-700">{c.text}</p>
                      {c.mine && (
                        <div className="mt-1.5 flex gap-3 text-[11px] text-ink-400">
                          <button
                            onClick={async () => {
                              if (!confirm('删除这条评论？')) return
                              if (!(await postApi.removeComment(c.id))) { toast('没删成功，稍后再试', 'warn'); return }
                              setComments((xs) => xs.filter((x) => x.id !== c.id))
                              setPost((p) => p && { ...p, comments: Math.max(0, p.comments - 1) })
                            }}
                            className="transition-colors hover:text-accent-coral"
                          >
                            删除
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </article>

          {/* 侧栏：帖子带动工具使用 */}
          <aside className="space-y-4 lg:sticky lg:top-24 lg:self-start">
            <div className="glass-deep p-5" style={{ boxShadow: 'var(--shadow-water-glow)' }}>
              <p className="text-sm font-bold text-ink-900">这篇用到的工具</p>
              <p className="mt-1 text-[11px] text-ink-400">看完直接开始，不用再去搜</p>

              <div className="mt-3.5 space-y-2.5">
                {tools.map((t, i) => (
                  <div
                    key={t.id}
                    className="rounded-2xl border border-water-200/70 bg-white/70 p-3.5 transition-all duration-300 hover:border-water-400 hover:shadow-water-sm"
                  >
                    <div className="flex items-start gap-2.5">
                      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-water-100 text-base">
                        {t.icon}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <Link
                            to={`/tool/${t.id}`}
                            className="truncate text-sm font-bold text-ink-900 hover:text-water-700"
                          >
                            {t.name}
                          </Link>
                          {i === 0 && (
                            <span className="shrink-0 rounded bg-water-500 px-1.5 py-px text-[10px] font-bold text-white">
                              主要
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 line-clamp-2 text-[11px] leading-relaxed text-ink-500">
                          {t.promise}
                        </p>
                      </div>
                    </div>
                    <div className="mt-2.5 flex items-center justify-between">
                      <CreditPill credits={t.credits} />
                      <button
                        onClick={() => nav(`/workspace?scene=${t.scene}`, { state: { openTool: t.id } })}
                        className="rounded-full bg-gradient-to-r from-water-500 to-water-400 px-3.5 py-1.5 text-xs font-semibold text-white transition-all duration-300 hover:shadow-[0_6px_16px_-6px_rgba(0,180,216,.9)]"
                      >
                        直接运行 →
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="glass p-4">
              <p className="text-xs font-bold text-ink-900">你也有类似经验？</p>
              <p className="mt-1.5 text-[11px] leading-relaxed text-ink-500">
                写下你的经历和用到的工具，帮到下一个人。发帖还能拿积分奖励。
              </p>
              <Link to="/community/new" className="btn-ghost mt-3 w-full justify-center text-xs">
                写一篇经验帖
              </Link>
            </div>
          </aside>
        </div>

        {/* 相关阅读 */}
        {more.length > 0 && (
          <div className="mt-12">
            <div className="mb-5">
              <h2 className="text-xl font-bold tracking-tight text-ink-900">同场景的其他经验</h2>
              <div className="rule-water mt-2.5 w-14" />
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              {more.map((p, i) => (
                <PostCard key={p.id} post={p} index={i} />
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { progressApi, type ChatThread, type PendingProgress } from '../lib/api'
import { localDay, markReviewed, reviewedToday, subscribeProgressChange } from '../lib/progressReview'
import { ProgressConfirm } from './ProgressConfirm'
import './progress-review.css'

/** 每日汇总只读已有建议；打开/稍后都不写业务数据。按账号 key 挂载。 */
export function ProgressReview({ userId, autoStart, threads, onOpenThread }: {
  userId: string
  autoStart: boolean
  threads: ChatThread[]
  onOpenThread: (id: string) => void
}) {
  const [rows, setRows] = useState<PendingProgress[]>([])
  const [loaded, setLoaded] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [day, setDay] = useState(localDay)
  const [seen, setSeen] = useState(() => reviewedToday(userId, localDay()))
  const alive = useRef(false)
  const generation = useRef(0)
  const resolved = useRef(new Set<string>())
  const trigger = useRef<HTMLButtonElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const id = useId()

  const refresh = useCallback(async () => {
    const ticket = ++generation.current
    setLoading(true)
    setError('')
    const result = await progressApi.list()
    if (!alive.current || ticket !== generation.current) return
    setLoading(false)
    if (!result) { setError('暂时无法读取待确认进度，请重试。'); return }
    setRows(result.items.filter((r) => !resolved.current.has(r.id)))
    setLoaded(true)
  }, [])

  useEffect(() => {
    alive.current = true
    const timer = window.setTimeout(refresh, 0)
    return () => { alive.current = false; clearTimeout(timer) }
  }, [refresh])

  useEffect(() => subscribeProgressChange((change) => {
    if (change.userId !== userId) return
    resolved.current.add(change.id)
    setRows((items) => items.filter((r) => r.id !== change.id))
    refresh()
  }), [userId, refresh])

  // 长时间不关页面也按本地日历换日；失败可通过重试或重新进入恢复。
  useEffect(() => {
    function checkDay() {
      const next = localDay()
      if (day !== next) { setDay(next); setSeen(reviewedToday(userId, next)); refresh() }
    }
    const timer = window.setInterval(checkDay, 60_000)
    window.addEventListener('focus', checkDay)
    return () => { clearInterval(timer); window.removeEventListener('focus', checkDay) }
  }, [userId, day, refresh])

  useEffect(() => {
    if (seen || !loaded || loading || error || (!autoStart && !open)) return
    // 给新手引导的关闭和焦点恢复留出时间；期间开始输入会取消弹出。
    const timer = window.setTimeout(() => {
      if (!reviewedToday(userId, day)) {
        if (rows.length && !open) setOpen(true)
        markReviewed(userId, day)
      }
      setSeen(true)
    }, 350)
    return () => clearTimeout(timer)
  }, [autoStart, seen, loaded, loading, error, open, rows.length, userId, day])

  useEffect(() => {
    if (!open) return
    const el = dialog.current
    const returnFocus = trigger.current
    el?.showModal()
    heading.current?.focus()
    return () => { el?.close(); returnFocus?.focus({ preventScroll: true }) }
  }, [open])

  function show() {
    setSeen(reviewedToday(userId, day))
    setOpen(true)
    refresh()
  }
  function close() {
    if (busy) return
    if (loaded && !loading && !error) markReviewed(userId, day)
    // 主动关闭载入/错误态也不立刻重弹，但失败不持久化为今天已读。
    setSeen(true)
    setOpen(false)
  }

  const groups = new Map<string, PendingProgress[]>()
  for (const row of rows) {
    const key = row.thread_id || row.id
    groups.set(key, [...(groups.get(key) ?? []), row])
  }

  return <>
    <button ref={trigger} onClick={show} aria-haspopup="dialog" className="btn-quiet shrink-0 px-2 py-1.5 text-xs">
      待确认{error ? ' · 重试' : rows.length ? ` · ${rows.length}${rows.length >= 30 ? '+' : ''}` : ''}
    </button>
    {open && createPortal(<dialog ref={dialog} className="progress-review" aria-labelledby={`${id}-title`} aria-describedby={`${id}-description`}
      onCancel={(e) => { e.preventDefault(); close() }}>
      <header className="review-header">
        <div><h2 ref={heading} tabIndex={-1} id={`${id}-title`}>确认一下你的新进度</h2>
          <p id={`${id}-description`}>这些来自你之前的对话。核对后记入进展，继续往前走。</p></div>
        <button disabled={busy} onClick={close} aria-label="关闭待确认进度" className="btn-quiet px-2 py-1">✕</button>
      </header>
      <div className="review-content" aria-busy={loading}>
        {error && <div className="review-error" role="alert">{error}<button disabled={loading || busy} onClick={refresh}>重新加载</button></div>}
        {loading && <p role="status" className="review-status">正在读取待确认进度…</p>}
        {loaded && !rows.length && !loading && !error && <div className="review-empty" role="status"><span aria-hidden>✓</span><h3>暂时没有待确认的进度</h3><p>聊天中提到投递、面试或申请的新进展时，流水会先请你确认，再记入进展。</p></div>}
        {[...groups].map(([key, items]) => {
          const tid = items[0].thread_id
          const thread = threads.find((t) => t.id === tid)
          return <section key={key} className="review-group">
            <div className="review-source"><h3>{thread?.title || '对话中的进度'}</h3>
              {tid && <button disabled={busy} onClick={() => { close(); onOpenThread(tid) }}>查看对话</button>}</div>
            {items.map((row) => <article key={row.id} className="review-entry">
              <div className="review-meta"><span>{row.scene === 'abroad' ? '留学申请' : row.scene === 'job' ? '求职' : '对话记录'}</span><time dateTime={row.created_at}>{formatTime(row.created_at)}</time></div>
              <blockquote><span>你说</span>{row.quote || row.items.map((it) => it.quote).filter(Boolean).join('；') || '请查看原对话核对进度'}</blockquote>
              <ProgressConfirm pid={row.id} items={row.items} review disabled={busy} onBusyChange={setBusy} onDone={() => {}} />
            </article>)}
          </section>
        })}
        {rows.length >= 30 && <p className="review-status">先展示最近 30 组，处理后会继续载入更早的待确认进度。</p>}
      </div>
      <footer className="review-footer"><p>每天提醒一次 · 稍后仍可从顶栏「待确认」打开</p><button disabled={busy} onClick={close} className="btn-quiet px-4 py-2 text-sm">{rows.length ? '稍后处理' : '返回进展'}</button></footer>
    </dialog>, document.body)}
  </>
}

function formatTime(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

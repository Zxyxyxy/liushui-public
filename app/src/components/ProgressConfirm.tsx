import { useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { progressApi, type ProgressItem } from '../lib/api'
import { useApp } from '../store/AppContext'
import { useAuth } from '../store/AuthContext'
import { notifyProgressChange } from '../lib/progressReview'

const EVENT_ICON: Record<string, string> = { interview: '🎤', test: '📝', deadline: '⏰', other: '📌' }

function describe(it: ProgressItem): { icon: string; text: string } {
  const org = it.org ? `${it.org} · ` : ''
  const abroad = it.ws === 'abroad'
  switch (it.type) {
    case 'target': return abroad
      ? { icon: '🎓', text: `新申请：${it.org}${it.role ? ` · ${it.role}` : ''}` }
      : { icon: '🏢', text: `新投递：${it.org}${it.role ? ` · ${it.role}` : ''}` }
    case 'role': return { icon: '🏷️', text: `${it.org} 补充${abroad ? '项目' : '岗位'}：${it.role}` }
    case 'stage': return { icon: '➡️', text: `${org}进入「${it.stage_label}」` }
    case 'event': return { icon: EVENT_ICON[it.kind ?? 'other'], text: `${org}${it.title}` }
    default: return { icon: '☑️', text: `${org}待办：${it.text}` }
  }
}

/**
 * 回答下面的确认条：后台从用户这句话里识别出的求职 / 留学进度，可能在回答写完之前就弹出来。
 * 每条都能勾掉或改日期，确认后才写进工作台；忽略的整组不会再弹。鼠标停在一条上能看到依据的原话。
 */
export function ProgressConfirm({ pid, items, onDone, review = false, disabled = false, onBusyChange }: {
  /** 待确认队列里的编号：确认、忽略都按它处理，处理过的下次不会再弹 */
  pid: string
  items: ProgressItem[]
  onDone: (applied: boolean) => void
  review?: boolean
  disabled?: boolean
  onBusyChange?: (busy: boolean) => void
}) {
  const inScene = useLocation().pathname === '/workspace'
  const { toast } = useApp()
  const { user } = useAuth()
  const [rows, setRows] = useState(items.map((it) => ({ it, on: true })))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submitting = useRef(false)
  const locked = busy || disabled
  const picked = rows.filter((r) => r.on).map((r) => r.it)

  function patch(i: number, f: Partial<ProgressItem>) {
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, it: { ...r.it, ...f } } : r)))
  }

  function toggle(i: number) {
    setRows((rs) => {
      const next = rs.map((r, j) => (j === i ? { ...r, on: !r.on } : r))
      // 取消新投递时，挂在它下面的阶段、日程、待办也一起取消，否则写进去会找不到归属
      const it = rs[i].it
      if (it.type === 'target' && rs[i].on) {
        return next.map((r) => (r.it.new_org === it.org && (r.it.ws ?? 'job') === (it.ws ?? 'job') ? { ...r, on: false } : r))
      }
      // 重新勾选依附项时，也带上新投递/申请，避免产生无归属的日程。
      if (!rs[i].on && it.new_org) {
        return next.map((r) => r.it.type === 'target' && r.it.org === it.new_org && (r.it.ws ?? 'job') === (it.ws ?? 'job') ? { ...r, on: true } : r)
      }
      return next
    })
  }

  async function save(ignore = false) {
    if (submitting.current || disabled || !user) return
    if (!ignore && picked.some((it) => it.type === 'event' && !it.date)) {
      setError('请补充日程日期，或取消勾选这条日程')
      return
    }
    submitting.current = true
    setBusy(true)
    onBusyChange?.(true)
    setError('')
    const apply = !ignore && picked.length > 0
    const result = await (apply ? progressApi.apply(pid, picked) : progressApi.dismiss(pid))
    submitting.current = false
    setBusy(false)
    onBusyChange?.(false)
    if (!result.ok) {
      if (result.stale) {
        toast('这组进度已处理，已同步列表', 'info')
        notifyProgressChange({ userId: user.id, id: pid, applied: true })
        onDone(false)
      } else { setError(result.error); toast(result.error, 'warn') }
      return
    }
    notifyProgressChange({ userId: user.id, id: pid, applied: apply })
    if (!apply) { toast('已忽略这组建议，进展未改动', 'info'); onDone(false); return }
    const r = result.counts
    const parts = [r.targets && `${r.targets} 条${picked.some((x) => x.type === 'target' && x.ws === 'abroad') ? (picked.some((x) => x.type === 'target' && x.ws !== 'abroad') ? '投递 / 申请' : '申请') : '投递'}`, r.roles && `${r.roles} 个岗位`, r.stages && `${r.stages} 个阶段`, r.events && `${r.events} 个日程`, r.todos && `${r.todos} 条待办`].filter(Boolean)
    toast(parts.length ? `已更新进展：${parts.join('、')}` : '没有需要更新的内容', parts.length ? 'ok' : 'info')
    onDone(true)
  }

  return (
    <div className={review ? 'min-w-0' : 'w-full max-w-xl rounded-2xl border border-water-200 bg-white/80 px-4 py-3'}>
      <p className="text-xs font-semibold text-water-700">{review ? '建议更新 · 只加入勾选的内容' : '识别到这些进度，要记入进展吗？'}</p>
      <ul className="mt-2 space-y-2">
        {rows.map(({ it, on }, i) => {
          const d = describe(it)
          return (
            <li key={i} className="flex flex-wrap items-start gap-x-2 gap-y-1.5" title={`依据：「${it.quote}」`}>
              <button
                type="button" role="checkbox" aria-checked={on} disabled={locked}
                onClick={() => toggle(i)}
                aria-label={`${on ? '不加入' : '加入'}：${d.text}`}
                className={`mt-0.5 grid h-[18px] w-[18px] shrink-0 place-items-center rounded-md border-2 text-[10px] text-white transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-water-700 disabled:opacity-50 ${
                  on ? 'border-water-500 bg-gradient-to-br from-water-400 to-water-600' : 'border-water-300 bg-white'
                }`}
              >
                {on && '✓'}
              </button>
              <span className={`min-w-0 flex-1 basis-[160px] break-words text-sm ${on ? 'text-ink-900' : 'text-ink-500 line-through'}`}>
                {d.icon} {d.text}{review && <small className="ml-1 text-ink-500">（{it.ws === 'abroad' ? '留学' : '求职'}）</small>}
              </span>
              {(it.type === 'event' || it.type === 'todo') && (
                <input
                  type="date"
                  aria-label={`${d.text}的日期`}
                  value={(it.type === 'event' ? it.date : it.due) ?? ''}
                  onChange={(e) => patch(i, it.type === 'event' ? { date: e.target.value } : { due: e.target.value })}
                  disabled={!on || locked}
                  className="field w-36 shrink-0 py-1 text-xs"
                />
              )}
            </li>
          )
        })}
      </ul>
      {error && <p role="alert" className="mt-3 text-xs text-red-700">{error}。你的选择和日期已保留。</p>}
      {review && <p className="mt-3 text-[11px] text-ink-500">确认后，未勾选的建议会一并忽略。暂时不确定可点「稍后处理」。</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button onClick={() => save()} disabled={locked} className="btn-water px-4 py-1.5 text-xs">
          {busy ? '处理中…' : picked.length ? `记入进展（${picked.length}）` : '忽略这组'}
        </button>
        {picked.length > 0 && <button onClick={() => save(true)} disabled={locked} className="btn-quiet px-3 py-1.5 text-xs">{review ? '忽略这组' : '忽略'}</button>}
        {/* 场景页里工作台就在左边，不用再给入口 */}
        {!inScene && <Link to="/workspace" className="ml-auto text-[11px] text-ink-400 hover:text-water-700">打开进展 →</Link>}
      </div>
    </div>
  )
}

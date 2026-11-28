import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { wsApi, type ChatArtifact, type WsFull, type WsKind } from '../lib/api'
import { useApp } from '../store/AppContext'
import { Modal } from './ui/Ui'

// 每个场景里「一条记录」叫什么、新建时放在哪个阶段
const WORDS: Record<WsKind, { item: string; role: string; ws: string; where: string; orgPh: string; rolePh: string; stage: string }> = {
  job: { item: '投递', role: '岗位', ws: '秋招', where: '那家公司', orgPh: '公司，如：字节跳动', rolePh: '岗位，如：产品经理实习', stage: 'applied' },
  abroad: { item: '申请', role: '项目', ws: '留学申请', where: '那所学校', orgPh: '学校，如：UCL', rolePh: '项目，如：Business Analytics MSc', stage: 'prep' },
  exam: { item: '科目', role: '考试类型', ws: '期末考试', where: '那门课', orgPh: '科目，如：高等数学', rolePh: '考试类型，如：期末', stage: 'review' },
  study: { item: '作业', role: '要交什么', ws: '学习提效', where: '那份作业', orgPh: '课程或作业，如：数字信号处理报告', rolePh: '要交什么，如：8000 字报告', stage: 'doing' },
}

/**
 * 工具结果在运行成功时已经由服务端存进对应场景的工作台了。这里做的是「归到某条记录」：
 * 选一条已有的投递 / 申请 / 科目 / 作业，或者新建一条，结果就挂到它下面。
 */
export function SaveToWorkspace({ art, onClose }: { art: ChatArtifact | null; onClose: () => void }) {
  const { toast } = useApp()
  const nav = useNavigate()
  const loc = useLocation()
  const [ws, setWs] = useState<WsFull | null>(null)
  const [picked, setPicked] = useState<string | null>(null)
  const [org, setOrg] = useState('')
  const [role, setRole] = useState('')
  const [busy, setBusy] = useState(false)
  // 结果归到它所在场景的工作台；改版前的结果没有场景，按求职算
  const kind: WsKind = art?.scene && art.scene in WORDS ? (art.scene as WsKind) : 'job'
  const w = WORDS[kind]

  useEffect(() => {
    if (!art) return
    setPicked(null); setOrg(''); setRole('')
    let alive = true
    wsApi.create(kind).then(async (id) => {
      const full = id ? await wsApi.get(id) : null
      if (!alive) return
      setWs(full)
      const cur = full?.outputs.find((o) => o.id === art.output_id)?.target_id
      if (cur) setPicked(cur)
    })
    return () => { alive = false }
  }, [art, kind])

  if (!art) return null
  const stageLabel = (id: string) => ws?.stages.find((s) => s.id === id)?.label ?? id

  async function save() {
    if (!art?.output_id || !ws) return
    setBusy(true)
    let targetId = picked
    if (picked === 'new') {
      const t = await wsApi.addTarget(ws.id, { org: org.trim(), role: role.trim(), stage: w.stage })
      targetId = t?.id ?? null
    }
    const ok = targetId ? await wsApi.updateOutput(art.output_id, { target_id: targetId }) : null
    setBusy(false)
    if (!ok) { toast('没保存成功，稍后再试', 'warn'); return }
    toast(`${art.name} 的结果已归到这条${w.item}`)
    onClose()
    // 已经在工作台里：留在当前对话，打开进度看板定位到这条记录；否则进这个场景
    if (loc.pathname === '/workspace') {
      const q = new URLSearchParams(loc.search)
      q.set('target', targetId!)
      nav(`${loc.pathname}?${q}`, { replace: true })
    } else {
      nav(`/workspace?scene=${kind}&target=${encodeURIComponent(targetId!)}`)
    }
  }

  const canSave = !!art.output_id && (picked === 'new' ? !!org.trim() : !!picked)

  return (
    <Modal open onClose={onClose}>
      <h3 className="text-lg font-bold text-ink-900">归到哪条{w.item}？</h3>
      <p className="mt-1 text-xs leading-relaxed text-ink-400">
        {art.output_id
          ? `这份结果已经自动保存在「进展」里。选一条${w.item}，它就会出现在${w.where}下面。`
          : '这份结果是旧版生成的，没有保存在「进展」里。重新运行一次就会自动保存。'}
      </p>

      {art.output_id && (
        <div className="mt-4 max-h-[46vh] space-y-2 overflow-y-auto pr-1">
          {(ws?.targets ?? []).map((t) => (
            <button
              key={t.id}
              onClick={() => setPicked(t.id)}
              className={`flex w-full items-center gap-3 rounded-2xl border p-3 text-left transition-colors ${
                picked === t.id ? 'border-water-400 bg-water-100/70' : 'border-water-200/70 bg-white/70 hover:border-water-400'
              }`}
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-bold text-ink-900">{t.org}</span>
                <span className="block truncate text-[11px] text-ink-500">{[t.role, t.city].filter(Boolean).join(' · ') || `未填${w.role}`}</span>
              </span>
              <span className="shrink-0 rounded-md bg-water-50 px-1.5 py-0.5 text-[11px] text-water-700">{stageLabel(t.stage)}</span>
              {picked === t.id && <span className="shrink-0 text-water-600">✓</span>}
            </button>
          ))}

          <button
            onClick={() => setPicked('new')}
            className={`w-full rounded-2xl border border-dashed p-3 text-left text-sm transition-colors ${
              picked === 'new' ? 'border-water-400 bg-water-50 text-water-800' : 'border-water-300 text-ink-500 hover:border-water-500'
            }`}
          >
            + 新建一条{w.item}
          </button>
          {picked === 'new' && (
            <div className="grid gap-2 sm:grid-cols-2">
              <input value={org} onChange={(e) => setOrg(e.target.value)} placeholder={w.orgPh} className="field py-2 text-sm" />
              <input value={role} onChange={(e) => setRole(e.target.value)} placeholder={w.rolePh} className="field py-2 text-sm" />
            </div>
          )}
        </div>
      )}

      <div className="mt-5 flex gap-2">
        <button onClick={onClose} className="btn-ghost flex-1">{art.output_id ? '先不归类' : '知道了'}</button>
        {art.output_id && (
          <button disabled={!canSave || busy} onClick={save} className="btn-water flex-[1.4]">
            {busy ? '保存中…' : `归到这条${w.item}`}
          </button>
        )}
      </div>
    </Modal>
  )
}

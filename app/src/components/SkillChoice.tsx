import { useState } from 'react'
import { useEffect, useRef } from 'react'
import { useSkills } from '../store/SkillsContext'
import type { Tool } from '../data/types'
import { trackRecommendationEvent } from '../lib/api'

/**
 * 同类备选选择：同一件事有几款侧重不同的工具，把各自的侧重、适合谁、输出什么摆出来，
 * 让用户自己挑。内容全部来自 skill 数据：recommendReason / compareDims；还没整理过的工具，
 * 维度退回它已有的「适用场景」和「需要提供」，没有的就不显示，不编话凑数。
 */
export function SkillChoice({
  skillIds,
  recommendationId,
  disabled,
  onPick,
}: {
  skillIds: string[]
  recommendationId?: string
  disabled?: boolean
  onPick: (tool: Tool) => void
}) {
  const { skillsMap } = useSkills()
  const tools = skillIds.map((id) => skillsMap[id]).filter(Boolean)
  if (tools.length === 0) return null

  return (
    <div className="@container w-full max-w-3xl" style={{ animation: 'rise .3s ease-out both' }}>
      <p className="mb-2 text-xs text-ink-500">{tools.length > 1 ? `为你挑了 ${tools.length} 款相关工具，对比后选一款继续：` : '这个工具可以帮你：'}</p>
      <div className={`grid gap-2.5 ${tools.length > 1 ? '@2xl:grid-cols-2' : ''}`}>
        {tools.map((t, i) => (
          <ChoiceCard key={t.id} tool={t} top={i === 0 && tools.length > 1} disabled={disabled}
            recommendationId={recommendationId} onPick={onPick} />
        ))}
      </div>
    </div>
  )
}

/**
 * 一款备选：默认只露名字、侧重、一句话和推荐理由，按钮就在名字旁边；
 * 侧重 / 适合 / 输出这些对比细节收在「看详细对比」里，窄栏里不会一屏只放得下一张卡。
 */
function ChoiceCard({ tool: t, top, disabled, recommendationId, onPick }: {
  tool: Tool; top: boolean; disabled?: boolean; recommendationId?: string; onPick: (tool: Tool) => void
}) {
  const [open, setOpen] = useState(false)
  const dims = dimsOf(t)
  const cardRef = useRef<HTMLDivElement>(null)
  const exposureSent = useRef(false)
  useEffect(() => {
    const node = cardRef.current
    if (!node || !recommendationId || exposureSent.current) return
    const expose = () => {
      if (exposureSent.current) return
      exposureSent.current = true
      void trackRecommendationEvent(recommendationId, t.id, 'exposure')
    }
    if (!('IntersectionObserver' in window)) { expose(); return }
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting && entry.intersectionRatio >= 0.5)) {
        expose()
        observer.disconnect()
      }
    }, { threshold: [0.5] })
    observer.observe(node)
    return () => observer.disconnect()
  }, [recommendationId, t.id])
  return (
    <div ref={cardRef} className={`glass-deep flex flex-col p-3.5 ${top ? 'ring-1 ring-water-300' : ''}`}>
      <div className="flex items-start gap-2.5">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-water-100 text-base">{t.icon}</span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1">
            <p className="text-sm font-bold text-ink-900">{t.name}</p>
            {top && <span className="rounded-full bg-water-500 px-1.5 py-px text-[10px] font-semibold text-white">平台推荐</span>}
            {t.variantLabel && (
              <span className="rounded-md bg-amber-50 px-1.5 py-px text-[10px] font-medium text-amber-600 ring-1 ring-amber-200/70 ring-inset">
                侧重：{t.variantLabel}
              </span>
            )}
          </div>
          <p className="mt-1 text-xs leading-relaxed text-ink-500">{t.promise}</p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <button onClick={() => { if (recommendationId) void trackRecommendationEvent(recommendationId, t.id, 'click'); onPick(t) }} disabled={disabled} className={top ? 'btn-water px-3.5 py-1.5 text-xs' : 'btn-ghost px-3.5 py-1.5 text-xs'}>
            用这个
          </button>
          <span className="text-[11px] text-ink-400 tabular-nums">{t.credits} 积分</span>
        </div>
      </div>

      {t.recommendReason && (
        <p className="mt-2.5 rounded-xl bg-water-50/80 px-3 py-2 text-xs leading-relaxed text-ink-700">
          <span className="font-semibold text-water-700">推荐理由：</span>
          <Hl text={t.recommendReason} />
        </p>
      )}

      {(dims || t.sourceInfo?.repo) && (
        <>
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            aria-expanded={open}
            className="mt-2 self-start text-[11px] font-medium text-water-600 hover:text-water-800"
          >
            {open ? '收起详细对比 ▴' : '看详细对比 ▾'}
          </button>
          {open && (
            <div className="mt-2 space-y-1.5 border-t border-water-100 pt-2">
              {dims && orderedDims(dims).map(([k, v]) => (
                <div key={k} className="grid grid-cols-[2.25rem_1fr] gap-2 text-xs leading-relaxed">
                  <dt className="font-semibold text-ink-400">{k}</dt>
                  <dd className="min-w-0 text-ink-700"><Hl text={v} /></dd>
                </div>
              ))}
              {t.sourceInfo?.repo && <p className="pt-0.5 text-[11px] text-ink-400">方法依据：{t.sourceInfo.origin}</p>}
            </div>
          )}
        </>
      )}
    </div>
  )
}

/** 对比维度：整理过的用整理结果；没整理的退回已有的适用场景和所需信息 */
function dimsOf(t: Tool): Record<string, string> | null {
  if (t.compareDims && Object.keys(t.compareDims).length > 0) return t.compareDims
  const d: Record<string, string> = {}
  if (t.goodFor?.length) d['适合'] = t.goodFor.join('、')
  if (t.needs?.length) d['需要'] = t.needs.join('、')
  return Object.keys(d).length ? d : null
}

/** 维度的固定顺序：先说侧重，再说适合谁、输出什么，最后是要注意的 */
const DIM_ORDER = ['侧重', '适合', '输出', '需要', '注意']

function orderedDims(d: Record<string, string>): [string, string][] {
  const rank = (k: string) => (DIM_ORDER.includes(k) ? DIM_ORDER.indexOf(k) : DIM_ORDER.length)
  return Object.entries(d).sort((a, b) => rank(a[0]) - rank(b[0]))
}

/** 把文案里 **这样标出来** 的关键短语渲染成荧光笔高亮加粗；其余原样 */
function Hl({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g)
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith('**') && p.endsWith('**') && p.length > 4 ? (
          <strong
            key={i}
            className="rounded-[3px] bg-[linear-gradient(transparent_55%,rgba(255,196,64,.55)_55%)] px-0.5 font-bold text-ink-900"
          >
            {p.slice(2, -2)}
          </strong>
        ) : (
          <span key={i}>{p}</span>
        ),
      )}
    </>
  )
}

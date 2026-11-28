import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { dismissWorkspaceGuide, needsWorkspaceGuide } from '../lib/workspaceGuide'
import './workspace-guide.css'

const STEPS = [
  { title: '先选一个场景', description: '在左侧下拉框切换求职、留学、考试和提效。先选「求职」，一起走一遍。', action: '选择求职场景', target: 'scene' },
  { title: '说说你想完成什么', description: '说清目标，附上简历、JD 或课件。这里已经准备好一份示例，试着发送。', action: '发送示例需求', target: 'composer' },
  { title: '核对材料，再运行工具', description: '流水会推荐合适的工具。先看材料和积分说明，确认后才开始执行。', action: '模拟运行，查看结果', target: 'tool' },
  { title: '结果有归处，进度由你确认', description: '用左侧「进展」找回工具结果，底部输入框仍可继续对话。求职、留学的新进度会先请你确认，再记录。', action: '结束演示，开始使用', target: 'result' },
] as const

export function WorkspaceGuide({ userId, autoStart, onOpenChange }: { userId: string; autoStart: boolean; onOpenChange?: (open: boolean) => void }) {
  const [seen, setSeen] = useState(() => !needsWorkspaceGuide(userId))
  const open = autoStart && !seen
  useEffect(() => { onOpenChange?.(open) }, [open, onOpenChange])

  function close() {
    dismissWorkspaceGuide(userId)
    setSeen(true)
  }

  return open ? <Walkthrough onClose={close} /> : null
}

type Rect = { left: number; top: number; width: number; height: number }
type Position = { spot: Rect; left: number; top: number }

/** 全屏原生 dialog 锁住真实页面；示例只存在于这一层，关闭即丢弃。 */
function Walkthrough({ onClose }: { onClose: () => void }) {
  const [step, setStep] = useState(0)
  const [position, setPosition] = useState<Position | null>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const returnFocus = useRef<HTMLElement | null>(null)
  const stage = useRef<HTMLDivElement>(null)
  const card = useRef<HTMLDivElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const id = useId()
  const current = STEPS[step]
  const next = () => step === STEPS.length - 1 ? onClose() : setStep(step + 1)

  useLayoutEffect(() => {
    const el = dialog.current!
    returnFocus.current = document.querySelector<HTMLElement>('[data-workspace-composer]')
    const overflow = document.body.style.overflow
    el.showModal()
    document.body.style.overflow = 'hidden'
    return () => {
      el.close()
      document.body.style.overflow = overflow
      if (returnFocus.current?.isConnected) returnFocus.current.focus()
    }
  }, [])

  useLayoutEffect(() => {
    const workspace = document.querySelector('[data-guide-workspace]')
    const demo = stage.current!
    const tooltip = card.current!
    let frameId = 0
    function measure() {
      const w = document.documentElement.clientWidth
      const h = window.innerHeight
      const narrow = w < 1150
      const bounds = workspace?.getBoundingClientRect()
      const frame = { left: bounds?.left ?? 0, top: bounds?.top ?? 64, width: bounds?.width ?? w, height: h - (bounds?.top ?? 64) }
      Object.assign(demo.style, { left: `${frame.left}px`, top: `${frame.top}px`, width: `${frame.width}px`, height: `${frame.height}px` })
      demo.style.setProperty('--guide-reserve', narrow ? `${tooltip.offsetHeight + 24}px` : '16px')
      const target = demo.querySelector<HTMLElement>(`[data-guide-target="${current.target}"]`)
      if (!target) return
      // 宽屏和手机使用同一套流程；手机给底部说明预留空间。
      const r = target.getBoundingClientRect()
      const spot = { left: Math.max(8, r.left - 6), top: Math.max(frame.top + 4, r.top - 6), width: Math.min(r.width + 12, w - 16), height: r.height + 12 }
      const cw = tooltip.offsetWidth
      const ch = tooltip.offsetHeight
      let left = Math.max(12, Math.min(spot.left, w - cw - 12))
      let top = spot.top + spot.height + 20
      if (narrow) { left = Math.max(12, (w - cw) / 2); top = h - ch - 12 }
      else if (spot.left + spot.width + cw + 36 < w) { left = spot.left + spot.width + 20; top = Math.max(20, spot.top) }
      else if (spot.top - ch - 20 > frame.top) { top = spot.top - ch - 20 }
      else if (top + ch > h - 12 && spot.left > cw + 36) { left = spot.left - cw - 20; top = spot.top }
      top = Math.max(12, Math.min(top, h - ch - 12))
      setPosition({ spot, left, top })
    }
    function schedule() { cancelAnimationFrame(frameId); frameId = requestAnimationFrame(measure) }
    measure()
    const observer = new ResizeObserver(schedule)
    observer.observe(demo)
    observer.observe(tooltip)
    if (workspace) observer.observe(workspace)
    window.addEventListener('resize', schedule)
    demo.addEventListener('scroll', schedule, true)
    return () => { cancelAnimationFrame(frameId); observer.disconnect(); window.removeEventListener('resize', schedule); demo.removeEventListener('scroll', schedule, true) }
  }, [current.target])

  const positioned = position !== null
  useLayoutEffect(() => {
    if (positioned) heading.current?.focus({ preventScroll: true })
  }, [step, positioned])

  const spot = position?.spot
  return createPortal(
    <dialog ref={dialog} className="workspace-guide" aria-labelledby={`${id}-title`} aria-describedby={`${id}-description`}
      onCancel={(e) => { e.preventDefault(); onClose() }}>
      <div ref={stage} className="guide-stage" inert aria-hidden="true"><DemoWorkspace step={step} /></div>
      <div className="guide-blocker" />
      {spot && <svg className="guide-shade" width="100%" height="100%" aria-hidden="true">
        <defs><mask id={`${id}-mask`}><rect width="100%" height="100%" fill="white" /><rect width={spot.width} height={spot.height} x={spot.left} y={spot.top} rx="14" fill="black" /></mask></defs>
        <rect width="100%" height="100%" fill="rgba(40, 47, 54, 0.66)" mask={`url(#${id}-mask)`} />
      </svg>}
      {spot && <button className="guide-spot" style={spot} onClick={next} aria-label={current.action} />}
      <div ref={card} className="guide-coach" style={{ left: position?.left ?? 12, top: position?.top ?? 12, visibility: position ? 'visible' : 'hidden' }}>
        <div className="guide-meta"><span>新手引导 · {step + 1} / {STEPS.length}</span><button onClick={onClose}>跳过引导</button></div>
        <h2 ref={heading} id={`${id}-title`} tabIndex={-1}>{current.title}</h2>
        <p id={`${id}-description`}>{current.description}</p>
        <div className="guide-note">示例体验 · 不扣积分，不保存演示数据</div>
        <div className="guide-actions">
          {step > 0 ? <button className="guide-back" onClick={() => setStep(step - 1)}>上一步</button> : <span className="guide-count">约 1 分钟</span>}
          <button className="guide-next" onClick={next}>{current.action}</button>
        </div>
        <div className="guide-track" aria-hidden="true">{STEPS.map((s, i) => <span key={s.target} className={i <= step ? 'is-complete' : ''} />)}</div>
      </div>
    </dialog>, document.body,
  )
}

function DemoWorkspace({ step }: { step: number }) {
  return <div className="guide-workspace">
    <aside className={`guide-rail ${step === 0 ? 'guide-rail-first' : ''}`}>
      <div className="guide-scene-label">当前场景</div>
      <div className="guide-scene-select" data-guide-target="scene">{step === 0 ? '未选场景 / 未归类' : '求职实习'} <span>⌄</span></div>
      <div className="guide-switch">
        <span className={step < 3 ? 'selected' : ''}><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 5h14a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3h-8l-6 3V8a3 3 0 0 1 3-3Z" /></svg>对话</span>
        <span className={step === 3 ? 'selected' : ''}><svg aria-hidden="true" viewBox="0 0 24 24"><rect x="3.5" y="3.5" width="7" height="7" rx="1.2" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.2" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.2" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.2" /></svg>进展</span>
      </div>
      {step > 0 && <div className="guide-thread">产品实习简历诊断 <small>示例</small></div>}
      <div className="guide-new"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M12 4v16m-8-8h16" /></svg>新对话</div>
    </aside>
    <section className="guide-main">
      <header className="guide-header"><div><strong>{step === 0 ? '新对话' : step === 3 ? '求职实习进展' : '产品实习简历诊断'}</strong><small>演示中的内容均为虚构</small></div></header>
      <div className={`guide-content guide-step-${step}`}>
        {step === 0 && <div className="guide-welcome">
          <h3>这学期想做成什么？</h3><p>从左侧选择一个场景，把对话和进度放在一起。</p>
        </div>}
        {step === 1 && <>
          <div className="guide-greeting"><h3>💼 求职</h3><p>从简历、投递到面试，在这里一步步准备。</p></div>
          <div className="guide-composer" data-guide-target="composer"><div className="guide-file">📄 示例简历.pdf <small>已读取</small></div><p>我想申请产品经理实习，帮我诊断简历，找出最需要补充的经历。</p><div className="guide-composer-bottom"><span>📎 添加材料</span><b>发送 ↑</b></div></div>
        </>}
        {step === 2 && <>
          <div className="guide-message">我想申请产品经理实习，帮我诊断简历。</div>
          <div className="guide-tool" data-guide-target="tool"><small>流水推荐的工具</small><h3>简历诊断</h3><div className="guide-field"><span>目标岗位</span><strong>产品经理实习</strong></div><div className="guide-field"><span>简历材料</span><strong>📄 示例简历.pdf</strong></div><div className="guide-tool-bottom"><span>首次诊断 <strong>免费</strong></span><b>确认运行</b></div></div>
        </>}
        {step === 3 && <div className="guide-results" data-guide-target="result"><div className="guide-result-tabs"><strong>工具结果 <span>1</span></strong><span>投递与日程</span></div>
          <article className="guide-result"><small>✓ 已记入求职进展 · 示例</small><h3>产品实习 · 简历诊断</h3><p>优先补充项目中的个人贡献与量化成果，让经历更贴合岗位。</p><div className="guide-result-links">查看结果　 复制　 下载</div></article>
          <div className="guide-pending"><strong>对话中的进度确认 · 示例</strong><p>对话里提到「星河科技已经投递」</p><span>准备中 → 已投递</span><b>确认更新</b></div>
        </div>}
      </div>
      {step === 3 && <div className="guide-sticky-composer">继续说你想完成的事… <span>发送</span></div>}
    </section>
  </div>
}

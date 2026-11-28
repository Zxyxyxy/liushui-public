import { useEffect, useRef, useState } from 'react'

/**
 * 左右分栏中间的拖动条：拖动改比例，双击恢复默认，键盘左右键微调。
 * 只管「左边占多少」这一个数（0–1），由外面决定怎么用、存在哪。
 */
export function SplitHandle({
  ratio,
  onChange,
  onReset,
  min,
  max,
  containerRef,
  label = '拖动调整工作台和对话的宽度，双击恢复默认',
}: {
  ratio: number
  onChange: (r: number) => void
  onReset: () => void
  min: number
  max: number
  /** 两栏外面那一层：按它的宽度换算比例 */
  containerRef: React.RefObject<HTMLElement | null>
  label?: string
}) {
  const [dragging, setDragging] = useState(false)
  const clamp = (r: number) => Math.min(max, Math.max(min, r))
  // 拖动中的回调放 ref 里，免得每次渲染重新绑全局事件
  const onChangeRef = useRef(onChange)
  onChangeRef.current = onChange

  useEffect(() => {
    if (!dragging) return
    const move = (e: PointerEvent) => {
      const box = containerRef.current?.getBoundingClientRect()
      if (!box || box.width <= 0) return
      onChangeRef.current(Math.min(max, Math.max(min, (e.clientX - box.left) / box.width)))
    }
    const up = () => setDragging(false)
    // 拖动时整页不选中文字、鼠标保持左右箭头，松手在哪都算结束
    const prev = { cursor: document.body.style.cursor, select: document.body.style.userSelect }
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
    return () => {
      document.body.style.cursor = prev.cursor
      document.body.style.userSelect = prev.select
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      window.removeEventListener('pointercancel', up)
    }
  }, [dragging, containerRef, min, max])

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={Math.round(min * 100)}
      aria-valuemax={Math.round(max * 100)}
      aria-valuenow={Math.round(ratio * 100)}
      tabIndex={0}
      title="拖动调整宽度，双击恢复默认"
      onPointerDown={(e) => { e.preventDefault(); setDragging(true) }}
      onDoubleClick={onReset}
      onKeyDown={(e) => {
        if (e.key === 'ArrowLeft') { e.preventDefault(); onChange(clamp(ratio - 0.02)) }
        else if (e.key === 'ArrowRight') { e.preventDefault(); onChange(clamp(ratio + 0.02)) }
        else if (e.key === 'Enter') { e.preventDefault(); onReset() }
      }}
      className="group relative hidden w-3 shrink-0 cursor-col-resize touch-none select-none outline-none min-[860px]:block"
    >
      {/* 细线 + 中间的小把手；拖动或聚焦时变深 */}
      <span
        className={`absolute inset-y-2 left-1/2 w-px -translate-x-1/2 rounded-full transition-colors ${
          dragging ? 'bg-water-500' : 'bg-water-200 group-hover:bg-water-400 group-focus-visible:bg-water-500'
        }`}
      />
      <span
        className={`absolute left-1/2 top-1/2 flex h-10 w-2.5 -translate-x-1/2 -translate-y-1/2 flex-col items-center justify-center gap-0.5 rounded-full border bg-white transition-colors ${
          dragging ? 'border-water-500' : 'border-water-200 group-hover:border-water-400 group-focus-visible:border-water-500'
        }`}
      >
        {[0, 1, 2].map((i) => (
          <span key={i} className={`h-0.5 w-0.5 rounded-full ${dragging ? 'bg-water-500' : 'bg-water-300 group-hover:bg-water-500'}`} />
        ))}
      </span>
    </div>
  )
}

import { useEffect, useState } from 'react'
import { fetchExport } from '../lib/exportDoc'

/** Preview the same self-contained file that users download; model HTML never runs directly. */
export function InterviewReport({ html, outputId }: { html?: string; outputId?: string }) {
  const [loaded, setLoaded] = useState('')
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    let cancelled = false
    setLoaded('')
    setError('')
    if (!html && outputId) {
      void fetchExport(outputId, 'html', 'full').then(async (result) => {
        if (cancelled) return
        if (!result.ok) { setError(result.error); return }
        if (!result.file.blob.type.startsWith('text/html')) { setError('报告格式不正确，请重试。'); return }
        const content = await result.file.blob.text()
        if (!cancelled) setLoaded(content)
      }).catch(() => { if (!cancelled) setError('读取报告失败，请重试。') })
    }
    return () => { cancelled = true }
  }, [html, outputId, retry])
  if (error) return <div role="alert" className="rounded-xl bg-white p-6 text-sm text-ink-600">
    <p>{error}</p><button type="button" onClick={() => setRetry(v => v + 1)} className="btn-quiet mt-3">重试 HTML 预览</button>
  </div>
  if (!html && !loaded) return <p role="status" className="p-6 text-sm text-ink-500">
    {outputId ? '正在打开 HTML 面试报告…' : '这份结果尚未生成 HTML，请重新运行对应的面试工具。'}
  </p>
  return <iframe title="面试 HTML 报告" srcDoc={html || loaded}
    sandbox="allow-scripts allow-modals" referrerPolicy="no-referrer"
    className="h-[78vh] min-h-[480px] w-full rounded-xl border border-water-100 bg-white" />
}

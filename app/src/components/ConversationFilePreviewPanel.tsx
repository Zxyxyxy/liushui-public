import { useEffect, useState } from 'react'
import type { ConversationFile } from '../lib/conversationFiles'
import { fetchExport } from '../lib/exportDoc'
import { Markdown } from '../lib/markdown'
import { JdDecodeReport } from './JdDecodeReport'
import { DownloadMenu } from './DownloadMenu'
import { InterviewReport } from './InterviewReport'

type PreviewMode = 'content' | 'word' | 'pdf'

export function ConversationFilePreviewPanel({
  artifacts,
  active,
  onSelect,
  onClose,
  onContinue,
  wide,
}: {
  artifacts: ConversationFile[]
  active?: ConversationFile
  onSelect: (key: string) => void
  onClose: () => void
  onContinue: () => void
  wide: boolean
}) {
  const [mode, setMode] = useState<PreviewMode>('content')
  const [copyStatus, setCopyStatus] = useState('')

  useEffect(() => {
    setMode('content')
    setCopyStatus('')
  }, [active?.key])
  async function copy() {
    if (!active) return
    try { await navigator.clipboard.writeText(active.output); setCopyStatus('已复制') }
    catch { setCopyStatus('复制失败，请检查剪贴板权限') }
  }

  return (
    <aside id="conversation-file-preview" aria-label="对话文件预览"
      onKeyDown={(event) => { if (event.key === 'Escape') { event.stopPropagation(); onClose() } }}
      className="conversation-file-panel">
      <header className="shrink-0 border-b border-water-100 bg-white px-3 py-3 sm:px-4">
        <div className="flex min-w-0 items-center gap-2">
          <div className="min-w-0 flex-1">
            <h2 className="text-sm font-bold text-ink-900">文件预览</h2>
            <p className="mt-0.5 text-[11px] text-ink-400">生成结果会留在当前对话中</p>
          </div>
          {!wide && <button type="button" onClick={onClose} aria-label="返回对话"
            className="shrink-0 rounded-lg border border-water-200 px-2.5 py-1.5 text-xs font-semibold text-water-800 hover:bg-water-50">
            返回对话
          </button>}
          {wide && <button type="button" onClick={onClose} aria-label="关闭文件预览"
            className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-lg text-ink-400 hover:bg-water-50 hover:text-ink-800">
            ×
          </button>}
        </div>
        {artifacts.length > 0 && (
          <div className="mt-3 flex min-w-0 flex-wrap items-center gap-2">
            <label className="sr-only" htmlFor="conversation-preview-file">选择生成结果</label>
            <select id="conversation-preview-file" value={active?.key ?? ''} onChange={(event) => onSelect(event.target.value)}
              className="min-w-0 flex-1 rounded-lg border border-water-200 bg-water-50/70 px-2.5 py-2 text-xs font-semibold text-ink-800 outline-none focus-visible:ring-2 focus-visible:ring-water-500">
              {[...artifacts].reverse().map((artifact) => (
                <option key={artifact.key} value={artifact.key}>{artifact.name} · 第 {artifact.ordinal} 份</option>
              ))}
            </select>
            {active && <DownloadMenu outputId={active.output_id} skillId={active.skill_id} name={active.name} text={active.output} html={active.output_html}
              className="shrink-0 rounded-lg border border-water-200 bg-white px-2.5 py-2 text-xs font-semibold text-water-800 hover:bg-water-50" />}
            {active && <button type="button" onClick={onContinue}
              className="shrink-0 rounded-lg bg-water-600 px-2.5 py-2 text-xs font-semibold text-white hover:bg-water-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-water-700">
              继续修改
            </button>}
          </div>
        )}
        {active && (
          <div className="mt-3 flex items-center justify-between gap-2">
            <div role="group" aria-label="预览格式" className="flex min-w-0 rounded-lg bg-water-50 p-1">
              {([['content', '内容'], ['word', 'Word'], ['pdf', 'PDF']] as const).map(([value, label]) => (
                <button key={value} type="button" aria-pressed={mode === value} onClick={() => setMode(value)}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-water-700 ${mode === value ? 'bg-white text-water-800 shadow-sm' : 'text-ink-500 hover:text-water-700'}`}>
                  {value === 'content' && ['interview-q', 'interview-review'].includes(active.skill_id) ? 'HTML 报告' : label}
                </button>
              ))}
            </div>
            <button type="button" onClick={copy} className="shrink-0 rounded-md px-2 py-1.5 text-xs text-ink-500 hover:bg-water-50">复制内容</button>
          </div>
        )}
        {copyStatus && <p role="status" className="mt-2 text-xs text-ink-500">{copyStatus}</p>}
      </header>

      <div key={active?.key} className="min-h-0 flex-1 overflow-y-auto p-3 sm:p-4">
        {!active ? (
          <div className="grid h-full min-h-48 place-items-center rounded-xl border border-dashed border-water-200 bg-white/70 p-6 text-center">
            <div><span className="text-2xl" aria-hidden="true">▤</span><p className="mt-2 text-sm font-semibold text-ink-700">这里会显示对话生成的文件</p><p className="mt-1 text-xs leading-relaxed text-ink-400">在左侧运行简历、文书或其他工具，结果会自动出现在这里。</p></div>
          </div>
        ) : mode === 'pdf' ? (
          <FilePdfPreview key={`${active.key}:${active.output}`} file={active} />
        ) : mode === 'content' && ['interview-q', 'interview-review'].includes(active.skill_id) && (active.output_html || active.output_id) ? (
          <InterviewReport key={`${active.key}:${active.output}`} html={active.output_html} outputId={active.output_id} />
        ) : (
          <article className={`mx-auto min-h-full w-full rounded-xl border border-water-100 bg-white p-4 shadow-[0_2px_10px_rgba(10,37,64,.04)] sm:p-6 ${mode === 'word' ? 'max-w-[760px] sm:p-9' : 'max-w-4xl'}`}>
            {mode === 'word' && <p className="mb-5 border-b border-water-100 pb-3 text-right text-[11px] text-ink-400">Word 内容预览 · 分页与字体以下载文件为准</p>}
            <div className="break-words">{active.skill_id === 'jd-decode' && mode === 'content'
              ? <JdDecodeReport markdown={active.output} />
              : <Markdown text={active.output} />}</div>
          </article>
        )}
      </div>
    </aside>
  )
}

function FilePdfPreview({ file }: { file: ConversationFile }) {
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    if (!file.output_id) return
    let cancelled = false
    let objectUrl = ''
    setUrl('')
    setError('')
    fetchExport(file.output_id, 'pdf', 'full').then((result) => {
      if (cancelled) return
      if (!result.ok) setError(result.error)
      else if (result.file.blob.type !== 'application/pdf') setError('服务器没有返回 PDF，请重试或下载其他格式。')
      else { objectUrl = URL.createObjectURL(result.file.blob); setUrl(objectUrl) }
    })
    return () => { cancelled = true; if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [file.output_id, retry])
  if (!file.output_id) return <p className="rounded-xl bg-white p-6 text-sm leading-relaxed text-ink-500">这份结果尚未保存，暂时无法生成 PDF。可查看内容或下载 Markdown。</p>
  if (error) return <div className="rounded-xl border border-accent-coral/20 bg-white p-6 text-center">
    <p role="alert" className="text-sm text-accent-coral">{error}</p>
    <button type="button" onClick={() => setRetry((value) => value + 1)} className="btn-quiet mt-3 px-3 py-1.5 text-xs">重试预览</button>
  </div>
  if (!url) return <p role="status" className="grid min-h-64 place-items-center text-sm text-ink-500">正在生成 PDF 预览…</p>
  return <iframe title={`${file.name} PDF 预览`} src={url} className="h-full min-h-64 w-full rounded-xl border border-water-100 bg-white" />
}

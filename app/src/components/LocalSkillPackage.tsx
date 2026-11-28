import { useState } from 'react'
import type { Tool } from '../data/types'
import { authFetch } from '../lib/auth'
import { useAuth } from '../store/AuthContext'

const API_BASE = import.meta.env.VITE_API_BASE || '/api'

export function LocalSkillPackage({ tool }: { tool: Tool }) {
  const { requireLogin } = useAuth()
  const [downloading, setDownloading] = useState(false)
  const [error, setError] = useState('')
  const [downloaded, setDownloaded] = useState(false)
  const [previewFailed, setPreviewFailed] = useState(false)
  const info = tool.localPackage
  if (!info) return null
  const endpoint = `/skills/${encodeURIComponent(tool.id)}/local-package`

  async function download() {
    if (!info || downloading || !requireLogin()) return
    setDownloading(true)
    setError('')
    setDownloaded(false)
    try {
      const response = await authFetch(endpoint)
      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw new Error(data.error || '下载失败，请稍后重试')
      }
      if (!response.headers.get('Content-Type')?.includes('application/zip')) {
        throw new Error('服务器没有返回部署包，请稍后重试')
      }
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.href = url
      link.download = info.filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
      setDownloaded(true)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '连不上服务器，请稍后重试')
    } finally {
      setDownloading(false)
    }
  }

  return (
    <section aria-labelledby="local-skill-title" className="mb-5 rounded-2xl border border-water-200 bg-white/90 p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="local-skill-title" className="text-lg font-bold text-ink-900">{info.name}</h2>
        <span className="text-xs text-ink-500">v{info.version}</span>
      </div>
      <p className="mt-2 max-w-prose text-sm leading-relaxed text-ink-700">
        把完整原简历留在左侧，右侧展开两段精批：原文摘录、黑红改写，以及帮你补出真实细节的追问。
      </p>
      {info.hasPreview && !previewFailed && (
        <figure className="my-4">
          <a href={`${API_BASE}${endpoint}/preview`} target="_blank" rel="noreferrer"
            className="block rounded-lg border border-water-100 focus-visible:outline-2 focus-visible:outline-water-700">
            <img src={`${API_BASE}${endpoint}/preview`} alt="双段精批版式样例：左侧保留原简历，右侧展示改写与补充问题"
              className="h-auto w-full rounded-lg" loading="lazy" onError={() => setPreviewFailed(true)} />
          </a>
          <figcaption className="mt-2 text-xs leading-relaxed text-ink-500">
            合成测试材料，仅展示排版，不是真实用户简历或本轮模型实跑。点击可查看大图。
          </figcaption>
        </figure>
      )}
      {previewFailed && <p className="my-3 text-sm text-ink-500">样例图片暂时无法加载，不影响下载部署包。</p>}
      <p className="mt-3 text-sm leading-relaxed text-ink-700">
        默认先诊断，每轮问 1–2 个问题，等你回答后再改写。可随时跳过或要求先出初稿；不补造经历、数字和个人贡献。
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button type="button" className="btn-water px-5 py-2.5" onClick={download} disabled={downloading}>
          {downloading ? '正在准备部署包…' : '下载本地 Skill'}
        </button>
        <span className="text-xs text-ink-500">下载不扣流水积分 · 本地运行需自备 AI 客户端</span>
      </div>
      {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
      {downloaded && <p role="status" className="mt-3 text-sm text-water-800">下载已开始，安装步骤见下方说明及包内 references/local-install.md。</p>}
      <details className="mt-4 border-t border-water-100 pt-3">
        <summary className="cursor-pointer text-sm font-semibold text-water-800">安装与使用说明</summary>
        <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm leading-relaxed text-ink-700">
          <li>解压后保留完整 resume-fix 文件夹，放入 AI 客户端的 Skills 目录；已有同名版本时先备份。</li>
          <li>按包内说明安装 Python 3.10+ 和依赖。支持加载 Skill 的客户端负责对话与模型调用，脚本负责本地 PDF 渲染。</li>
          <li>提供原 PDF 和目标岗位，说“用 $resume-fix 修改简历”。完成问答后会生成精批 PDF 和 PNG。</li>
        </ol>
        <p className="mt-3 text-xs leading-relaxed text-ink-500">
          部署包不含真实简历、密钥或内网配置。模型服务可能收费；公司部署前需核对 PyMuPDF 的 AGPL／商业许可证。
        </p>
      </details>
      <p className="mt-4 rounded-lg bg-water-50 px-3 py-2 text-xs leading-relaxed text-ink-700">
        这是独立安装版。页面上的“开始使用”仍运行网站现有流程，尚不会自动生成上面的双段精批 PDF。
      </p>
    </section>
  )
}

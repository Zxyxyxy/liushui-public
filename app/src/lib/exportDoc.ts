import { authFetch } from './auth'

/** full 完整结果 / resume 只要「完整优化版简历」/ practice 每题留作答框 */
export type ExportMode = 'full' | 'resume' | 'practice'
export type ExportFormat = 'docx' | 'pdf' | 'html'
export type ExportFile = { blob: Blob; name: string }
export type ExportResult = { ok: true; file: ExportFile } | { ok: false; error: string }

async function errorOf(resp: Response, fallback: string) {
  try { return (await resp.json()).error || fallback } catch { return fallback }
}

/** 请求 Word / PDF / HTML：下载和应用内预览共用同一个服务端导出结果。 */
export async function fetchExport(outputId: string, format: ExportFormat, mode: ExportMode): Promise<ExportResult> {
  try {
    const resp = await authFetch(`/ws-outputs/${encodeURIComponent(outputId)}/export?format=${format}&mode=${mode}`)
    if (!resp.ok) return { ok: false, error: await errorOf(resp, '文件生成失败，稍后再试') }
    const m = resp.headers.get('Content-Disposition')?.match(/filename\*=UTF-8''([^;]+)/i)
    let name = `结果.${format}`
    try { if (m) name = decodeURIComponent(m[1]) } catch { /* 用默认名 */ }
    return { ok: true, file: { blob: await resp.blob(), name } }
  } catch {
    return { ok: false, error: '连不上服务器，稍后再试' }
  }
}

/** 下载导出文件：点了才让服务端现转。返回错误文案，成功返回 null */
export async function downloadExport(outputId: string, format: ExportFormat, mode: ExportMode): Promise<string | null> {
  const result = await fetchExport(outputId, format, mode)
  if (!result.ok) return result.error
  try {
    const url = URL.createObjectURL(result.file.blob)
    const a = document.createElement('a')
    a.href = url
    a.download = result.file.name
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    return null
  } catch {
    return '文件下载失败，稍后再试'
  }
}

import { authFetch, IDENTITY_CHANGED_EVENT } from '../lib/auth'
import { useEffect, useState } from 'react'

export async function adminApi<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await authFetch(`/admin${path}`, { method, signal,
    ...(body === undefined ? {} : { body: JSON.stringify(body) }) })
  const data = await response.json()
  if (!response.ok || !data.success) {
    if (response.status === 403) window.dispatchEvent(new Event(IDENTITY_CHANGED_EVENT))
    throw new Error(data.error || '读取失败，请重试')
  }
  return data as T
}

// These records come from multiple existing management endpoints; field shapes are
// defined by each page's column/form configuration, never accepted as permissions.
export type Row = Record<string, any>
export type Column = [string, string]

export function useRecords(endpoint: string) {
  const [revision, setRevision] = useState(0)
  const key = `${endpoint}:${revision}`
  const [result, setResult] = useState<{ key: string; data: Row; error: string } | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    adminApi<Row>(endpoint, 'GET', undefined, controller.signal).then(data => {
      if (!controller.signal.aborted) setResult({ key, data, error: '' })
    }).catch(e => {
      if (!controller.signal.aborted) setResult({ key, data: { items: [] }, error: e.message })
    })
    return () => controller.abort()
  }, [endpoint, key])
  const current = result?.key === key ? result : null
  return { data: current?.data || { items: [] }, loading: !current, error: current?.error || '', reload: () => setRevision(r => r + 1) }
}
export const sceneNames: Record<string, string> = { job: '求职', abroad: '留学', exam: '期末考试', study: '学习提效' }
const labels: Record<string, string> = {
  active: '已启用', inactive: '已停用', restricted: '已限制', pending: '待审核', rejected: '已驳回',
  draft: '草稿', visible: '公开', hidden: '已隐藏', open: '待处理', closed: '已处理',
  free: '免费套餐', credits: '积分包', membership: '会员套餐', completed: '已完成', fulfilled: '已发放',
  gift: '赠送', compensation: '补偿', purchased: '购买', legacy: '历史余额', owner: '所有者',
  operator: '运营管理员', viewer: '只读管理员', grant: '发放', spend: '消耗', refund: '退回',
  expiry: '到期', post: '帖子', comment: '评论', review: '评价', success: '成功', failed: '失败',
}
export function display(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.map(display).join(' / ') || '暂无'
  if (typeof value === 'boolean') return value ? '已启用' : '未启用'
  if (typeof value === 'object') return JSON.stringify(value)
  const s = String(value)
  if (/^\d{4}-\d{2}-\d{2}T/.test(s)) return new Date(s).toLocaleString('zh-CN', { hour12: false })
  return labels[s] || sceneNames[s] || s
}

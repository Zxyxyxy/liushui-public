const STORAGE_PREFIX = 'liushui.workspaceGuide.v2.'
const dismissed = new Set<string>()

export function needsWorkspaceGuide(userId: string) {
  if (dismissed.has(userId)) return false
  try { return localStorage.getItem(STORAGE_PREFIX + userId) !== 'seen' } catch { return true }
}

export function dismissWorkspaceGuide(userId: string) {
  dismissed.add(userId)
  try { localStorage.setItem(STORAGE_PREFIX + userId, 'seen') } catch { /* 本次页面会话以内存标记兜底 */ }
}

const PREFIX = 'liushui.progressReview.v1.'
const checked = new Map<string, string>()
const CHANGE = 'liushui:progress-reviewed'

/** 用本地日历日期，不用 UTC，避免国内用户在上午 8 点换日。 */
export function localDay() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function reviewedToday(userId: string, day: string) {
  try { return localStorage.getItem(PREFIX + userId) === day || checked.get(userId) === day }
  catch { return checked.get(userId) === day }
}

export function markReviewed(userId: string, day: string) {
  checked.set(userId, day)
  try { localStorage.setItem(PREFIX + userId, day) } catch { /* 本次页面会话以内存兜底 */ }
}

export type ProgressChange = { userId: string; id: string; applied: boolean }
export function notifyProgressChange(detail: ProgressChange) {
  window.dispatchEvent(new CustomEvent(CHANGE, { detail }))
}
export function subscribeProgressChange(listener: (change: ProgressChange) => void) {
  const handle = (e: Event) => listener((e as CustomEvent<ProgressChange>).detail)
  window.addEventListener(CHANGE, handle)
  return () => window.removeEventListener(CHANGE, handle)
}

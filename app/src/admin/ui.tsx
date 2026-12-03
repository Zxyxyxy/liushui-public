import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { display, type Column, type Row } from './api'

export function PageHead({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return <header className="adm-page-head"><div><h1>{title}</h1><p>{description}</p></div><div className="adm-actions">{children}</div></header>
}
export function Notice({ children, error = false }: { children: ReactNode; error?: boolean }) {
  return children ? <p className={`adm-notice ${error ? 'adm-error' : ''}`} role={error ? 'alert' : 'status'}>{children}</p> : null
}
export function DataTable({ items, columns, loading = false, actions, empty = '暂无记录。', search = true, controls, className = '', renderCell }: {
  items: Row[]; columns: Column[]; loading?: boolean; actions?: (row: Row) => ReactNode; empty?: string; search?: boolean; controls?: ReactNode; className?: string; renderCell?: (row: Row, key: string) => ReactNode
}) {
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const visible = items.filter(row => !query || (JSON.stringify(row) + Object.values(row).map(display).join(' ')).toLowerCase().includes(query.toLowerCase()))
  const pageCount = Math.max(1, Math.ceil(visible.length / 20))
  const current = Math.min(page, pageCount - 1)
  return <section className={`adm-table-box ${className}`}>
    {search && <div className="adm-toolbar"><input type="search" value={query} onChange={e => { setQuery(e.target.value); setPage(0) }} placeholder="搜索当前列表" aria-label="搜索当前列表" />{controls}<span>{visible.length} 条记录</span></div>}
    {loading ? <p className="adm-empty" role="status">正在读取…</p> : <div className="adm-table-scroll"><table><thead><tr>{columns.map(([key, label]) => <th key={key}>{label}</th>)}{actions && <th>操作</th>}</tr></thead><tbody>
      {visible.slice(current * 20, (current + 1) * 20).map((row, i) => <tr key={`${row.kind || ''}:${row.id || row.code || row.skill_id || row.scene || 'row'}:${current * 20 + i}`}>
        {columns.map(([key, label]) => <td key={key} data-label={label}>{renderCell?.(row, key) ?? <span title={display(row[key])}>{key === 'active' || key === 'enabled' ? display(!!row[key]) : key === 'snapshot' ? display(row[key]?.name) : display(row[key])}</span>}</td>)}
        {actions && <td data-label="操作"><div className="adm-actions">{actions(row)}</div></td>}
      </tr>)}
    </tbody></table>{!visible.length && <p className="adm-empty">{query ? '没有匹配记录，请调整搜索条件。' : empty}</p>}</div>}
    {visible.length > 20 && <div className="adm-pagination"><button disabled={current === 0} onClick={() => setPage(current - 1)}>上一页</button><span>{current + 1} / {pageCount}</span><button disabled={current + 1 >= pageCount} onClick={() => setPage(current + 1)}>下一页</button></div>}
  </section>
}

export function Dialog({ title, onClose, children, busy = false, className = '' }: { title: string; onClose: () => void; children: ReactNode; busy?: boolean; className?: string }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    ref.current?.showModal()
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = overflow; previous?.focus() }
  }, [])
  return createPortal(<dialog ref={ref} className={`adm-dialog ${className}`} aria-labelledby="adm-dialog-title" onCancel={e => { e.preventDefault(); if (!busy) onClose() }}>
    <div className="adm-dialog-head"><h2 id="adm-dialog-title">{title}</h2><button type="button" aria-label="关闭" disabled={busy} onClick={onClose}>×</button></div>{children}
  </dialog>, document.body)
}

export type Field = { key: string; label: string; type?: 'text' | 'email' | 'password' | 'number' | 'textarea' | 'select' | 'checkbox' | 'datetime-local' | 'url'; options?: [string, string][]; min?: number; max?: number; required?: boolean; placeholder?: string }
export function Fields({ fields, value, onChange }: { fields: Field[]; value: Row; onChange: (value: Row) => void }) {
  return <div className="adm-fields">{fields.map(f => <label key={f.key} className={f.type === 'checkbox' ? 'adm-field-check' : undefined}>
    <span>{f.label}</span>
    {f.type === 'select' ? <select required={f.required !== false} value={value[f.key] ?? ''} onChange={e => onChange({ ...value, [f.key]: e.target.value })}>{f.options?.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select>
      : f.type === 'textarea' ? <textarea rows={3} required={f.required !== false} maxLength={f.max} value={value[f.key] ?? ''} placeholder={f.placeholder} onChange={e => onChange({ ...value, [f.key]: e.target.value })} />
        : f.type === 'checkbox' ? <input type="checkbox" checked={!!value[f.key]} onChange={e => onChange({ ...value, [f.key]: e.target.checked })} />
          : <input type={f.type || 'text'} required={f.required !== false} value={value[f.key] ?? ''} min={f.min} max={f.max} maxLength={f.type === 'number' ? undefined : f.max} autoComplete={f.type === 'password' ? 'off' : undefined} placeholder={f.placeholder} onChange={e => onChange({ ...value, [f.key]: f.type === 'number' && e.target.value !== '' ? Number(e.target.value) : e.target.value })} />}
  </label>)}</div>
}

export function EditDialog({ title, initial, fields, onSave, onClose, children, button = '确认保存' }: {
  title: string; initial: Row; fields: Field[]; onSave: (form: Row) => Promise<void>; onClose: () => void; children?: (form: Row) => ReactNode; button?: string
}) {
  const [form, setForm] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <Dialog title={title} onClose={onClose} busy={busy}><form onSubmit={async e => {
    e.preventDefault(); setBusy(true); setError('')
    try { await onSave(form); onClose() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }}><fieldset disabled={busy}><Fields fields={fields} value={form} onChange={setForm} />{children?.(form)}</fieldset><Notice error>{error}</Notice><div className="adm-dialog-footer"><button type="button" disabled={busy} onClick={onClose}>取消</button><button className="adm-primary" disabled={busy}>{busy ? '保存中…' : button}</button></div></form></Dialog>
}

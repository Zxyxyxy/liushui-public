import { useState } from 'react'
import { useAuth } from '../store/AuthContext'
import { useApp } from '../store/AppContext'
import { adminApi, useRecords, type Column, type Row } from './api'
import { DataTable, EditDialog, Notice, PageHead, type Field } from './ui'

const configs: Record<string, { title: string; description: string; columns: Column[] }> = {
  packages: { title: '套餐与权益', description: '配置免费体验套餐，以及积分包和会员套餐草稿。', columns: [['name', '套餐'], ['kind', '类型'], ['price_cents', '价格（分）'], ['credits', '积分'], ['valid_days', '有效期（天）'], ['status', '状态'], ['version', '版本']] },
  credits: { title: '积分管理', description: '查看最近 500 条积分流水，向指定用户发放赠送或补偿积分。', columns: [['email', '用户'], ['amount', '积分变化'], ['kind', '类型'], ['title', '说明'], ['created_at', '时间']] },
  orders: { title: '订单与退款', description: '查看真实领取记录、下单时的套餐快照和履约状态。', columns: [['id', '订单号'], ['email', '用户'], ['snapshot', '套餐'], ['amount_cents', '金额（分）'], ['status', '状态'], ['fulfillment', '履约'], ['created_at', '时间']] },
}
const packageFields: Field[] = [
  { key: 'name', label: '套餐名称', max: 80 },
  { key: 'kind', label: '类型', type: 'select', options: [['free', '免费套餐'], ['credits', '积分包'], ['membership', '会员套餐']] },
  { key: 'price_cents', label: '价格（分）', type: 'number', min: 0 },
  { key: 'credits', label: '积分', type: 'number', min: 0 },
  { key: 'valid_days', label: '有效期（天；0 为长期）', type: 'number', min: 0, max: 3650 },
  { key: 'benefitsText', label: '权益说明（每行一项）', type: 'textarea', required: false },
  { key: 'status', label: '状态', type: 'select', options: [['draft', '草稿'], ['active', '上架'], ['inactive', '下架']] },
]
const grantFields: Field[] = [
  { key: 'userIdsText', label: '用户邮箱或 ID（换行或逗号分隔，最多 200 人）', type: 'textarea' },
  { key: 'amount', label: '每人发放积分', type: 'number', min: 1, max: 100000 },
  { key: 'source', label: '来源', type: 'select', options: [['gift', '赠送'], ['compensation', '补偿']] },
  { key: 'expires_at', label: '到期时间（可不填）', type: 'datetime-local', required: false },
  { key: 'reason', label: '发放原因', type: 'textarea', max: 500 },
]
function targets(form: Row, users: Row[]): string[] {
  return [...new Set(String(form.userIdsText || '').split(/[\s,，;；]+/).filter(Boolean).map(s => users.find(u => u.id === s || u.email.toLowerCase() === s.toLowerCase())?.id || s))]
}
export default function BusinessPage({ kind }: { kind: string }) {
  const config = configs[kind]
  const { user } = useAuth()
  const { refreshCredits } = useApp()
  const canWrite = user?.admin?.role !== 'viewer'
  const { data, loading, error, reload } = useRecords('/' + kind)
  const [edit, setEdit] = useState<{ mode: string; form: Row } | null>(null)
  const [users, setUsers] = useState<Row[]>([])
  const [accounts, setAccounts] = useState(false)
  const [busy, setBusy] = useState(false)
  const [results, setResults] = useState<Row[]>([])
  const [notice, setNotice] = useState('')
  const [actionError, setActionError] = useState('')
  async function loadUsers() {
    const response = await adminApi<{ items: Row[] }>('/users')
    setUsers(response.items); return response.items
  }
  async function open(mode: string, row?: Row) {
    setActionError('')
    if (mode === 'grant') {
      setBusy(true)
      try { await loadUsers() } catch (e) { setActionError((e as Error).message); return } finally { setBusy(false) }
    }
    setEdit({ mode, form: mode === 'package' ? row ? { ...row, benefitsText: (row.benefits || []).join('\n') } : { name: '', kind: 'free', price_cents: 0, credits: 0, valid_days: 0, benefitsText: '', status: 'draft' }
      : mode === 'grant' ? { batch_id: crypto.randomUUID(), userIdsText: '', amount: 30, source: 'gift', reason: '', expires_at: '' } : { ...data.rules } })
  }
  async function save(form: Row) {
    let message = '已保存。'
    if (edit?.mode === 'package') await adminApi('/packages' + (form.id ? '/' + form.id : ''), form.id ? 'PATCH' : 'POST', { ...form, benefits: String(form.benefitsText || '').split('\n').map(s => s.trim()).filter(Boolean) })
    else if (edit?.mode === 'grant') {
      const response = await adminApi<{ items: Row[] }>('/credits', 'POST', { batch_id: form.batch_id, user_ids: targets(form, users), amount: form.amount, source: form.source, reason: form.reason, expires_at: form.expires_at ? new Date(form.expires_at).toISOString() : null })
      setResults(response.items)
      void refreshCredits()
      message = response.items.some(r => r.status === 'failed') ? '部分用户发放失败，请查看逐人结果。' : '积分已发放。'
    } else await adminApi('/credit-rules', 'PATCH', { signup: form.signup, post: form.post })
    setNotice(message); reload(); setAccounts(false)
  }
  return <>
    <PageHead title={config.title} description={config.description}><button onClick={() => { reload(); setAccounts(false) }}>刷新</button>
      {canWrite && kind === 'packages' && <button className="adm-primary" onClick={() => open('package')}>新建套餐</button>}
      {canWrite && kind === 'credits' && <><button onClick={() => open('rules')} disabled={!data.rules}>积分规则</button><button className="adm-primary" disabled={busy} onClick={() => open('grant')}>发放积分</button></>}
    </PageHead>
    <Notice>在线收款与现金退款尚未开通。目前可以上架免费套餐，付费套餐仅可保存草稿。</Notice>
    <Notice error>{error || actionError}</Notice><Notice>{notice}</Notice>
    {kind === 'credits' && <>
      {data.rules && <p className="adm-caption">注册赠送 {data.rules.signup} 积分；发帖每日首次奖励 {data.rules.post} 积分。修改规则只影响后续发放。</p>}
      <div className="adm-tabs"><button aria-pressed={!accounts} onClick={() => setAccounts(false)}>积分流水</button><button aria-pressed={accounts} disabled={busy} onClick={async () => {
        setBusy(true); setActionError('')
        try { await loadUsers(); setAccounts(true) } catch (e) { setActionError((e as Error).message) } finally { setBusy(false) }
      }}>用户账户</button></div>
    </>}
    <DataTable key={accounts ? 'accounts' : kind} items={accounts ? users : data.items} columns={accounts ? [['nickname', '用户'], ['email', '邮箱'], ['balance', '可用积分']] : config.columns} loading={loading} actions={kind === 'packages' && canWrite ? row => <button className="adm-link" onClick={() => open('package', row)}>编辑</button> : undefined} />
    {!!results.length && <><h2 className="adm-section-title">本批次发放结果</h2><DataTable items={results} columns={[["user_id", "用户编号"], ["status", "结果"], ["error", "说明"]]} /></>}
    {edit && <EditDialog title={edit.mode === 'package' ? '配置套餐' : edit.mode === 'grant' ? '发放积分' : '调整积分规则'} initial={edit.form} fields={edit.mode === 'package' ? packageFields : edit.mode === 'grant' ? grantFields : [{ key: 'signup', label: '注册赠送积分', type: 'number', min: 0, max: 100000 }, { key: 'post', label: '发帖每日首次奖励积分', type: 'number', min: 0, max: 100000 }]} onSave={save} onClose={() => setEdit(null)}>
      {edit.mode === 'grant' ? form => {
        const ids = targets(form, users), matched = ids.filter(id => users.some(u => u.id === id)), unknown = ids.filter(id => !users.some(u => u.id === id))
        return <><Notice>发放预览：去重后 {ids.length} 人，已匹配 {matched.length} 人，每人 {Number(form.amount) || 0} 积分，共 {matched.length * (Number(form.amount) || 0)} 积分。{unknown.length ? `未匹配：${unknown.join('、')}；将标记失败。` : ''}</Notice><p className="adm-caption">本批次重试不会重复发放。</p></>
      } : undefined}
    </EditDialog>}
  </>
}

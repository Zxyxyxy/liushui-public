import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../store/AuthContext'
import { useSkills } from '../store/SkillsContext'
import { adminApi, display, sceneNames, useRecords, type Column, type Row } from './api'
import { DataTable, Dialog, EditDialog, Notice, PageHead, type Field } from './ui'

interface Config { title: string; description: string; endpoint: string; columns: Column[]; create?: string }
const configs: Record<string, Config> = {
  users: { title: '用户列表', description: '查看账号、跨场景使用与积分，处理用户状态。', endpoint: '/users', columns: [['nickname', '用户'], ['email', '邮箱'], ['scenes', '使用场景'], ['runs', 'Skill 运行'], ['balance', '可用积分'], ['last_login', '最近登录'], ['status', '状态']] },
  'users/invites': { title: '邀请码与渠道', description: '为同事或内测用户生成注册邀请码，记录来源和使用次数。', endpoint: '/invites', columns: [['code', '邀请码'], ['note', '渠道 / 备注'], ['used_count', '已使用'], ['max_uses', '使用上限'], ['created_at', '创建时间']], create: '生成邀请码' },
  'users/tickets': { title: '反馈与工单', description: '回复用户提交的问题，回复同步显示在用户的反馈记录中。', endpoint: '/tickets', columns: [['subject', '问题'], ['email', '用户邮箱'], ['status', '处理状态'], ['created_at', '提交时间']] },
  skills: { title: 'Skill 管理', description: '配置审核状态、上下架和运行积分，变更同步影响工具展示与执行。', endpoint: '/skills', columns: [['name', 'Skill'], ['id', '代号'], ['scene', '场景'], ['credits', '运行积分'], ['status', '状态']] },
  'skills/scenes': { title: '场景配置', description: '管理四个场景的工具开放状态，暂停后该场景工具不可运行。', endpoint: '/scenes', columns: [['name', '场景'], ['enabled', '开放状态']] },
  content: { title: '内容管理', description: '审核帖子、评论和 Skill 评价。隐藏内容会同步从用户端移除。', endpoint: '/content', columns: [['title', '内容'], ['kind', '类型'], ['is_seed', '官方示例'], ['nickname', '作者'], ['status', '状态'], ['created_at', '发布时间']] },
  'system/admins': { title: '管理员与权限', description: '为已注册用户授予权限。同一个账号登录，权限变更立即生效。', endpoint: '/administrators', columns: [['email', '用户邮箱'], ['role', '管理角色'], ['active', '启用状态'], ['created_at', '授权时间']], create: '添加管理员' },
  'system/audit': { title: '操作审计', description: '查看最近 500 条管理操作，记录操作人、对象、原因与时间。', endpoint: '/audit', columns: [['actor_name', '操作人'], ['action', '操作'], ['target', '对象'], ['reason', '原因 / 内容'], ['created_at', '时间']] },
}
const statusField = (label: string, options: [string, string][]): Field => ({ key: 'status', label, type: 'select', options })
const roleField: Field = { key: 'role', label: '管理角色', type: 'select', options: [['operator', '运营管理员'], ['viewer', '只读管理员']] }
const reasonField: Field = { key: 'reason', label: '处理原因', type: 'textarea', max: 500 }

export default function RecordsPage({ path }: { path: string }) {
  const config = configs[path]
  const { user } = useAuth()
  const { reload: reloadSkills } = useSkills()
  const canWrite = user?.admin?.role !== 'viewer'
  const { data, error, loading, reload } = useRecords(config.endpoint)
  const [edit, setEdit] = useState<Row | null>(null)
  const [selected, setSelected] = useState<Row | null>(null)
  const [notice, setNotice] = useState('')
  const [candidates, setCandidates] = useState<Row[]>([])
  const [actionError, setActionError] = useState('')
  const [opening, setOpening] = useState(false)
  const [filter, setFilter] = useState('')
  const filterOptions: [string, string][] = path === 'skills' ? Object.entries(sceneNames) : path === 'content' ? [['post', '帖子'], ['comment', '评论'], ['review', '评价']] : []

  async function open(row?: Row) {
    setActionError('')
    if (path === 'system/admins' && !row) {
      setOpening(true)
      try {
        const users = await adminApi<{ items: Row[] }>('/users')
        const eligible = users.items.filter(u => u.status === 'active' && !data.items.some((a: Row) => a.user_id === u.id))
        if (!eligible.length) { setActionError('暂无可授权用户。请先让同事通过邀请码注册。'); return }
        setCandidates(eligible)
        setEdit({ user_id: eligible[0].id, role: 'operator' })
      } catch (e) { setActionError((e as Error).message) } finally { setOpening(false) }
    } else setEdit(row ? { ...row, active: !!row.active, enabled: !!row.enabled, reason: '' } : { count: 1, max_uses: 1, reason: '' })
  }

  function fields(): Field[] {
    switch (path) {
      case 'users': return [statusField('账号状态', [['active', '正常'], ['restricted', '限制账号']]), reasonField]
      case 'users/invites': return [{ key: 'count', label: '生成数量', type: 'number', min: 1, max: 100 }, { key: 'max_uses', label: '每码使用次数', type: 'number', min: 1, max: 10000 }, { ...reasonField, label: '渠道 / 备注' }]
      case 'users/tickets': return [{ key: 'reply', label: '回复内容', type: 'textarea', max: 2000 }, statusField('处理状态', [['open', '继续跟进'], ['closed', '已处理']])]
      case 'skills': return [statusField('上架状态', [['active', '审核通过并上架'], ['pending', '待审核'], ['inactive', '下架'], ['rejected', '驳回']]), { key: 'credits', label: '运行积分', type: 'number', min: 0, max: 10000 }, reasonField]
      case 'skills/scenes': return [{ key: 'enabled', label: '开放本场景工具', type: 'checkbox' }, reasonField]
      case 'content': return [statusField('审核结果', [['visible', '公开'], ['hidden', '隐藏']]), reasonField]
      case 'system/admins': return edit?.id ? [roleField, { key: 'active', label: '启用管理权限', type: 'checkbox' }] : [{ key: 'user_id', label: '已注册用户', type: 'select', options: candidates.map(u => [u.id, `${u.nickname}（${u.email}）`]) }, roleField]
      default: return []
    }
  }
  async function save(form: Row) {
    let endpoint = config.endpoint
    const method = path === 'users/invites' || path === 'system/admins' && !form.id ? 'POST' : 'PATCH'
    if (['users', 'users/tickets', 'skills', 'system/admins'].includes(path) && form.id) endpoint += `/${encodeURIComponent(form.id)}`
    if (path === 'content') endpoint += `/${form.kind}/${encodeURIComponent(form.id)}`
    await adminApi(endpoint, method, form)
    if (path === 'skills' || path === 'skills/scenes') reloadSkills()
    setNotice('已保存。用户端使用同一份数据。'); reload()
  }
  return <>
    <PageHead title={config.title} description={config.description}><button onClick={reload}>刷新</button>{config.create && canWrite && <button className="adm-primary" disabled={opening} onClick={() => open()}>{opening ? '读取用户…' : config.create}</button>}</PageHead>
    {path === 'system/admins' && <Notice>所有者可管理权限和模型配置；运营管理员可处理业务；只读管理员仅可查看。停用管理权限不会删除用户账号。</Notice>}
    <Notice error>{error || actionError}</Notice><Notice>{notice}</Notice>
    <DataTable className={path === 'users' ? 'adm-users-table' : undefined} items={data.items.filter((r: Row) => !filter || r.scene === filter || r.kind === filter)} columns={config.columns} loading={loading}
      controls={filterOptions.length ? <select aria-label={path === 'skills' ? '按场景筛选' : '按内容类型筛选'} value={filter} onChange={e => setFilter(e.target.value)}><option value="">全部{path === 'skills' ? '场景' : '类型'}</option>{filterOptions.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select> : undefined}
      actions={path === 'system/audit' || path === 'users/invites' ? undefined : row => <>
      {!['skills/scenes', 'system/admins'].includes(path) && <button className="adm-link" onClick={() => setSelected(row)}>查看详情</button>}
      {path === 'users' && <Link className="adm-text-link" to={`/admin/users/${encodeURIComponent(row.id)}`}>查看会话</Link>}
      {canWrite && row.role !== 'owner' && <button className="adm-link" onClick={() => open(row)}>{path === 'users' ? '账号状态' : path === 'content' ? '审核' : path === 'users/tickets' ? '回复' : '编辑'}</button>}
    </>} />
    {edit && <EditDialog title={edit.id || edit.scene ? '编辑记录' : config.create || '新建记录'} initial={edit} fields={fields()} onClose={() => setEdit(null)} onSave={save} />}
    {selected && <RecordDetail row={selected} userDetail={path === 'users'} onClose={() => setSelected(null)} />}
  </>
}
const detailLabels: Record<string, string> = { id: '编号', email: '邮箱', nickname: '昵称', channel: '注册渠道', invite_code: '注册邀请码', created_at: '创建时间', last_login: '最近登录', balance: '积分余额', runs: '运行次数', scenes: '使用场景', status: '状态', title: '标题', kind: '类型', text: '正文', is_seed: '官方示例', subject: '问题', body: '内容', reply: '回复', name: '名称', promise: '用途', reason: '处理原因', scene: '场景', credits: '运行积分', scene_enabled: '场景开放', updated_at: '更新时间', user_id: '用户编号' }
function RecordDetail({ row, userDetail, onClose }: { row: Row; userDetail: boolean; onClose: () => void }) {
  return <Dialog title={row.nickname || row.name || row.subject || row.title || '记录详情'} onClose={onClose}>
    <dl className="adm-details">{Object.entries(row).map(([key, value]) => <div key={key}><dt>{detailLabels[key] || key}</dt><dd>{display(value)}</dd></div>)}</dl>
    {userDetail && <UserHistory uid={row.id} />}
  </Dialog>
}
function UserHistory({ uid }: { uid: string }) {
  const { data, loading, error } = useRecords(`/users/${encodeURIComponent(uid)}`)
  return <><Notice error>{error}</Notice><h3>近期积分流水</h3><DataTable search={false} items={data.ledger || []} columns={[["title", "说明"], ["amount", "积分变化"], ["date", "时间"]]} loading={loading} />
    <h3>近期登录</h3><DataTable search={false} items={data.logins || []} columns={[["created_at", "时间"], ["user_agent", "设备"]]} loading={loading} />
    <h3>近期 Skill 使用</h3><DataTable search={false} items={data.runs || []} columns={[["skill_id", "Skill"], ["status", "状态"], ["created_at", "时间"]]} loading={loading} /></>
}

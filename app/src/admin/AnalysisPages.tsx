import { useState } from 'react'
import { useAuth } from '../store/AuthContext'
import { adminApi, display, useRecords, type Column } from './api'
import { DataTable, EditDialog, Notice, PageHead } from './ui'

const titles: Record<string, string> = { users: '用户分析', skills: 'Skill 分析', community: '内容与社区', creators: '创作者分析' }
const columns: Record<string, Column[]> = {
  users: [['day', '日期'], ['registrations', '新增用户']],
  skills: [['name', 'Skill'], ['scene', '场景'], ['runs', '运行次数'], ['users', '使用用户']],
  community: [['scene', '场景'], ['posts', '真实帖子'], ['authors', '发帖用户'], ['views', '浏览次数']], creators: [],
}
export function AnalyticsPage({ kind }: { kind: string }) {
  const { data, loading, error, reload } = useRecords('/analytics/' + kind)
  return <><PageHead title={titles[kind]} description="按实际业务记录统计，用户数以账号去重。"><button onClick={reload}>刷新</button></PageHead>
    <Notice error>{error}</Notice>
    {data.totals && <dl className="adm-totals">{Object.entries(data.totals).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{display(value)}</dd></div>)}</dl>}
    <Notice>{data.note}</Notice>
    {data.scenes && <><h2 className="adm-section-title">四场景使用</h2><DataTable items={data.scenes} columns={[["name", "场景"], ["users", "使用用户"], ["runs", "Skill 运行"]]} search={false} /></>}
    {kind === 'creators' ? <p className="adm-empty">创作者入驻、投稿和结算尚未开发。</p> : <><h2 className="adm-section-title">明细数据</h2><DataTable items={data.items} columns={columns[kind]} loading={loading} /></>}
  </>
}
export function ModelPage() {
  const { user } = useAuth()
  const { data, loading, error, reload } = useRecords('/model-status')
  const [editing, setEditing] = useState(false)
  const [notice, setNotice] = useState('')
  return <><PageHead title="模型与 API" description="查看模型服务状态；所有者可设置模型和访问密钥。"><button onClick={reload}>刷新</button>{user?.admin?.role === 'owner' && <button className="adm-primary" onClick={() => setEditing(true)}>配置模型</button>}</PageHead>
    <Notice error>{error}</Notice><Notice>{notice || data.note}</Notice>
    {data.pending?.model && <Notice>已保存的模型：{data.pending.model}，重启后端后加载。</Notice>}
    <DataTable items={data.items} columns={[["provider", "模型服务"], ["configured", "密钥状态"], ["model", "当前模型"]]} loading={loading} search={false} />
    <p className="adm-caption">模型调用成本统计尚未接入。</p>
    {editing && <EditDialog title="配置模型" initial={{ provider: 'openai', model: '', base_url: '', api_key: '' }} fields={[
      { key: 'provider', label: '模型服务', type: 'select', options: [['openai', 'OpenAI 兼容（含 Kimi）'], ['bailian', '百炼'], ['deepseek', 'DeepSeek']] },
      { key: 'model', label: '模型名称', max: 100 }, { key: 'base_url', label: 'API 地址（OpenAI 兼容服务必填）', type: 'url', required: false, placeholder: 'https://…/v1' },
      { key: 'api_key', label: 'API Key（留空沿用该服务已有密钥）', type: 'password', required: false, max: 1000 },
    ]} onClose={() => setEditing(false)} onSave={async form => {
      if (form.provider === 'openai' && !form.base_url) throw new Error('请填写 API 地址')
      await adminApi('/model-settings', 'PUT', form); setNotice('配置已保存，重启后端后生效。'); reload()
    }} />}
  </>
}

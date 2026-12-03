import { useSearchParams, Link } from 'react-router-dom'
import { useState } from 'react'
import { display, sceneNames, useRecords, type Row } from './api'
import { DataTable, Notice, PageHead } from './ui'

const periods = [['7', '近 7 天'], ['30', '近 30 天'], ['90', '近 90 天'], ['all', '全部时间']]
const sceneLabel = (id: string) => sceneNames[id] || '未归场景'
const sourceLabels: Record<string, string> = { agent_recommendation: 'Agent 推荐', agent_intent_route: '意图识别', market_search: '市场搜索', market_browse: '场景浏览', detail_direct: '详情页直达', chat_direct: '对话调用', workspace_direct: '工作台调用' }
const recordKinds = [['', '全部交互'], ['chat', '对话轮次'], ['effective', '有效使用'], ['recommendation', '收到推荐'], ['skill', 'Skill 执行'], ['failed', '失败 / 待跟进'], ['material', '含上传材料'], ['entry', '入口与登录'], ['login', '登录记录']]
export default function UserAnalyticsPage() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'detail' ? 'detail' : 'overview'
  const requestedDays = params.get('days') || '30'
  const days = periods.some(([id]) => id === requestedDays) ? requestedDays : '30'
  const scene = params.get('scene') || ''
  const selected = params.get('user') || ''
  const cohort = params.get('cohort') || ''
  const [userQuery, setUserQuery] = useState(params.get('user_q') || params.get('user') || '')
  const [chosenUser, setChosenUser] = useState<Row | null>(null)
  const overviewScene = tab === 'overview' ? scene : ''
  const { data, loading, error, reload } = useRecords(`/user-interaction-analytics?${new URLSearchParams({ days, scene: overviewScene })}`)
  const { data: directory, loading: directoryLoading, error: directoryError } = useRecords(`/user-directory?${new URLSearchParams({ q: userQuery, limit: '50' })}`)
  const update = (extra: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    Object.entries(extra).forEach(([key, value]) => value ? next.set(key, value) : next.delete(key))
    setParams(next)
  }
  const chooseUser = (id: string, kind: string | null = null) => update({ tab: 'detail', user: id, scene: null, cohort: null, record_kind: kind, page: null })
  const allUsers: Row[] = data.items || []
  const users = allUsers.filter(user => cohort ? Boolean(user[cohort]) : true)
  const funnel: Row[] = data.behavior_funnel || []
  const searchedOptions: Row[] = directory.items || []
  const selectedOption = searchedOptions.find(user => user.id === selected) || (chosenUser?.id === selected ? chosenUser : null) || allUsers.find(user => user.id === selected)
  const userOptions = selectedOption && !searchedOptions.some(user => user.id === selected) ? [selectedOption, ...searchedOptions] : searchedOptions
  return <>
    <PageHead title="用户分析" description="以自然用户为单位查看跨场景使用，再从关键行为回到具体交互记录。">{tab === 'overview' && <button onClick={reload}>刷新大盘</button>}</PageHead>
    <div className="adm-user-analysis-filters">
      <label>交互时间<select aria-label="用户分析时间范围" value={days} onChange={e => update({ days: e.target.value, page: null })}>{periods.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
      {tab === 'overview' && <label>使用场景（选人）<select aria-label="按使用场景筛选用户" value={scene} onChange={e => update({ scene: e.target.value, cohort: null })}><option value="">全部场景</option>{Object.entries(sceneNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}<option value="none">未归场景</option></select></label>}
      {tab === 'detail' && <div className="adm-user-picker"><label>搜索自然用户<input type="search" aria-label="搜索自然用户 ID、注册邮箱或昵称" placeholder="输入用户 ID、注册邮箱或昵称" value={userQuery} onChange={e => setUserQuery(e.target.value)} /></label><label>下拉选择<select aria-label="下拉选择自然用户" value={selected} onChange={e => { const user = userOptions.find(row => row.id === e.target.value); if (user) setChosenUser(user); chooseUser(e.target.value) }}><option value="">请选择用户</option>{userOptions.map(user => <option key={user.id} value={user.id}>{user.nickname || '未命名'} · {user.email} · {user.id}</option>)}{!userOptions.length && <option disabled>没有匹配账号</option>}</select></label><small>{directoryLoading ? '正在搜索…' : `显示 ${searchedOptions.length} 个匹配账号`} · 支持 ID、邮箱和昵称</small></div>}
    </div>
    <div className="adm-tabs adm-analysis-tabs" role="tablist" aria-label="用户分析视图"><button role="tab" aria-selected={tab === 'overview'} aria-pressed={tab === 'overview'} onClick={() => update({ tab: 'overview' })}>大盘数据</button><button role="tab" aria-selected={tab === 'detail'} aria-pressed={tab === 'detail'} onClick={() => update({ tab: 'detail' })}>用户下钻</button></div>
    <Notice error>{error || directoryError}</Notice>
    {tab === 'overview' ? <>
      <p className="adm-caption">按所选时间范围统计自然用户；推荐不是使用 Skill 的必经步骤。</p>
      <section className="adm-user-funnel-section" aria-labelledby="user-behavior-funnel-title">
        <header><div><h2 id="user-behavior-funnel-title" className="adm-section-title">用户行为转化</h2><p>从本期活跃用户观察进入对话、使用 Skill 到成功产出。点击阶段可筛选对应账号。</p></div><span>自然用户 · {days === 'all' ? '全部时间' : `近 ${days} 天`}</span></header>
        <div className="adm-user-funnel-chart" role="group" aria-label="自然用户行为漏斗">
          {funnel.map((row: Row, index: number) => {
            const previous = index === 0 ? Number(row.users || 0) : Number(funnel[index - 1]?.users || 0)
            const stepRate = previous ? Math.round(Number(row.users || 0) * 1000 / previous) / 10 : 0
            const width = Number(funnel[0]?.users || 0) ? Math.max(0, Math.min(100, Number(row.users || 0) * 100 / Number(funnel[0].users))) : 0
            const activeFilter = row.filter || ''
            const pressed = cohort === activeFilter
            return <button type="button" key={row.id} className={`adm-user-funnel-step ${pressed ? 'selected' : ''}`} aria-pressed={pressed} onClick={() => update({ cohort: pressed ? null : activeFilter })}>
              <span className="adm-user-funnel-label">{row.label}</span>
              <span className="adm-user-funnel-track" aria-hidden="true"><i style={{ width: `${width}%` }} /></span>
              <span className="adm-user-funnel-count"><strong>{row.users}</strong><small>{index === 0 ? '转化起点' : `${stepRate}% 转入`}</small></span>
            </button>
          })}
        </div>
      </section>
      <div className="adm-user-list-head"><h2 className="adm-section-title">自然用户明细</h2><span>{users.length} 位用户{cohort ? ' · 已按漏斗阶段筛选' : ''}</span>{cohort && <button className="adm-link" onClick={() => update({ cohort: null })}>清除筛选</button>}</div>
      <DataTable className="adm-natural-users" loading={loading} items={users.map(user => ({ ...user,
        identity: `${user.nickname || '未命名'}\n${user.email}`,
        preferences: [...(user.scene_preferences || []).map((row: Row) => `${row.name} ${row.turns} 轮`), ...(user.skill_preferences || []).map((row: Row) => `${row.name} ${row.runs} 次`)].join(' / '),
        engagement: usageSummary(user),
        skill_usage: `${user.skills.length} 个 Skill · ${user.skill_runs} 次执行\n${user.successes} 次成功产出 · ${user.failures} 轮失败`,
      }))} columns={[["identity", "自然用户"], ["preferences", "常用场景与 Skill"], ["engagement", "有效使用与回访"], ["skill_usage", "执行结果"], ["last_effective_at", "最近有效使用"]]}
        renderCell={(user, key) => key === 'preferences' ? <UserPreferences user={user} days={days} /> : key === 'engagement' ? <div className="adm-user-engagement"><span>{usageSummary(user)}</span>{user.effective_days > 0 && <button className="adm-link" onClick={() => { setChosenUser(user); setUserQuery(user.id); chooseUser(user.id, 'effective') }}>查看有效交互 →</button>}</div> : undefined}
        actions={user => <button className="adm-link" onClick={() => { setChosenUser(user); setUserQuery(user.id); chooseUser(user.id) }}>查看使用轨迹 →</button>} empty="没有符合条件的用户。" />
      <p className="adm-caption">场景按有效对话轮次、Skill 按实际执行轮次排序；常用 Skill 展示前 2 项。有效使用包含发起提问或执行 Skill，不含仅登录、浏览入口或收到推荐。按北京时间自然日去重，周为周一至周日；跨日回访仅描述所选时段，不等同于长期留存率。</p>
      <p className="adm-caption">每一级按自然用户去重；转化率以紧邻上一级为分母。成功产出来自已保存的 Skill 执行记录。</p>
    </> : selected ? <UserDetail key={`${selected}:${days}`} userId={selected} days={days} /> : <p className="adm-empty">从大盘选择一位用户，或使用上方用户筛选器，查看他的完整交互轨迹。</p>}
  </>
}

function usageSummary(user: Row) {
  const count = Number(user.effective_days || 0)
  if (!count) return '本期暂无有效使用'
  return `${count} 个使用日 · 覆盖 ${user.effective_weeks || 1} 个自然周\n${count > 1 ? `本期跨日回访 ${user.return_days} 天` : '本期仅 1 天使用'}`
}

function UserPreferences({ user, days, limit = 2 }: { user: Row; days: string; limit?: number }) {
  const scenes: Row[] = user.scene_preferences || []
  const skills: Row[] = user.skill_preferences || []
  const link = (extra: Record<string, string>) => '/admin/users/conversations?' + new URLSearchParams({ user_id: user.id, days, ...extra })
  return <div className="adm-user-preferences">
    <div><small>场景</small><div>{scenes.length ? scenes.map(row => <Link key={row.scene} to={link({ scene: row.scene })} title={`查看${sceneLabel(row.scene)}的会话`}>{sceneLabel(row.scene)} <b>{row.turns} 轮</b></Link>) : <span>暂无有效使用</span>}</div></div>
    <div><small>Skill</small><div>{skills.length ? skills.slice(0, limit).map(row => <Link key={row.skill_id} to={link({ skill: row.skill_id, skill_scope: 'executed' })} title={`查看${row.name}的使用记录`}>{row.name} <b>{row.runs} 次</b></Link>) : <span>尚未执行 Skill</span>}{skills.length > limit && <span className="adm-caption">另有 {skills.length - limit} 个，见使用轨迹</span>}</div></div>
  </div>
}

function UserDetail({ userId, days }: { userId: string; days: string }) {
  const [params, setParams] = useSearchParams()
  const kind = params.get('record_kind') || ''
  const page = params.get('page') || '1'
  const { data, loading, error, reload } = useRecords(`/user-interaction-analytics?${new URLSearchParams({ days, user_id: userId, record_kind: kind, page })}`)
  const user: Row | undefined = data.items?.[0]
  const setKind = (nextKind: string) => { const next = new URLSearchParams(params); next.set('record_kind', nextKind); next.delete('page'); setParams(next) }
  const setPage = (value: number) => { const next = new URLSearchParams(params); next.set('page', String(value)); setParams(next) }
  const conversationLink = (extra: Record<string, string> = {}) => '/admin/users/conversations?' + new URLSearchParams({ user_id: userId, days, ...extra })
  return <>
    <Notice error>{error}</Notice>
    {loading && !user ? <p className="adm-empty">正在读取用户交互…</p> : user && <>
      <section className="adm-user-profile"><div><h2>{user.nickname || '未命名用户'}</h2><p>{user.email}</p><small>用户 ID：{user.id}</small></div><dl><div><dt>注册渠道</dt><dd>{user.channel}</dd></div><div><dt>注册时间</dt><dd>{display(user.created_at)}</dd></div><div><dt>本期最近登录</dt><dd>{display(user.last_login)}</dd></div></dl><Link className="adm-text-link" to={`/admin/users/${encodeURIComponent(userId)}`}>打开用户档案</Link></section>
      <div className="adm-user-scene-tags"><span>本期使用场景</span>{user.scenes.length ? user.scenes.map((scene: string) => <Link key={scene} to={conversationLink({ scene })}>{sceneLabel(scene)}</Link>) : <span>暂无交互</span>}<span>{usageSummary(user).replace(/\n/g, ' · ')}</span></div>
      <details className="adm-user-preference-details"><summary>查看本期场景与 Skill 使用明细</summary><UserPreferences user={user} days={days} limit={Infinity} /></details>
      <div className="adm-user-detail-metrics">{[
        ['会话 / 消息', `${user.conversations} / ${user.messages}`, 'chat'], ['收到推荐 / 采纳', `${user.recommendations} / ${user.clicks}`, 'recommendation'],
        ['Skill 种类 / 执行', `${user.skills.length} / ${user.skill_runs}`, 'skill'], ['材料提交', String(user.materials), 'material'], ['失败 / 待跟进', `${user.failures} / ${user.pending}`, 'failed'], ['入口打开 / 登录', `${user.entries} / ${user.logins}`, 'entry'],
      ].map(([label, value, type]) => <button key={label} onClick={() => setKind(type)}><span>{label}</span><strong>{value}</strong><small>查看相关记录 →</small></button>)}</div>
      <p className="adm-caption">材料按每轮消息中的附件提交次数计，同一材料重复提交会重复计数；推荐与执行按各自记录计，入口事件不重复计入执行。历史消息可能缺少材料或结果信息。</p>
      <div className="adm-user-list-head"><h2 className="adm-section-title">跨场景交互轨迹</h2><span>按时间倒序 · {data.record_total || 0} 条</span><button onClick={reload}>刷新轨迹</button></div>
      <div className="adm-user-record-types" role="group" aria-label="筛选用户交互类型">{recordKinds.map(([id, name]) => <button key={id} aria-pressed={kind === id} className={kind === id ? 'selected' : ''} onClick={() => setKind(id)}>{name}</button>)}</div>
      <div className="adm-user-timeline">{(data.records || []).map((record: Row) => <article key={`${record.kind}:${record.id}`}><header><span>{display(record.time)}</span><span>{record.kind === 'login' ? '账号登录' : sceneLabel(record.scene)}</span><b>{record.kind === 'chat' ? '对话轮次' : record.kind === 'entry' ? 'Skill 入口行为' : record.kind === 'recommendation' ? '推荐行为' : '登录'}</b></header><div><h3>{record.title || '未命名会话'}</h3>{record.kind === 'chat' ? <><p>{record.question || '本轮未保存问题正文'}</p><small>{record.messages} 条消息 · {record.materials} 次材料提交 · {record.tools} 次工具调用 · {display(record.status)}{record.recommendations ? ' · 含推荐卡' : ''}{record.skills.length ? ` · ${record.skills.join(' / ')}` : ''}</small></> : record.kind === 'entry' ? <p>{sourceLabels[record.source] || record.source} · {display(record.event_type)}</p> : record.kind === 'recommendation' ? <p>{sourceLabels[record.source] || 'Agent 推荐'} · {display(record.event_type)}{record.skills?.length ? ` · ${record.skills.join(' / ')}` : ''}</p> : <p>成功登录产品</p>}</div>{record.thread_id ? <Link className="adm-text-link" to={`/admin/users/conversations/${encodeURIComponent(record.thread_id)}${record.turn_id ? '#turn-' + encodeURIComponent(record.turn_id) : ''}`}>查看聊天上下文 →</Link> : <span className="adm-caption">{record.kind === 'login' ? '账号事件，无关联会话' : '此步骤尚未关联会话'}</span>}</article>)}{!data.records?.length && <p className="adm-empty">该时间和交互类型下暂无已保存记录。</p>}</div>
      {(data.record_total || 0) > data.page_size && <div className="adm-pagination"><button disabled={data.page <= 1} onClick={() => setPage(data.page - 1)}>上一页</button><span>{data.page} / {Math.ceil(data.record_total / data.page_size)}</span><button disabled={data.page * data.page_size >= data.record_total} onClick={() => setPage(data.page + 1)}>下一页</button></div>}
    </>}
  </>
}

import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../store/AuthContext'
import { adminApi, display, sceneNames, useRecords, type Row } from './api'
import { DataTable, EditDialog, Notice, PageHead } from './ui'

const base = '/admin/users/conversations'
const statuses: Record<string, string> = { success: '成功', needs_review: '待复核', needs_input: '待补充', failed: '失败', cancelled: '已取消', interrupted: '服务中断', running: '运行中', legacy: '历史记录' }
const scenes = [['', '全部场景'], ...Object.entries(sceneNames), ['none', '未归场景']]
const statusOptions = [['', '全部状态'], ...Object.entries(statuses), ['review', '待跟进']]
const categories = ['内容不准确', '未满足需求', '材料处理问题', '工具执行失败', '响应过慢', '引导不清晰', '其他']
const pathSourceNames: Record<string, string> = {
  agent_recommendation: 'Agent 推荐', agent_intent_route: '意图识别', market_search: '市场搜索',
  market_browse: '场景浏览', detail_direct: '详情页直达', chat_direct: '对话调用', workspace_direct: '工作台调用',
}
const pathStageNames: Record<string, string> = {
  recommendation: '成为推荐', exposure: '曝光', click: '点击', form_open: '打开表单', route: '识别路由',
  chat_loaded: '进入对话', run_started: '开始运行', run_succeeded: '运行成功', run_failed: '运行失败', run_cancelled: '运行取消',
}
const skillLabel = (item: Row) => [item.skill_code, item.skill_name || item.name || item.skill_id].filter(Boolean).join(' · ')
function SkillIdentity({ item }: { item: Row }) {
  return <><strong>{skillLabel(item)}</strong>{item.skill_id && <small className="adm-skill-call-meta">{item.skill_id}{item.skill_version ? ' · v' + item.skill_version : ' · 历史版本未记录'}{item.skill_name_source === 'current' ? ' · 名称按当前目录补充' : ''}</small>}</>
}

export default function ConversationPages({ path }: { path: string }) {
  const [params] = useSearchParams()
  if (params.get('demo') === '1') {
    if (path === 'users/conversations') return <DemoConversationList />
    if (path.startsWith('users/conversations/')) return <DemoConversationDetail id={decodeURIComponent(path.slice('users/conversations/'.length))} />
  }
  if (path === 'users/conversations') return <ConversationList />
  if (path.startsWith('users/conversations/')) return <ConversationDetail id={decodeURIComponent(path.slice('users/conversations/'.length))} />
  return <UserConversations id={decodeURIComponent(path.slice('users/'.length))} />
}

const demoSourceNames: Record<string, string> = {
  agent_recommendation: 'Agent 对话推荐', agent_intent_route: 'Agent 意图识别', market_search: '市场自由搜索',
  market_browse: '市场场景浏览', detail_direct: '详情页直达', chat_direct: '对话中直接调用', workspace_direct: '工作台调用',
}
const demoStageNames: Record<string, string> = {
  opportunity: '推荐机会', recommendation: '成为推荐', exposure: '曝光 / 打开入口', click: '点击 / 选择', form_open: '打开表单',
  route: '识别路由', chat_loaded: '进入对话', run_started: '开始运行', run_succeeded: '运行成功',
}
const demoSceneNames: Record<string, string> = { job: '求职', abroad: '留学', exam: '期末考试', study: '学习提效' }
const demoThreadIds = ['demo-thread-a', 'demo-thread-b', 'demo-thread-c']

function DemoConversationList() {
  const [searchParams] = useSearchParams()
  const scene = searchParams.get('scene') || ''
  const skillName = searchParams.get('skill_name') || ''
  const source = searchParams.get('path_source') || ''
  const stage = searchParams.get('path_stage') || ''
  const count = Number(searchParams.get('sample_count') || 0)
  const paramsFor = (id: string) => {
    const params = new URLSearchParams(searchParams)
    params.set('sample_thread', id)
    return `/admin/users/conversations/${encodeURIComponent(id)}?${params}`
  }
  const items = demoThreadIds.map((id, index) => ({
    id,
    nickname: ['示例用户 A', '示例用户 B', '示例用户 C'][index],
    email: `sample-${index + 1}@demo.invalid`,
    title: skillName ? `围绕「${skillName}」的示例对话` : `围绕${demoSceneNames[scene] || '当前场景'}需求的示例对话`,
    scene: scene ? demoSceneNames[scene] || scene : ['学习提效', '求职', '留学'][index],
    skill: skillName || '示例 Skill',
    updated_at: `2026-11-${String(16 - index).padStart(2, '0')} 14:${String(20 + index * 7).padStart(2, '0')}`,
  }))
  return <>
    <PageHead title="示例会话列表" description="用于预览从分析数字进入会话上下文的路径，不对应真实用户或生产消息。"><Link className="adm-text-link" to="/admin/analytics/skills?tab=overview">返回 Skill 分析</Link></PageHead>
    <Notice>演示数据 · 此列表中的用户、对话和 Skill 执行内容均为虚构示例，不来自数据库。列表展示 3 条会话样例供查看；上方分析值是汇总事件次数，不代表会话条数。</Notice>
    <div className="adm-path-context">当前筛选：{demoSceneNames[scene] || (scene ? scene : '全部场景')} · {skillName || '全部 Skill'} · {demoSourceNames[source] || source || '所有入口'} · {demoStageNames[stage] || stage || '全部阶段'} · 分析值 {count.toLocaleString()} 次</div>
    <div className="adm-demo-sessions"><DataTable search={false} items={items} columns={[["nickname", "示例用户"], ["email", "标识"], ["title", "示例会话"], ["scene", "场景"], ["skill", "关联 Skill"], ["updated_at", "示例时间"]]} actions={(row: Row) => <Link className="adm-text-link" to={paramsFor(row.id)}>查看上下文</Link>} empty="暂无示例会话。" /></div>
  </>
}

function DemoConversationDetail({ id }: { id: string }) {
  const [searchParams] = useSearchParams()
  const index = Math.max(0, demoThreadIds.indexOf(id))
  const scene = searchParams.get('scene') || ''
  const skill = searchParams.get('skill_name') || '示例 Skill'
  const source = searchParams.get('path_source') || ''
  const stage = searchParams.get('path_stage') || ''
  const sceneName = demoSceneNames[scene] || ['学习提效', '求职', '留学'][index]
  const sourceName = demoSourceNames[source] || '示例入口'
  const userMessages = [
    `我正在处理${sceneName}相关的事情，能不能结合我的材料，帮我整理出下一步最该做的内容？`,
    `我想尝试${skill}，但不确定它是否适合我现在的情况，能先给我一个清晰的开始方式吗？`,
    `请根据我目前的目标，帮我把信息梳理成可以马上执行的步骤。`,
  ]
  const assistantMessages = [
    `我先结合你描述的目标判断需求，再推荐「${skill}」。你可以查看推荐依据，确认后继续补充必要信息。`,
    `根据当前对话，${skill}可能有帮助。我会先说明需要哪些输入，再由你决定是否继续。`,
    `我把目标拆成了几步。你可以先检查这份整理是否符合预期，再继续完善。`,
  ]
  const backParams = new URLSearchParams(searchParams)
  backParams.delete('sample_thread')
  const back = `/admin/users/conversations?${backParams}`
  return <>
    <PageHead title="示例聊天上下文" description="此为虚构示例，仅展示从数据归因进入对话详情后的阅读方式。"><Link className="adm-text-link" to={back}>返回示例列表</Link></PageHead>
    <Notice>示例记录 · 不对应真实用户，不会写入数据库。</Notice>
    <div className="adm-conv-meta"><span>示例用户 {String.fromCharCode(65 + index)}</span><span>场景：{sceneName}</span><span>Skill：{skill}</span><span>入口：{sourceName}</span><span>查看阶段：{demoStageNames[stage] || stage || '入口记录'}</span></div>
    <section className="adm-conv-main adm-demo-transcript"><h2 className="adm-section-title">对话上下文</h2>
      <article className="adm-turn"><header><strong>示例轮次 1</strong><span>2026-11-16 14:20</span><span className="adm-status">{demoStageNames[stage] || '意图识别'}</span></header>
        <div className="adm-message user"><span>用户</span><div>{userMessages[index]}</div></div>
        <div className="adm-message assistant"><span>流水</span><div>{assistantMessages[index]}</div></div>
        <details className="adm-conv-sub" open><summary>Skill 入口归因</summary><p>入口：{sourceName} · 阶段：{demoStageNames[stage] || stage || '推荐'} · Skill：{skill}</p><p>这段记录是为了演示如何从分析指标回看上下文。真实模式会展示对应数据库中的原始会话、推荐事件和工具执行记录。</p></details>
      </article>
    </section>
  </>
}

function ConversationList({ userId = '', initialScene = '' }: { userId?: string; initialScene?: string }) {
  const [urlParams] = useSearchParams()
  const [scene, setScene] = useState(initialScene || urlParams.get('scene') || '')
  const [status, setStatus] = useState(urlParams.get('status') || '')
  const [skill, setSkill] = useState(urlParams.get('skill') || '')
  const [days, setDays] = useState(userId ? 'all' : urlParams.get('days') || '30')
  const pathSource = urlParams.get('path_source') || ''
  const pathStage = urlParams.get('path_stage') || ''
  const [q, setQ] = useState('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const params = new URLSearchParams({ days, page: String(page) })
  const scopedUserId = userId || urlParams.get('user_id') || ''
  if (scopedUserId) params.set('user_id', scopedUserId)
  if (scene) params.set('scene', scene)
  if (status) params.set('status', status)
  if (skill) params.set('skill', skill)
  if (pathSource) params.set('path_source', pathSource)
  if (urlParams.get('skill_scope') === 'executed') params.set('skill_scope', 'executed')
  if (pathStage) params.set('path_stage', pathStage)
  if (query) params.set('q', query)
  const { data, loading, error, reload } = useRecords('/conversations?' + params)
  const totalPages = Math.max(1, Math.ceil((data.total || 0) / 20))
  return <>
    {!userId && <PageHead title="会话与使用记录" description="按自然用户、场景、会话和轮次查看真实消息、工具调用与 Skill 成果。"><button onClick={reload}>刷新</button></PageHead>}
    <Notice error>{error}</Notice><Notice>{data.note}</Notice>
    {!userId && data.totals && <dl className="adm-totals">{[['用户', data.totals.users], ['会话', data.totals.conversations], ['对话轮次', data.totals.turns], ['失败轮次', data.totals.failed || 0]].map(([label, value]) => <div key={String(label)}><dt>{label}</dt><dd>{display(value)}</dd></div>)}</dl>}
    {skill && urlParams.get('skill_scope') === 'executed' && <p className="adm-path-context">仅查看该用户实际执行此 Skill 的记录，不含推荐或浏览；点击会话回看对应上下文。</p>}
    {pathSource && <p className="adm-path-context">当前查看：{pathSourceNames[pathSource] || pathSource} · {pathStageNames[pathStage] || pathStage || '全部阶段'} · 点击会话可回看对应上下文</p>}
    <form className="adm-conv-filters" onSubmit={e => { e.preventDefault(); setPage(1); setQuery(q) }}>
      <select aria-label="场景" value={scene} onChange={e => { setScene(e.target.value); setPage(1) }}>{scenes.map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select>
      <select aria-label="状态" value={status} onChange={e => { setStatus(e.target.value); setPage(1) }}>{statusOptions.map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select>
      <select aria-label="Skill" value={skill} onChange={e => { setSkill(e.target.value); setPage(1) }}><option value="">全部 Skill</option>{(data.skills || []).map((s: Row) => <option key={s.id} value={s.id}>{[s.skill_code, s.name].filter(Boolean).join(' · ')}</option>)}</select>
      <select aria-label="时间范围" value={days} onChange={e => { setDays(e.target.value); setPage(1) }}>{[['7','近 7 天'],['30','近 30 天'],['90','近 90 天'],['all','全部时间']].map(([v,name]) => <option key={v} value={v}>{name}</option>)}</select>
      <input aria-label="搜索会话" placeholder="搜索标题、提问、邮箱" value={q} onChange={e => setQ(e.target.value)} />
      <button type="submit">搜索</button><span>{data.total || 0} 段会话</span>
    </form>
    <div className={`adm-conversation-table ${userId ? 'adm-conversation-table-user' : ''}`}><DataTable search={false} loading={loading} items={(data.items || []).map((row: Row) => ({ ...row, status: row.status === 'failed' ? '含失败轮次' : row.status === 'cancelled' ? '含取消轮次' : statuses[row.status] || row.status }))} columns={userId ? [['title','会话'],['scene','场景'],['turns','轮次'],['status','状态'],['updated_at','最近活动']] : [['nickname','用户'],['email','邮箱'],['title','会话'],['scene','场景'],['turns','轮次'],['status','状态'],['updated_at','最近活动']]} actions={row => <><Link className="adm-text-link" to={`${base}/${encodeURIComponent(row.id)}#turn-${row.matched_turn_id}`}>查看记录</Link>{!userId && <Link className="adm-text-link" to={`/admin/users/${encodeURIComponent(row.user_id)}`}>查看用户</Link>}</>} empty="该条件下暂无会话。" /></div>
    {totalPages > 1 && <div className="adm-pagination"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>上一页</button><span>{page} / {totalPages}</span><button disabled={page >= totalPages} onClick={() => setPage(page + 1)}>下一页</button></div>}
  </>
}

function UserConversations({ id }: { id: string }) {
  const { data, loading, error, reload } = useRecords(`/users/${encodeURIComponent(id)}/conversations`)
  const [scene, setScene] = useState('')
  const user = data.user || {}
  return <><PageHead title={loading ? '用户会话' : `${user.nickname || user.email}的使用记录`} description="同一个账号可以使用多个场景，每个场景可以有多段会话；场景内按会话展开。"><button onClick={reload}>刷新</button><Link className="adm-text-link" to="/admin/users">返回用户列表</Link></PageHead>
    <Notice error>{error}</Notice>
    {!loading && !error && <><dl className="adm-conv-profile"><div><dt>邮箱</dt><dd>{display(user.email)}</dd></div><div><dt>最近登录</dt><dd>{display(user.last_login)}</dd></div><div><dt>注册渠道</dt><dd>{display(user.channel)}</dd></div><div><dt>会话总数</dt><dd>{display(data.total)}</dd></div></dl>
      <h2 className="adm-section-title">使用场景</h2><div className="adm-scene-grid"><button className={scene === '' ? 'selected' : ''} onClick={() => setScene('')}><strong>全部场景</strong><span>{data.total || 0} 段会话</span></button>{scenes.slice(1).map(([key,name]) => { const n = (data.scenes || []).find((s: Row) => s.scene === (key === 'none' ? '' : key))?.conversations || 0; return <button key={key} className={scene === key ? 'selected' : ''} onClick={() => setScene(key)}><strong>{name}</strong><span>{n} 段会话</span></button> })}</div>
      <h2 className="adm-section-title">会话记录</h2><ConversationList key={scene} userId={id} initialScene={scene} /></>}
  </>
}

function ConversationDetail({ id }: { id: string }) {
  const { user } = useAuth()
  const { data, loading, error, reload } = useRecords(`/conversations/${encodeURIComponent(id)}`)
  const [editing, setEditing] = useState<Row | null>(null)
  const [notice, setNotice] = useState('')
  const h = data.conversation || {}
  const turns: Row[] = data.turns || []
  const nav = useNavigate()
  const { hash } = useLocation()
  useEffect(() => {
    if (!loading && hash.startsWith('#turn-')) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' })
  }, [loading, hash])
  return <><PageHead title={loading ? '会话详情' : h.title || '未命名会话'} description="逐轮查看用户提问、回答、工具执行与成果；运营标注单独保存，不改写用户对话。"><button onClick={reload}>刷新</button><button onClick={() => nav(-1)}>返回</button></PageHead>
    <Notice error>{error}</Notice><Notice>{notice || data.note}</Notice>
    {!loading && !error && <><div className="adm-conv-meta"><Link className="adm-text-link" to={`/admin/users/${encodeURIComponent(h.user_id)}`}>{h.nickname || h.email}</Link><span>{h.email}</span><span>{display(h.scene || '未归场景')}</span><span>创建于 {display(h.created_at)}</span><span>{turns.length} 轮</span></div>
      <div className="adm-conv-layout"><section className="adm-conv-main"><h2 className="adm-section-title">对话与执行时间线</h2>{turns.length ? turns.map((turn, index) => <article key={turn.id} className="adm-turn" id={`turn-${turn.id}`}>
        <header><strong>第 {index + 1} 轮</strong><span>{display(turn.started_at)}</span><span className={`adm-status ${turn.status}`}>{statuses[turn.status] || turn.status}</span>{turn.coverage === 'legacy' && <span className="adm-status legacy">历史口径</span>}</header>
        {turn.messages?.map((m: Row, i: number) => <div key={i} className={`adm-message ${m.role}`}><span>{m.role === 'user' ? '用户' : '流水'}</span><div>{typeof m.content === 'string' ? m.content || '（无文字内容）' : display(m.content)}{m.attachments?.length > 0 && <small>附件：{m.attachments.map((a: Row) => a.name || a.filename || '文件').join('、')}</small>}</div></div>)}
        {turn.recommendation && <details className="adm-conv-sub"><summary>Skill 推荐记录 · {turn.recommendation.candidates?.length || 0} 个候选</summary>
          <p>来源：{display(turn.recommendation.source)} · 路由：{display(turn.recommendation.intent_route)}{turn.recommendation.intent_skill_id ? ` · 路由 Skill ${turn.recommendation.intent_skill_id}` : ''} · {turn.recommendation.eligible ? '计入推荐率分母' : '不计入推荐卡推荐率'}</p>
          <p>输入：{turn.recommendation.attachment_count ? `含上传材料（${turn.recommendation.attachment_count} 个）` : '纯文本'}</p>
          {turn.recommendation.candidates?.map((candidate: Row) => <p key={candidate.skill_id}>{candidate.is_primary ? `推荐第 ${candidate.recommendation_rank} 位` : `展示第 ${candidate.rank} 位`}：{candidate.name}（{candidate.skill_id}） · {candidate.is_primary ? '首选' : '同组/路由选项'} · {candidate.retrieval_score == null ? '无检索分数' : `检索排序分 ${candidate.retrieval_score}`}</p>)}
          {turn.recommendation.events?.map((event: Row, i: number) => <p key={i}>{display(event.event_type)} · {event.skill_id}{event.inferred ? ' · 根据后续操作补记' : ''} · {display(event.created_at)}</p>)}
        </details>}
        {turn.path_attributions?.length > 0 && <details className="adm-conv-sub"><summary>入口路径归因 · {turn.path_attributions.length} 条</summary>{turn.path_attributions.map((path: Row, i: number) => <p key={i}>{pathSourceNames[path.source] || path.source} · {pathStageNames[path.event_type] || path.event_type} · {path.skill_id} · {display(path.created_at)}</p>)}</details>}
        {turn.events?.length > 0 && <details className="adm-conv-sub"><summary>执行节点 · {turn.events.length} 条</summary>{turn.events.map((e: Row, i: number) => <p key={i}>{display(e.type)} · {e.skill_id ? skillLabel(e) : display(e.name || e.label || e.message)}{e.elapsed_ms != null ? ` · ${e.elapsed_ms} ms` : ''}</p>)}</details>}
        {turn.tools?.length > 0 && <details className="adm-conv-sub"><summary>工具调用 · {turn.tools.length} 次</summary>{turn.tools.map((tool: Row, i: number) => <div key={i}><SkillIdentity item={tool} /><p>输入：{display(tool.input)}</p><p>输出：{display(tool.output)}</p></div>)}</details>}
        {turn.artifacts?.length > 0 && <details className="adm-conv-sub"><summary>Skill 成果 · {turn.artifacts.length} 份</summary>{turn.artifacts.map((a: Row, i: number) => <div key={i}><SkillIdentity item={a} /><p>{display(a.output)}</p></div>)}</details>}
        {turn.review && <details className="adm-conv-sub"><summary>运营标注与处理历史</summary><p>{turn.review.note}</p>{turn.review_history?.map((r: Row) => <p key={r.id}>{display(r.created_at)} · {r.payload.status === 'resolved' ? '已处理' : r.payload.status === 'following' ? '跟进中' : '待跟进'} · {r.payload.note}</p>)}</details>}
        {turn.error && <Notice error>{turn.error}</Notice>}
        <footer><span>{turn.duration_ms != null ? `耗时 ${(turn.duration_ms / 1000).toFixed(1)} 秒` : turn.coverage === 'legacy' ? '历史记录未采集耗时' : turn.status === 'running' ? '运行中，完成后显示耗时' : turn.status === 'interrupted' ? '服务中断，无法确认耗时' : '耗时数据缺失'}</span><span>{turn.review ? `${turn.review.category || '体验良好'} · ${turn.review.status === 'resolved' ? '已处理' : '待跟进'}` : '暂无运营标注'}</span>{user?.admin?.role !== 'viewer' && <button className="adm-link" onClick={() => setEditing(turn)}>标注此轮</button>}</footer>
      </article>) : <p className="adm-empty">暂无可展示的对话轮次。</p>}</section>
      <aside className="adm-conv-side"><h2>会话信息</h2><p>场景：{display(h.scene || '未归场景')}</p><p>渠道：{display(h.channel)}</p><p>轮次：{turns.length}</p><h2>关联成果</h2>{data.outputs?.length ? data.outputs.map((o: Row) => <details key={o.id} className="adm-conv-sub"><summary>{skillLabel(o)} · {display(o.created_at)}</summary><p>{display(o.output)}</p></details>) : <p className="adm-caption">暂无已关联成果。历史成果可能没有会话关联。</p>}<h2>待跟进</h2>{turns.filter(t => t.review && t.review.status !== 'resolved').map(t => <a key={t.id} href={`#turn-${t.id}`} className="adm-text-link">{t.review.category} · {t.review.note}</a>)}{!turns.some(t => t.review && t.review.status !== 'resolved') && <p className="adm-caption">暂无待跟进标注。</p>}</aside></div></>}
    {editing && <EditDialog title="运营标注" initial={{ rating: editing.review?.rating || 'needs', category: editing.review?.category || categories[0], status: editing.review?.status || 'pending', note: editing.review?.note || '' }} fields={[{ key:'rating',label:'体验判断',type:'select',options:[['needs','需要跟进'],['good','体验良好']] },{ key:'category',label:'问题类型',type:'select',options:[['','无'],...categories.map(c => [c,c] as [string,string])] },{ key:'status',label:'处理状态',type:'select',options:[['pending','待跟进'],['following','跟进中'],['resolved','已处理']] },{ key:'note',label:'依据与下一步',type:'textarea',max:2000,required:false }]} onClose={() => setEditing(null)} onSave={async form => { await adminApi(`/conversation-turns/${encodeURIComponent(editing.id)}/review`,'PUT',form); setNotice('标注已保存，并记录到操作审计。'); reload() }} />}
  </>
}

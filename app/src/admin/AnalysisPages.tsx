import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useAuth } from '../store/AuthContext'
import { adminApi, display, sceneNames, useRecords, type Column, type Row } from './api'
import { DataTable, EditDialog, Notice, PageHead } from './ui'
import UserAnalyticsPage from './UserAnalyticsPage'

const titles: Record<string, string> = { users: '用户分析', skills: 'Skill 分析', community: '内容与社区', creators: '创作者分析' }
const columns: Record<string, Column[]> = {
  users: [['day', '日期'], ['registrations', '新增用户']],
  skills: [['name', 'Skill'], ['scene', '场景'], ['runs', '成功运行次数'], ['users', '成功使用用户']],
  community: [['scene', '场景'], ['posts', '真实帖子'], ['authors', '发帖用户'], ['views', '浏览次数']], creators: [],
}

const demoSkills: Row[] = [
    { skill_id: 'jd_resume', name: '按 JD 定制简历', users: 39, recommendations: 48, recommendation_rate: 22.2, exposures: 42, inferred_exposures: 2, clicks: 21, forms: 17, runs: 14, successes: 12, click_rate: 42, run_rate: 66.7, success_rate: 85.7, avg_retrieval_score: 0.82, scenes: ['求职'], routes: ['工具任务'] },
  { skill_id: 'resume_polish', name: '简历修改', users: 28, recommendations: 36, recommendation_rate: 16.7, exposures: 30, inferred_exposures: 4, clicks: 15, forms: 12, runs: 10, successes: 9, click_rate: 44.1, run_rate: 66.7, success_rate: 90, avg_retrieval_score: 0.78, scenes: ['求职'], routes: ['工具任务', '通用对话'] },
  { skill_id: 'mock_interview', name: '面试问题生成', users: 24, recommendations: 29, recommendation_rate: 13.4, exposures: 26, inferred_exposures: 3, clicks: 13, forms: 11, runs: 9, successes: 8, click_rate: 44.8, run_rate: 69.2, success_rate: 88.9, avg_retrieval_score: 0.76, scenes: ['求职'], routes: ['工具任务'] },
  { skill_id: 'study_plan', name: '学习计划', users: 19, recommendations: 25, recommendation_rate: 11.6, exposures: 23, inferred_exposures: 2, clicks: 10, forms: 8, runs: 7, successes: 6, click_rate: 40, run_rate: 70, success_rate: 85.7, avg_retrieval_score: 0.73, scenes: ['学习提效', '期末考试'], routes: ['工具任务'] },
  { skill_id: 'essay_outline', name: '文书初稿生成', users: 8, recommendations: 10, recommendation_rate: 4.6, exposures: 9, inferred_exposures: 1, clicks: 5, forms: 4, runs: 3, successes: 3, click_rate: 50, run_rate: 60, success_rate: 100, avg_retrieval_score: 0.71, scenes: ['留学'], routes: ['工具任务', '通用对话'] },
]

const demoSkillAnalytics: Row = {
  note: '演示数据仅用于预览页面效果，不代表真实业务结果，也不会写入数据库。',
  scenes: [
    { scene: 'job', name: '求职', users: 76, runs: 138, turns: 172 },
    { scene: 'abroad', name: '留学', users: 41, runs: 79, turns: 96 },
    { scene: 'exam', name: '期末考试', users: 53, runs: 112, turns: 139 },
    { scene: 'study', name: '学习提效', users: 64, runs: 126, turns: 157 },
  ],
  items: [
    { skill_id: 'jd_resume', name: '按 JD 定制简历', scene: '求职', runs: 46, users: 31, success: 43, failed: 3, cancelled: 1, interrupted: 0, running: 0, legacy: 0, success_rate: 93.5 },
    { skill_id: 'resume_polish', name: '简历修改', scene: '求职', runs: 38, users: 26, success: 35, failed: 3, cancelled: 1, interrupted: 1, running: 0, legacy: 0, success_rate: 92.1 },
    { skill_id: 'study_plan', name: '学习计划', scene: '学习提效', runs: 34, users: 24, success: 31, failed: 3, cancelled: 1, interrupted: 0, running: 0, legacy: 0, success_rate: 91.2 },
    { skill_id: 'mock_exam', name: '模拟卷生成', scene: '期末考试', runs: 29, users: 20, success: 27, failed: 2, cancelled: 1, interrupted: 0, running: 0, legacy: 0, success_rate: 93.1 },
    { skill_id: 'cv_academic', name: '学术 CV', scene: '留学', runs: 26, users: 18, success: 24, failed: 2, cancelled: 0, interrupted: 0, running: 0, legacy: 0, success_rate: 92.3 },
    { skill_id: 'feynman', name: '费曼自检', scene: '学习提效', runs: 22, users: 17, success: 19, failed: 3, cancelled: 1, interrupted: 0, running: 0, legacy: 0, success_rate: 86.4 },
  ],
}

const demoConversationAnalytics: Row = {
  note: '以下会话数据为演示用 mock，切换到“实际数据”可查看数据库统计。',
  totals: { '会话数': 328, '会话用户': 146, '使用 Skill 用户': 92, '跨日回访用户': 37 },
  scenes: [
    { scene: 'job', name: '求职', users: 76, turns: 172 },
    { scene: 'abroad', name: '留学', users: 41, turns: 96 },
    { scene: 'exam', name: '期末考试', users: 53, turns: 139 },
    { scene: 'study', name: '学习提效', users: 64, turns: 157 },
  ],
  items: [
    { skill_id: 'jd_resume', name: '按 JD 定制简历', users: 31, turns: 46, success: 43, failed: 3, cancelled: 1, interrupted: 0, running: 0, legacy: 0, success_rate: 93.5 },
    { skill_id: 'resume_polish', name: '简历修改', users: 26, turns: 38, success: 35, failed: 3, cancelled: 1, interrupted: 1, running: 0, legacy: 0, success_rate: 92.1 },
    { skill_id: 'mock_interview', name: '面试问题生成', users: 20, turns: 29, success: 27, failed: 2, cancelled: 1, interrupted: 0, running: 0, legacy: 0, success_rate: 93.1 },
    { skill_id: 'study_plan', name: '学习计划', users: 24, turns: 34, success: 31, failed: 3, cancelled: 1, interrupted: 0, running: 0, legacy: 0, success_rate: 91.2 },
    { skill_id: 'essay_outline', name: '文书初稿生成', users: 7, turns: 10, success: 9, failed: 1, cancelled: 0, interrupted: 0, running: 0, legacy: 0, success_rate: 90 },
  ],
}

const demoRecommendationAnalytics: Row = {
  note: '演示数据仅用于预览页面效果，不代表真实业务结果，也不会写入数据库。',
  totals: { '轮次': 328, '可推荐轮次': 216, '有推荐轮次': 148, '推荐率 %': 68.5, '视口曝光卡': 164, '补记曝光卡': 22, '卡片点击': 86, '打开表单': 63, '开始运行': 48, '成功运行': 43 },
  by_source: [
    { source: 'keyword_search', attempts: 184, eligible: 142, recommended: 105, recommendation_rate: 73.9 },
    { source: 'assistant_name_match', attempts: 96, eligible: 57, recommended: 35, recommendation_rate: 61.4 },
    { source: 'no_match', attempts: 48, eligible: 17, recommended: 8, recommendation_rate: 47.1 },
  ],
  by_scene: [
    { scene: 'job', name: '求职', attempts: 104, eligible: 78, recommended: 58, recommendation_rate: 74.4 },
    { scene: 'abroad', name: '留学', attempts: 63, eligible: 42, recommended: 25, recommendation_rate: 59.5 },
    { scene: 'exam', name: '期末考试', attempts: 72, eligible: 48, recommended: 32, recommendation_rate: 66.7 },
    { scene: 'study', name: '学习提效', attempts: 89, eligible: 48, recommended: 33, recommendation_rate: 68.8 },
  ],
  by_route: [
    { intent_route: 'skill', attempts: 128, eligible: 103, recommended: 82, auto_skill_routes: 29, recommendation_rate: 79.6 },
    { intent_route: 'search', attempts: 71, eligible: 55, recommended: 39, auto_skill_routes: 0, recommendation_rate: 70.9 },
    { intent_route: 'chat', attempts: 96, eligible: 48, recommended: 22, auto_skill_routes: 0, recommendation_rate: 45.8 },
    { intent_route: 'unknown', attempts: 33, eligible: 10, recommended: 5, auto_skill_routes: 0, recommendation_rate: 50 },
  ],
  by_skill: demoSkills,
  by_route_skill: [
    { skill_id: 'jd_resume', name: '按 JD 定制简历', routes: 14, forms_shown: 10, choices_shown: 4, runs: 11, successes: 10, run_rate: 78.6, success_rate: 90.9 },
    { skill_id: 'mock_interview', name: '面试问题生成', routes: 9, forms_shown: 6, choices_shown: 3, runs: 7, successes: 6, run_rate: 77.8, success_rate: 85.7 },
    { skill_id: 'study_plan', name: '学习计划', routes: 6, forms_shown: 4, choices_shown: 2, runs: 5, successes: 4, run_rate: 83.3, success_rate: 80 },
  ],
  by_input: [
    { input: '纯文本', attempts: 246, eligible: 164, recommended: 113, recommendation_rate: 68.9 },
    { input: '含上传材料', attempts: 82, eligible: 52, recommended: 35, recommendation_rate: 67.3 },
  ],
  skill_options: demoSkills.map(({ skill_id, name }) => ({ id: skill_id, name })),
}

const demoSkillPathStats: Record<string, { intent: number; search: [number, number, number, number]; browse: [number, number, number, number]; direct: [number, number, number, number]; chat: [number, number, number, number] }> = {
  jd_resume: { intent: 9, search: [34, 17, 11, 10], browse: [15, 9, 6, 5], direct: [5, 3, 2, 2], chat: [4, 4, 3, 3] },
  resume_polish: { intent: 6, search: [27, 13, 9, 8], browse: [12, 6, 4, 4], direct: [3, 2, 2, 2], chat: [3, 3, 2, 2] },
  mock_interview: { intent: 8, search: [22, 12, 8, 7], browse: [11, 5, 4, 3], direct: [2, 1, 1, 1], chat: [4, 3, 2, 2] },
  study_plan: { intent: 11, search: [20, 9, 7, 6], browse: [13, 6, 4, 4], direct: [4, 2, 2, 2], chat: [6, 5, 4, 4] },
  essay_outline: { intent: 3, search: [9, 4, 3, 3], browse: [7, 3, 2, 2], direct: [2, 1, 1, 1], chat: [1, 1, 1, 1] },
}
function demoSkillPathAnalytics(scene: string, skillId: string): Row {
  const options = demoSkills.map((r: Row) => ({ id: r.skill_id, name: r.name, scenes: r.scenes }))
  const matching = options.filter(r => !scene || r.scenes.includes(sceneNames[scene]))
  const selectedId = matching.some(r => r.id === skillId) ? skillId : matching[0]?.id || ''
  const selected = demoSkills.find((r: Row) => r.skill_id === selectedId) || {}
  const metrics = demoSkillPathStats[selectedId] || { intent: 0, search: [0,0,0,0], browse: [0,0,0,0], direct: [0,0,0,0], chat: [0,0,0,0] }
  const [searchOpens, searchChats, searchRuns, searchSuccess] = metrics.search
  const [browseOpens, browseChats, browseRuns, browseSuccess] = metrics.browse
  const [directOpens, directChats, directRuns, directSuccess] = metrics.direct
  const [chatOpens, chatChats, chatRuns, chatSuccess] = metrics.chat
  const paths = [
    { source: 'agent_recommendation', label: 'Agent 推荐卡', opportunities: 216, entries: selected.recommendations || 0, users: selected.users || 0, exposures: selected.exposures || 0, inferred_exposures: selected.skill_id === 'jd_resume' ? 2 : selected.inferred_exposures || 0, clicks: selected.clicks || 0, forms: selected.forms || 0, runs: selected.runs || 0, successes: selected.successes || 0, recommendation_rate: Math.round((selected.recommendations || 0) * 1000 / 216) / 10, exposure_rate: Math.round(((selected.exposures || 0) + (selected.skill_id === 'jd_resume' ? 2 : selected.inferred_exposures || 0)) * 1000 / Math.max(selected.recommendations || 0, 1)) / 10, click_rate: Math.round((selected.clicks || 0) * 1000 / Math.max((selected.exposures || 0) + (selected.skill_id === 'jd_resume' ? 2 : selected.inferred_exposures || 0), 1)) / 10, click_to_run_rate: Math.round((selected.runs || 0) * 1000 / Math.max(selected.clicks || 0, 1)) / 10, run_success_rate: Math.round((selected.successes || 0) * 1000 / Math.max(selected.runs || 0, 1)) / 10, methods: selected.skill_id === 'jd_resume' ? { keyword_search: 31, assistant_name_match: 17 } : { keyword_search: selected.recommendations || 0 } },
    (() => {
      const entries = metrics.intent
      const exposures = Math.round(entries * .65)
      const runs = Math.min(exposures, Math.round(entries * .4))
      const successes = Math.min(runs, Math.round(runs * .85))
      return { source: 'agent_intent_route', label: 'Agent 意图识别', opportunities: entries, entries,
        users: Math.round(entries * .7), exposures, inferred_exposures: 0, clicks: 0, forms: exposures, runs, successes,
        route_to_open_rate: entries ? Math.round(exposures * 1000 / entries) / 10 : 0,
        route_to_run_rate: entries ? Math.round(runs * 1000 / entries) / 10 : 0,
        open_to_run_rate: exposures ? Math.round(runs * 1000 / exposures) / 10 : 0,
        run_success_rate: runs ? Math.round(successes * 1000 / runs) / 10 : 0, methods: {} }
    })(),
    { source: 'market_search', label: '市场自由搜索', opportunities: searchOpens, entries: searchOpens, users: Math.round(searchOpens * .8), exposures: searchOpens, inferred_exposures: 0, clicks: searchChats, forms: searchChats, runs: searchRuns, successes: searchSuccess, entry_to_chat_rate: Math.round(searchChats * 100 / searchOpens), chat_to_run_rate: Math.round(searchRuns * 100 / searchChats), run_success_rate: Math.round(searchSuccess * 100 / searchRuns), methods: {} },
    { source: 'market_browse', label: '市场场景浏览', opportunities: browseOpens, entries: browseOpens, users: Math.round(browseOpens * .75), exposures: browseOpens, inferred_exposures: 0, clicks: browseChats, forms: browseChats, runs: browseRuns, successes: browseSuccess, entry_to_chat_rate: Math.round(browseChats * 100 / browseOpens), chat_to_run_rate: Math.round(browseRuns * 100 / browseChats), run_success_rate: Math.round(browseSuccess * 100 / browseRuns), methods: {} },
    { source: 'detail_direct', label: '直接进入 Skill', opportunities: directOpens, entries: directOpens, users: directOpens, exposures: directOpens, inferred_exposures: 0, clicks: directChats, forms: directChats, runs: directRuns, successes: directSuccess, entry_to_chat_rate: Math.round(directChats * 100 / directOpens), chat_to_run_rate: Math.round(directRuns * 100 / directChats), run_success_rate: Math.round(directSuccess * 100 / directRuns), methods: {} },
    { source: 'chat_direct', label: '对话中直接调起', opportunities: chatOpens, entries: chatOpens, users: chatOpens, exposures: chatOpens, inferred_exposures: 0, clicks: chatChats, forms: chatChats, runs: chatRuns, successes: chatSuccess, entry_to_chat_rate: 100, chat_to_run_rate: Math.round(chatRuns * 100 / chatChats), run_success_rate: Math.round(chatSuccess * 100 / chatRuns), methods: {} },
    { source: 'workspace_direct', label: '工作台直接调起', opportunities: 0, entries: 0, users: 0, exposures: 0, inferred_exposures: 0, clicks: 0, forms: 0, runs: 0, successes: 0, methods: {} },
  ]
  return {
    selected_skill_id: selectedId,
    eligible_turns: 216,
    usage_users: demoConversationAnalytics.items.find((row: Row) => row.skill_id === selectedId)?.users || 0,
    usage_runs: demoConversationAnalytics.items.find((row: Row) => row.skill_id === selectedId)?.turns || 0,
    skills: demoSkills.map((r: Row) => {
      const usage = demoConversationAnalytics.items.find((row: Row) => row.skill_id === r.skill_id)
      return { skill_id: r.skill_id, name: r.name, scenes: r.scenes.map((name: string) => Object.keys(sceneNames).find(id => sceneNames[id] === name) || name), recommendations: r.recommendations, recommended_users: r.users, usage_users: usage?.users || 0, usage_runs: usage?.turns || 0, intent_routes: demoSkillPathStats[r.skill_id]?.intent || 0, market_search_opens: demoSkillPathStats[r.skill_id]?.search[0] || 0, market_browse_opens: demoSkillPathStats[r.skill_id]?.browse[0] || 0 }
    }),
    paths,
    skill_options: options,
    note: '演示归因数据用于预览分析结构，不代表真实业务结果，不会写入数据库。',
  }
}

export function AnalyticsPage({ kind }: { kind: string }) {
  return kind === 'users' ? <UserAnalyticsPage /> : kind === 'skills' ? <SkillAnalyticsPage /> : <OtherAnalyticsPage kind={kind} />
}

function OtherAnalyticsPage({ kind }: { kind: string }) {
  const [mode, setMode] = useState<'demo' | 'actual'>('demo')
  const { data: actualData, loading, error, reload } = useRecords('/analytics/' + kind)
  const isSkillDemo = kind === 'skills' && mode === 'demo'
  const data = isSkillDemo ? demoSkillAnalytics : actualData
  return <><PageHead title={titles[kind]} description={isSkillDemo ? '示例数据用于预览分析结构与排版，不代表真实业务结果。' : '按实际业务记录统计，用户数以账号去重。'}>{!isSkillDemo && <button onClick={reload}>刷新</button>}</PageHead>
    {kind === 'skills' && <div className="adm-analytics-mode" role="group" aria-label="Skill 分析数据模式">
      <span>查看数据</span><button aria-pressed={mode === 'demo'} className={mode === 'demo' ? 'selected' : ''} onClick={() => setMode('demo')}>示例数据</button><button aria-pressed={mode === 'actual'} className={mode === 'actual' ? 'selected' : ''} onClick={() => setMode('actual')}>实际数据</button>
      {isSkillDemo && <strong>演示中 · 不写入数据库</strong>}
    </div>}
    <Notice error={!isSkillDemo}>{isSkillDemo ? '' : error}</Notice>
    {data.totals && <dl className="adm-totals">{Object.entries(data.totals).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{display(value)}</dd></div>)}</dl>}
    <AnalyticsNote>{data.note}</AnalyticsNote>
    {data.scenes && <><h2 className="adm-section-title">四场景使用</h2><DataTable items={data.scenes} columns={[["name", "场景"], ["users", "使用用户"], ["runs", "Skill 运行"]]} search={false} /></>}
    {(kind === 'users' || kind === 'skills') && <ConversationInsights kind={kind} demo={isSkillDemo} />}
    {kind === 'creators' ? <p className="adm-empty">创作者入驻、投稿和结算尚未开发。</p> : <><h2 className="adm-section-title">明细数据</h2><DataTable items={data.items} columns={columns[kind]} loading={loading && !isSkillDemo} /></>}
  </>
}

const pathLabels: Record<string, string> = {
  agent_recommendation: 'Agent 推荐', agent_intent_route: '意图识别', market_search: '市场搜索',
  market_browse: '场景浏览', detail_direct: '详情页直达', chat_direct: '对话调用', workspace_direct: '工作台调用',
}
const recommendationMethodNames: Record<string, string> = {
  keyword_search: '关键词检索',
  assistant_name_match: 'Agent 回复命中 Skill 名称',
  assistant_reply_name_match: '回复命中名称',
  intent_recommendation: '意图推荐',
  automatic_route_option: '意图路由备选',
}
function AnalyticsNote({ children }: { children?: string }) {
  return children ? <details className="adm-analytics-note"><summary>统计口径与数据范围</summary><p>{children}</p></details> : null
}

function SkillAnalyticsPage() {
  const [revision, setRevision] = useState(0)
  const [params, setParams] = useSearchParams()
  const mode = params.get('mode') === 'actual' ? 'actual' : 'demo'
  const tab = params.get('tab') === 'detail' ? 'detail' : 'overview'
  const requestedDays = params.get('days') || '30'
  const days = (['7', '30', '90', 'all'] as const).includes(requestedDays as '7' | '30' | '90' | 'all') ? requestedDays : '30'
  const { data: actualData, loading, error, reload } = useRecords(`/skill-recommendation-analytics?days=${days}`)
  const data = mode === 'demo' ? demoRecommendationAnalytics : actualData
  const setView = (next: 'overview' | 'detail', extra: Record<string, string | null> = {}) => {
    const nextParams = new URLSearchParams(params)
    nextParams.set('tab', next)
    Object.entries(extra).forEach(([key, value]) => value ? nextParams.set(key, value) : nextParams.delete(key))
    setParams(nextParams)
  }
  return <>
    <PageHead title="Skill 分析" description={tab === 'overview' ? '查看全部 Skill、场景和入口的整体表现，再定位需要处理的路径。' : '以单个 Skill 为单位还原入口、用户动作和执行结果。'}>
      {mode === 'actual' && tab === 'overview' && <button onClick={() => { reload(); setRevision(value => value + 1) }}>刷新大盘</button>}
    </PageHead>
    <div className="adm-analytics-mode" role="group" aria-label="Skill 分析数据模式">
      <span>查看数据</span><button aria-pressed={mode === 'demo'} className={mode === 'demo' ? 'selected' : ''} onClick={() => setView(tab, { mode: 'demo', days: '30', skill: null })}>示例数据</button><button aria-pressed={mode === 'actual'} className={mode === 'actual' ? 'selected' : ''} onClick={() => setView(tab, { mode: 'actual', skill: null })}>实际数据</button>
      {mode === 'demo' && <strong>演示中 · 不写入数据库</strong>}
      <label className="adm-skill-period"><span>时间范围</span><select aria-label="Skill 分析时间范围" value={days} disabled={mode === 'demo'} onChange={e => setView(tab, { days: e.target.value })}>{[['7','近 7 天'],['30','近 30 天'],['90','近 90 天'],['all','全部时间']].map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
    </div>
    <div className="adm-tabs adm-analysis-tabs" role="tablist" aria-label="Skill 分析视图">
      <button role="tab" aria-selected={tab === 'overview'} aria-pressed={tab === 'overview'} onClick={() => setView('overview')}>大盘数据</button>
      <button role="tab" aria-selected={tab === 'detail'} aria-pressed={tab === 'detail'} onClick={() => setView('detail')}>Skill 下钻</button>
    </div>
    <Notice error={mode === 'actual'}>{mode === 'demo' ? '' : error}</Notice>
    {tab === 'overview' ? <SkillOverview key={revision} data={data} loading={loading && mode === 'actual'} days={days} demo={mode === 'demo'} onDetail={(skill, scene = '') => setView('detail', { skill, scene })} />
      : <SkillDetail days={days} demo={mode === 'demo'} initialScene={params.get('scene') || ''} initialSkill={params.get('skill') || ''} onSelect={(skill, scene) => setView('detail', { skill, scene })} />}
  </>
}

function SkillOverview({ data, loading, days, demo, onDetail }: { data: Row; loading: boolean; days: string; demo: boolean; onDetail: (skill: string, scene?: string) => void }) {
  const { data: actualConversation, loading: conversationLoading, error: conversationError } = useRecords(`/conversation-analytics?days=${days}`)
  const { data: actualPaths, loading: pathsLoading, error: pathsError } = useRecords(`/skill-path-analytics?days=${days}`)
  const conversation = demo ? demoConversationAnalytics : actualConversation
  const pathData = demo ? null : actualPaths
  const sceneLink = (scene: string) => `/admin/users/conversations?days=${days}&scene=${encodeURIComponent(scene)}`
  const toSceneId = (value: string) => Object.keys(sceneNames).find(id => id === value || sceneNames[id] === value) || value
  const sourceTotals: Row[] = demo ? [
    { source: 'agent_recommendation', entries: 148, exposures: 164, clicks: 86, forms: 63, runs: 48, successes: 43 },
    { source: 'agent_intent_route', entries: 29, exposures: 24, clicks: 20, forms: 24, runs: 22, successes: 19 },
    ...['market_search','market_browse','detail_direct','chat_direct','workspace_direct'].map(source => {
      const key = source === 'market_search' ? 'search' : source === 'market_browse' ? 'browse' : source === 'detail_direct' ? 'direct' : 'chat'
      const metrics = Object.values(demoSkillPathStats).reduce((sum, item) => {
        const values = source === 'workspace_direct' ? [] : item[key as 'search'|'browse'|'direct'|'chat']
        return sum.map((n, i) => n + (values?.[i] || 0))
      }, [0,0,0,0])
      return { source, entries: metrics[0], chat_loads: metrics[1], runs: metrics[2], successes: metrics[3] }
    }),
  ] : [
    { source: 'agent_recommendation', entries: data.totals?.['有推荐轮次'] || 0, exposures: data.totals?.['视口曝光卡'] || 0, clicks: data.totals?.['卡片点击'] || 0, forms: data.totals?.['打开表单'] || 0, runs: data.totals?.['开始运行'] || 0, successes: data.totals?.['成功运行'] || 0 },
    { source: 'agent_intent_route', entries: (data.by_route_skill || []).reduce((n: number, row: Row) => n + Number(row.routes || 0), 0), exposures: (data.by_route_skill || []).reduce((n: number, row: Row) => n + Number(row.forms_shown || 0) + Number(row.choices_shown || 0), 0), clicks: (data.by_route_skill || []).reduce((n: number, row: Row) => n + Number(row.routes || 0), 0), runs: (data.by_route_skill || []).reduce((n: number, row: Row) => n + Number(row.runs || 0), 0), successes: (data.by_route_skill || []).reduce((n: number, row: Row) => n + Number(row.successes || 0), 0) },
    ...(pathData?.entry_source_totals || []),
  ]
  const skillRows = (() => {
    const combined = new Map<string, Row>()
    for (const row of data.by_skill || []) combined.set(row.skill_id, { ...row })
    for (const row of conversation.items || []) combined.set(row.skill_id, { ...(combined.get(row.skill_id) || {}), ...row })
    for (const row of pathData?.skills || []) {
      const previous = combined.get(row.skill_id) || {}
      combined.set(row.skill_id, { ...previous, ...row, users: row.usage_users ?? previous.users, turns: row.usage_runs ?? previous.turns })
    }
    if (demo) {
      const demoPath = demoSkillPathAnalytics('', '')
      for (const row of demoConversationAnalytics.items) combined.set(row.skill_id, { ...(combined.get(row.skill_id) || {}), ...row })
      for (const row of demoPath.skills) combined.set(row.skill_id, { ...(combined.get(row.skill_id) || {}), ...row, users: row.usage_users, turns: row.usage_runs })
    }
    return [...combined.values()].sort((a,b) => Number(b.turns || 0) - Number(a.turns || 0))
  })()
  const busy = loading || (modeLoading(conversationLoading, pathsLoading, demo))
  const allStageLink = (source: string, stage: string, value: number) => '/admin/users/conversations?' + new URLSearchParams({ days, path_source: source, path_stage: stage, ...(demo ? { demo: '1', sample_count: String(value || 0) } : {}) })
  return <>
    <AnalyticsNote>{data.note}</AnalyticsNote><Notice error={!demo}>{demo ? '' : conversationError || pathsError}</Notice>
    <dl className="adm-totals">{[['会话用户', conversation.totals?.['会话用户']], ['会话数', conversation.totals?.['会话数']], ['使用 Skill 用户', conversation.totals?.['使用 Skill 用户']], ['Skill 使用轮次', (conversation.items || []).reduce((n: number, row: Row) => n + Number(row.turns || 0), 0)]].map(([label, value]) => <div key={String(label)}><dt>{label}</dt><dd>{display(value)}</dd></div>)}</dl>
    <section className="adm-dashboard-section"><div className="adm-insights-head"><div><h2 className="adm-section-title">入口整体路径</h2><p className="adm-caption">从发现到运行的整体转化。点击任一阶段查看相关会话；未进入对话的详情页访问不会伪装成聊天记录。</p></div><span className="adm-demo-period">{demo ? '近 30 天演示' : (days === 'all' ? '全部时间' : `近 ${days} 天`)}</span></div>
      {busy ? <p className="adm-empty">正在汇总场景、会话与入口数据…</p> : <div className="adm-overview-paths">{sourceTotals.map((row: Row) => { const stages: [string,string,number][] = row.source === 'agent_recommendation' ? [['opportunity','推荐机会',data.totals?.['可推荐轮次'] || 0],['recommendation','成为推荐',row.entries],['exposure','曝光',row.exposures],['click','点击',row.clicks],['form_open','打开表单',row.forms],['run_started','运行',row.runs],['run_succeeded','成功',row.successes]] : row.source === 'agent_intent_route' ? [['route','识别路由',row.entries],['run_started','运行',row.runs],['run_succeeded','成功',row.successes],['exposure','需展示操作',row.exposures]] : [['exposure','打开入口',row.entries],['chat_loaded','进入对话',row.chat_loads],['run_started','运行',row.runs],['run_succeeded','成功',row.successes]]; return <article key={row.source} className="adm-overview-path"><header><strong>{pathLabels[row.source] || row.source}</strong><span>{Number(row.entries || 0)} 次进入</span></header><div className="adm-overview-stages">{stages.map(([stage,label,value]) => <Link key={stage} title={demo ? `查看${label}的示例会话` : `查看${label}的相关会话`} to={allStageLink(row.source,stage,value)}><span>{label}</span><strong>{Number(value || 0)}</strong></Link>)}</div></article> })}</div>}
    </section>
    <section className="adm-dashboard-section"><div className="adm-insights-head"><div><h2 className="adm-section-title">场景表现</h2><p className="adm-caption">场景用于定位需求密度和转化差异；点击场景进入该场景的会话集合。</p></div></div>
      <DataTable search={false} loading={busy} items={demo ? demoSkillAnalytics.scenes : conversation.scenes || []} columns={[["name", "场景"], ["users", "使用用户"], ["turns", "Skill 使用轮次"]]} actions={(row: Row) => <Link className="adm-text-link" to={demo ? `${sceneLink(row.scene)}&demo=1&sample_count=${row.turns || 0}` : sceneLink(row.scene)}>{demo ? '查看示例记录' : '查看会话'}</Link>} empty="暂无场景数据。" />
    </section>
    <section className="adm-dashboard-section"><div className="adm-insights-head"><div><h2 className="adm-section-title">Skill 总览</h2><p className="adm-caption">每行是一个 Skill；用户数按自然用户去重。点击“下钻”查看它的完整入口和用户动作。</p></div></div>
      <DataTable className="adm-skill-list" search={false} loading={busy} items={skillRows} columns={[["name", "Skill"], ["scenes", "场景"], ["users", "自然用户"], ["turns", "运行次数"], ["recommendations", "Agent 推荐"], ["click_rate", "点击率 %"], ["success_rate", "运行成功率 %"]]} actions={(row: Row) => <button className="adm-text-link" onClick={() => onDetail(row.skill_id, Array.isArray(row.scenes) && row.scenes.length === 1 ? toSceneId(row.scenes[0]) : '')}>下钻</button>} empty="暂无 Skill 数据。" />
    </section>
  </>
}

function modeLoading(conversationLoading: boolean, pathsLoading: boolean, demo: boolean) { return !demo && (conversationLoading || pathsLoading) }

function SkillDetail({ days, demo, initialScene, initialSkill, onSelect }: { days: string; demo: boolean; initialScene: string; initialSkill: string; onSelect: (skill: string, scene: string) => void }) {
  const normalizeScene = (value: string) => Object.keys(sceneNames).find(id => id === value || sceneNames[id] === value) || value
  const [scene, setScene] = useState(normalizeScene(initialScene))
  const [skill, setSkill] = useState(initialSkill)
  useEffect(() => setScene(normalizeScene(initialScene)), [initialScene])
  useEffect(() => setSkill(initialSkill), [initialSkill])
  const params = new URLSearchParams({ days })
  if (scene) params.set('scene', scene)
  if (skill) params.set('skill', skill)
  const { data: actualData, loading, error, reload } = useRecords(`/skill-path-analytics?${params}`)
  const data = demo ? demoSkillPathAnalytics(scene, skill) : actualData
  const selectedSkill = demo ? (data.selected_skill_id || skill) : skill
  const selected = (data.skills || []).find((row: Row) => row.skill_id === selectedSkill)
  const options = data.skill_options || []
  const filteredOptions = options.filter((row: Row) => !scene || row.scene === scene || (row.scenes || []).includes(scene) || (demo && (row.scenes || []).includes(sceneNames[scene])))
  const updateScene = (next: string) => { setScene(next); setSkill(''); onSelect('', next) }
  const updateSkill = (next: string) => { setSkill(next); onSelect(next, scene) }
  const conversationLink = (source: string, stage: string, value: number) => '/admin/users/conversations?' + new URLSearchParams({ days, scene, skill: selectedSkill, path_source: source, path_stage: stage, ...(demo ? { demo: '1', skill_name: selected?.name || selectedSkill, sample_count: String(value || 0) } : {}) })
  const stageRows = (row: Row): [string, string, number][] => {
    if (row.source === 'agent_recommendation') return [['opportunity', '推荐机会', row.opportunities], ['recommendation', '成为推荐', row.entries], ['exposure', row.inferred_exposures ? '曝光（含补记）' : '曝光', row.exposure_count ?? (Number(row.exposures || 0) + Number(row.inferred_exposures || 0))], ['click', '点击', row.clicks], ['form_open', '打开表单', row.forms], ['run_started', '开始运行', row.runs], ['run_succeeded', '运行成功', row.successes]]
    if (row.source === 'agent_intent_route') return [['route', '命中该 Skill', row.entries], ['run_started', '开始运行', row.runs], ['run_succeeded', '运行成功', row.successes], ['exposure', '需展示操作', row.exposures]]
    return [['exposure', '打开入口', row.entries], ['chat_loaded', '进入对话', row.clicks], ['run_started', '开始运行', row.runs], ['run_succeeded', '运行成功', row.successes]]
  }
  return <>
    <div className="adm-skill-detail-toolbar"><div><h2 className="adm-section-title">具体 Skill 下钻</h2><p className="adm-caption">每一个阶段都能进入对应会话，查看用户原始消息、Agent 上下文和最终动作。</p></div><div className="adm-skill-path-filters"><label><span>场景</span><select aria-label="按场景筛选 Skill" value={scene} onChange={e => updateScene(e.target.value)}><option value="">全部场景</option>{Object.entries(sceneNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label><label><span>Skill</span><select aria-label="选择具体 Skill" value={selectedSkill} onChange={e => updateSkill(e.target.value)}><option value="">选择 Skill</option>{filteredOptions.map((row: Row) => <option key={row.id} value={row.id}>{row.name} · {row.id}</option>)}</select></label>{!demo && <button onClick={reload}>刷新</button>}</div></div>
    <Notice error={!demo}>{demo ? '' : error}</Notice><AnalyticsNote>{data.note}</AnalyticsNote>
    {!selectedSkill && !loading && <DataTable className="adm-skill-list" search={false} items={data.skills || []} columns={[["name", "Skill"], ["scenes", "场景"], ["usage_users", "实际使用用户"], ["usage_runs", "实际运行次数"], ["recommendations", "Agent 推荐"], ["intent_routes", "意图路由"], ["market_search_opens", "市场搜索"], ["market_browse_opens", "场景浏览"]]} actions={(row: Row) => <button className="adm-text-link" onClick={() => updateSkill(row.skill_id)}>查看路径</button>} empty="请选择一个 Skill。" />}
    {loading && !demo ? <p className="adm-empty">正在读取 Skill 路径…</p> : selectedSkill ? <>
      <div className="adm-selected-skill-summary"><div><span>当前 Skill</span><strong>{selected?.name || filteredOptions.find((row: Row) => row.id === selectedSkill)?.name || selectedSkill}</strong></div><div><span>实际使用用户</span><strong>{selected?.usage_users ?? data.usage_users ?? 0}<small> 人</small></strong></div><div><span>Agent 推荐</span><strong>{selected?.recommendations ?? 0}<small> 次</small></strong></div><div><span>意图识别</span><strong>{selected?.intent_routes ?? 0}<small> 次</small></strong></div><div><span>市场进入</span><strong>{(selected?.market_search_opens ?? 0) + (selected?.market_browse_opens ?? 0)}<small> 次</small></strong></div></div>
      <div className="adm-skill-path-grid">{(data.paths || []).map((row: Row) => { const stages = stageRows(row); const hasData = Number(row.entries || 0) + Number(row.runs || 0) > 0; return <article className={`adm-skill-path-card ${hasData ? '' : 'is-empty'}`} key={row.source}><header><div><h4>{pathLabels[row.source] || row.label}</h4><p>{hasData ? `${row.users || 0} 位自然用户` : '本时间范围暂无该入口记录'}</p></div><span className="adm-entry-badge">{row.entries || 0} 次进入</span></header><div className="adm-path-stages">{stages.map(([stage, label, value]) => <Link key={stage} to={conversationLink(row.source, stage, value)} title={`查看${label}对应的${demo ? "示例" : ""}会话`}><span>{label}</span><strong>{value ?? 0}</strong></Link>)}</div>{row.source === 'agent_recommendation' && <p className="adm-path-methods">推荐机制：{Object.entries(row.methods || {}).length ? Object.entries(row.methods || {}).map(([key, value]) => `${recommendationMethodNames[key] || key} ${value}`).join(' · ') : '暂无机制明细'}{Number(row.inferred_exposures || 0) > 0 ? ` · ${row.inferred_exposures} 次曝光由后续操作补记` : ''}</p>}<footer><span>运行成功 <b>{row.run_success_rate ?? 0}%</b></span>{row.source === 'agent_recommendation' && <><span>推荐率 <b>{row.recommendation_rate ?? 0}%</b></span><span>点击率 <b>{row.click_rate ?? 0}%</b></span></>}{row.source === 'agent_intent_route' && <><span>路由→展示 <b>{row.route_to_open_rate ?? 0}%</b></span><span>路由→运行 <b>{row.route_to_run_rate ?? 0}%</b></span></>}{row.source !== 'agent_recommendation' && row.source !== 'agent_intent_route' && <><span>入口→对话 <b>{row.entry_to_chat_rate ?? 0}%</b></span><span>对话→运行 <b>{row.chat_to_run_rate ?? 0}%</b></span></>}</footer></article> })}</div>
      <p className="adm-path-explanation">意图识别可直接运行；“需展示操作”是表单或选择提示的分支，不是运行的必经阶段。路径数据用于判断用户在哪一步停下；点击任一数字进入会话列表，再点具体会话查看识别前后的消息、候选 Skill、用户选择、表单和执行结果。</p>
    </> : <p className="adm-empty">先选择场景或 Skill 查看入口归因。</p>}
  </>
}
function ConversationInsights({ kind, demo = false }: { kind: string; demo?: boolean }) {
  const [days, setDays] = useState('30')
  const { data: actualData, loading, error, reload } = useRecords(`/conversation-analytics?days=${days}`)
  const data = demo && kind === 'skills' ? demoConversationAnalytics : actualData
  const link = (params: Record<string,string> = {}) => '/admin/users/conversations?' + new URLSearchParams({days, ...params})
  return <section className="adm-insights"><div className="adm-insights-head"><h2 className="adm-section-title">会话与使用分析</h2><div className="adm-actions">{demo ? <span className="adm-demo-period">演示范围 · 近 30 天</span> : <><select aria-label="分析时间范围" value={days} onChange={e => setDays(e.target.value)}>{[['7','近 7 天'],['30','近 30 天'],['90','近 90 天'],['all','全部时间']].map(([v,name]) => <option key={v} value={v}>{name}</option>)}</select><button onClick={reload}>刷新</button><Link className="adm-text-link" to={link()}>查看会话</Link></>}</div></div>
    <Notice error={!demo}>{demo ? '' : error}</Notice><Notice>{demo ? '' : data.note}</Notice>
    {demo && <AnalyticsNote>{data.note}</AnalyticsNote>}
    {data.totals && <dl className="adm-totals">{Object.entries(data.totals).map(([k,v]) => <div key={k}><dt>{k}</dt><dd>{display(v)}</dd></div>)}</dl>}
    {kind === 'users' ? <><h3 className="adm-section-title">渠道与回访</h3><DataTable search={false} loading={loading} items={data.channels || []} columns={[["channel","注册渠道"],["users","会话用户"],["conversations","会话数"],["skill_users","使用 Skill 用户"]]} />
      <h3 className="adm-section-title">待跟进问题</h3><DataTable search={false} loading={loading} items={(data.pending || []).map((r: Row) => ({...r,status:r.status === 'following' ? '跟进中' : '待跟进'}))} columns={[["nickname","用户"],["title","会话"],["category","问题"],["status","状态"]]} actions={(r: Row) => <Link className="adm-text-link" to={`/admin/users/conversations/${encodeURIComponent(r.thread_id)}#turn-${r.turn_id}`}>查看该轮</Link>} empty="暂无待跟进标注。" />
      <h3 className="adm-section-title">每日会话</h3><DataTable search={false} loading={loading} items={data.daily || []} columns={[["day","日期"],["conversations","会话数"]]} />
    </> : <><RecommendationInsights demo={demo} />
      <h3 className="adm-section-title">场景内 Skill 使用</h3><DataTable search={false} loading={loading && !demo} items={data.scenes || []} columns={[["name","场景"],["users","使用用户"],["turns","使用轮次"]]} actions={demo ? undefined : (r: Row) => <Link className="adm-text-link" to={link({scene:r.scene})}>查看记录</Link>} />
      <h3 className="adm-section-title">Skill 执行明细</h3><p className="adm-caption">同一轮同一 Skill 记一次；成功率 = 本版成功 /（成功 + 失败），其他状态不计入分母。四场景内各自去重，用户数不可跨场景相加。</p><DataTable search={false} loading={loading && !demo} items={(data.items || []).map((r: Row) => ({ ...r, other_status: `取消 ${r.cancelled || 0} · 中断 ${r.interrupted || 0} · 运行中 ${r.running || 0} · 历史未识别 ${r.legacy || 0}` }))} columns={[["name","Skill"],["users","使用用户"],["turns","使用轮次"],["success","成功"],["failed","失败"],["other_status","其他状态"],["success_rate","本版成功率 %"]]} actions={demo ? undefined : (r: Row) => <Link className="adm-text-link" to={link({skill:r.skill_id})}>查看记录</Link>} />
    </>}
  </section>
}
function RecommendationInsights({ demo = false }: { demo?: boolean }) {
  const [days, setDays] = useState('30')
  const params = new URLSearchParams({ days })
  const { data: actualData, loading, error, reload } = useRecords(`/skill-recommendation-analytics?${params}`)
  const data = demo ? demoRecommendationAnalytics : actualData
  const sourceNames: Record<string, string> = {
    assistant_name_match: 'Agent 回复命中 Skill 名称', keyword_search: '关键词检索',
    automatic_skill_route: 'Agent 意图识别路由', tool_form_shown: '工具表单直出',
    web_research: '联网检索', no_match: '未匹配到 Skill', fallback_disabled: '未启用补充推荐',
    search_unavailable: '检索不可用', empty_query: '没有有效检索内容', search_error: '检索异常',
  }
  return <section className="adm-insights adm-recommendation-insights">
    <div className="adm-insights-head"><div><h2 className="adm-section-title">Skill 使用整体大盘</h2><p className="adm-caption">按全部 Skill 和入口汇总观察推荐量、采纳情况与执行结果；具体 Skill 归因在下方筛选下钻。</p></div>
      <div className="adm-actions adm-recommendation-filters">{demo ? <span className="adm-demo-period">演示范围 · 近 30 天</span> : <select aria-label="Skill 整体分析时间范围" value={days} onChange={e => setDays(e.target.value)}>{[['7','近 7 天'],['30','近 30 天'],['90','近 90 天'],['all','全部时间']].map(([v,name]) => <option key={v} value={v}>{name}</option>)}</select>}
        {!demo && <button onClick={reload}>刷新</button>}</div></div>
    <Notice error={!demo}>{demo ? '' : error}</Notice><AnalyticsNote>{data.note}</AnalyticsNote>
    {demo && <p className="adm-caption">示例数据固定为近 30 天；场景和 Skill 筛选作用于下方归因明细，顶部汇总保留整体演示口径。</p>}
    {data.totals && <dl className="adm-totals">{Object.entries(data.totals).map(([k,v]) => <div key={k}><dt>{k}</dt><dd>{display(v)}</dd></div>)}</dl>}
    <h3 className="adm-section-title">推荐机制</h3>
    <DataTable search={false} loading={loading && !demo} items={(data.by_source || []).map((row: Row) => ({ ...row, source: sourceNames[row.source] || row.source }))} columns={[["source","触发来源"],["attempts","相关轮次"],["eligible","可统计轮次"],["recommended","出现推荐卡轮次"],["recommendation_rate","推荐率 %"]]} empty="还没有推荐记录。" />
    <h3 className="adm-section-title">场景与意图路由</h3>
    <div className="adm-recommendation-tables"><div><DataTable search={false} loading={loading && !demo} items={data.by_scene || []} columns={[["name","场景"],["attempts","轮次"],["eligible","可统计"],["recommended","有推荐"],["recommendation_rate","推荐率 %"]]} /></div>
      <div><DataTable search={false} loading={loading && !demo} items={data.by_route || []} columns={[["intent_route","意图路由"],["attempts","轮次"],["eligible","可统计"],["recommended","有推荐"],["auto_skill_routes","自动选 Skill"],["recommendation_rate","推荐率 %"]]} /></div></div>
    <h3 className="adm-section-title">输入类型对照</h3>
    <DataTable search={false} loading={loading && !demo} items={data.by_input || []} columns={[["input","输入方式"],["attempts","轮次"],["eligible","可统计"],["recommended","有推荐"],["recommendation_rate","推荐率 %"]]} />
    <SkillPathDrilldown days={days} demo={demo} />
  </section>
}
function SkillPathDrilldown({ days, demo }: { days: string; demo: boolean }) {
  const [scene, setScene] = useState('')
  const [skill, setSkill] = useState('')
  const params = new URLSearchParams({ days })
  if (scene) params.set('scene', scene)
  if (skill) params.set('skill', skill)
  const { data: actualData, loading, error, reload } = useRecords(`/skill-path-analytics?${params}`)
  const data = demo ? demoSkillPathAnalytics(scene, skill) : actualData
  // Demo opens with a concrete Skill so the prototype is immediately legible.
  // Actual data stays at the Skill list until the operator explicitly selects
  // one; the detail cards then represent exactly one Skill as the unit.
  const selectedSkill = demo ? (data.selected_skill_id || skill) : skill
  const selected = (data.skills || []).find((row: Row) => row.skill_id === selectedSkill)
  const skills = (data.skill_options || []).filter((row: Row) => !scene || row.scene === scene || (row.scenes || []).includes(scene) || (demo && (row.scenes || []).includes(sceneNames[scene])))
  const routeNames: Record<string, string> = {
    agent_recommendation: 'Agent 对话推荐', agent_intent_route: 'Agent 意图识别', market_search: '市场自由搜索',
    market_browse: '市场场景浏览', detail_direct: '直接打开 Skill', chat_direct: '对话中直接调用', workspace_direct: '工作台直接调用',
  }
  const stageRows = (row: Row) => {
    if (row.source === 'agent_recommendation') return [['可推荐轮次', row.opportunities], ['成为推荐', row.entries], ['实际曝光', row.exposures], ['补记曝光', row.inferred_exposures], ['点击', row.clicks], ['开表单', row.forms], ['运行', row.runs], ['成功', row.successes]]
    if (row.source === 'agent_intent_route') return [['识别路由', row.entries], ['展示表单/备选', row.exposures], ['选择/打开', row.clicks || row.forms], ['运行', row.runs], ['成功', row.successes]]
    return [['打开入口', row.entries], ['载入对话', row.clicks], ['提交运行', row.runs], ['运行成功', row.successes]]
  }
  const methodsLabel: Record<string, string> = { keyword_search: '关键词检索', assistant_name_match: 'Agent 回复命中 Skill 名称' }
  return <section className="adm-skill-path-drilldown">
    <div className="adm-skill-path-heading"><div><h3>按 Skill 下钻入口归因</h3><p>先以自然 Skill 为单位，再选场景和具体 Skill，对比每条入口路径的进入、转化与运行结果。</p></div>
      <div className="adm-skill-path-filters">
        <label><span>场景</span><select aria-label="按场景筛选 Skill 归因" value={scene} onChange={e => { setScene(e.target.value); setSkill('') }}><option value="">全部场景</option>{Object.entries(sceneNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
        <label><span>Skill</span><select aria-label="选择具体 Skill 做入口归因" value={selectedSkill} onChange={e => setSkill(e.target.value)}><option value="">选择 Skill</option>{skills.map((row: Row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
        {!demo && <button onClick={reload}>刷新</button>}
      </div></div>
    <Notice error={!demo}>{demo ? '' : error}</Notice>
    {demo && <AnalyticsNote>{data.note}</AnalyticsNote>}
    {!demo && <AnalyticsNote>{data.note}</AnalyticsNote>}
    {!demo && !selectedSkill && <>
      <h4 className="adm-section-title">Skill 归因概览</h4>
      <p className="adm-caption">每一行是一个 Skill；用户数按自然用户去重。选择上方 Skill 后，下钻到它的具体入口路径。</p>
      <DataTable search={false} loading={loading} items={data.skills || []} columns={[["name", "Skill"], ["scenes", "涉及场景"], ["recommendations", "Agent 推荐"], ["intent_routes", "意图路由"], ["market_search_opens", "市场搜索进入"], ["market_browse_opens", "市场浏览进入"], ["recommendation_rate", "推荐率 %"]]} actions={(row: Row) => <button className="adm-text-link" onClick={() => setSkill(row.skill_id)}>查看入口归因</button>} empty="该时间范围暂无 Skill 记录。" />
    </>}
    {loading && !demo ? <p className="adm-empty">正在读取 Skill 入口归因…</p> : selectedSkill ? <>
      <div className="adm-selected-skill-summary">
        <div><span>当前 Skill</span><strong>{selected?.name || skills.find((row: Row) => row.id === selectedSkill)?.name || selectedSkill}</strong></div>
        <div><span>Agent 推荐</span><strong>{selected?.recommendations ?? 0}<small> 次</small></strong></div>
        <div><span>意图识别路由</span><strong>{selected?.intent_routes ?? 0}<small> 次</small></strong></div>
        <div><span>市场搜索进入</span><strong>{selected?.market_search_opens ?? 0}<small> 次</small></strong></div>
        <div><span>市场浏览进入</span><strong>{selected?.market_browse_opens ?? 0}<small> 次</small></strong></div>
      </div>
      <div className="adm-skill-path-grid">
        {(data.paths || []).map((row: Row) => {
          const stages = stageRows(row)
          const hasData = Number(row.entries || 0) + Number(row.runs || 0) > 0
          return <article className={`adm-skill-path-card ${hasData ? '' : 'is-empty'}`} key={row.source}>
            <header><div><h4>{routeNames[row.source] || row.label}</h4><p>{hasData ? `${row.users || 0} 位使用用户` : '本时间范围暂无该入口记录'}</p></div><span className="adm-entry-badge">{row.entries || 0} 次进入</span></header>
            <div className="adm-path-stages">{stages.map(([label, value]) => <div key={String(label)}><span>{label}</span><strong>{value ?? 0}</strong></div>)}</div>
            {row.source === 'agent_recommendation' && <p className="adm-path-methods">推荐机制：{Object.entries(row.methods || {}).length ? Object.entries(row.methods || {}).map(([key, value]) => `${methodsLabel[key] || key} ${value}`).join(' · ') : '暂无机制明细'}</p>}
            {row.source === 'agent_recommendation' && <footer><span>推荐率 <b>{row.recommendation_rate ?? 0}%</b></span><span>曝光率 <b>{row.exposure_rate ?? 0}%</b></span><span>点击率 <b>{row.click_rate ?? 0}%</b></span><span>点击→运行 <b>{row.click_to_run_rate ?? 0}%</b></span><span>运行成功 <b>{row.run_success_rate ?? 0}%</b></span></footer>}
            {row.source === 'agent_intent_route' && <footer><span>路由→展示操作 <b>{row.route_to_open_rate ?? 0}%</b></span><span>路由→运行 <b>{row.route_to_run_rate ?? 0}%</b></span><span>运行成功 <b>{row.run_success_rate ?? 0}%</b></span></footer>}
            {row.source !== 'agent_recommendation' && row.source !== 'agent_intent_route' && <footer><span>入口→对话 <b>{row.entry_to_chat_rate ?? 0}%</b></span><span>对话→运行 <b>{row.chat_to_run_rate ?? 0}%</b></span><span>运行成功 <b>{row.run_success_rate ?? 0}%</b></span>{(row.failed || row.cancelled) ? <span>失败 {row.failed || 0} · 取消 {row.cancelled || 0}</span> : null}</footer>}
          </article>
        })}
      </div>
    </> : <p className="adm-empty">先选择场景或 Skill 查看入口归因。</p>}
  </section>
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

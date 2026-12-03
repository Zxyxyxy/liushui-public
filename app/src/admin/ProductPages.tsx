import { useState } from 'react'
import { useAuth } from '../store/AuthContext'
import { useSkills } from '../store/SkillsContext'
import { useSceneCatalog } from '../store/SceneCatalogContext'
import { SCENE_MAP } from '../data/scenes'
import { adminApi, display, useRecords, type Row } from './api'
import { DataTable, Dialog, Fields, Notice, PageHead } from './ui'

const ids = ['job', 'abroad', 'exam', 'study'] as const
const getSceneOptions = (): [string, string][] => ids.map(id => [id, SCENE_MAP[id].name])
const blank = (scene = 'job'): Row => ({ id: '', name: '', promise: '', icon: '✨', scene, scenes: [scene], credits: 0, tags: [], good_for: [], needs: [], sort: 50, fields: [{ key: 'goal', label: '你想完成什么', type: 'textarea', required: true }], prompt: '请根据用户需求给出清晰、可操作的结果。\n\n用户需求：{goal}', sample: { input: '', output: '' } })

export function ProductPages({ scenes = false }: { scenes?: boolean }) {
  return scenes ? <ScenesPage /> : <SkillsPage />
}

function SkillsPage() {
  useSceneCatalog()
  const sceneOptions = getSceneOptions()
  const { user } = useAuth()
  const canWrite = user?.admin?.role !== 'viewer'
  const { data, error, loading, reload } = useRecords('/catalog/skills')
  const { reload: reloadSkills } = useSkills()
  const [editing, setEditing] = useState<Row | null>(null)
  const [importing, setImporting] = useState(false)
  const [scene, setScene] = useState('')
  const [notice, setNotice] = useState('')
  const changed = () => { reload(); reloadSkills() }
  const items = data.items.map((r: Row) => ({ ...r, ...(r.draft || r.published), state: `${display(r.status)}${r.draft ? ' · 有草稿' : ''}`, scenes: (r.draft || r.published)?.scenes || [] }))
  return <>
    <PageHead title="Skill 管理" description="上传、编辑并试运行 Skill；发布后同步到用户端和对应场景。">
      <button onClick={reload}>刷新</button><button onClick={() => downloadConfig()}>下载 MD 模板</button>{canWrite && <><button onClick={() => setImporting(true)}>上传 Skill</button><button className="adm-primary" onClick={() => setEditing({ draft: blank(), version: 0, status: 'draft' })}>新建 Skill</button></>}
    </PageHead>
    <Notice error>{error}</Notice><Notice>{notice}</Notice>
    <DataTable items={items.filter((r: Row) => !scene || r.scenes.includes(scene))} loading={loading}
      columns={[["skill_code", "编号"], ["name", "Skill"], ["id", "英文代号"], ["scenes", "关联场景"], ["credits", "积分"], ["state", "发布状态"], ["version", "版本"]]}
      controls={<select aria-label="按关联场景筛选" value={scene} onChange={e => setScene(e.target.value)}><option value="">全部场景</option>{sceneOptions.map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select>}
      actions={row => <button className="adm-link" onClick={() => setEditing(data.items.find((r: Row) => r.id === row.id))}>{canWrite ? '编辑与发布' : '查看配置'}</button>} />
    {editing && <SkillEditor row={editing} readOnly={!canWrite} onClose={() => setEditing(null)} onChanged={changed} onNotice={setNotice} />}
    {importing && <ImportSkill onClose={() => setImporting(false)} onImported={item => { changed(); setImporting(false); setEditing({ id: item.id, skill_code:item.skill_code, draft: item, version: item.version, revision: item.revision, status: item.status || (item.version ? 'active' : 'draft') }) }} />}
  </>
}

function downloadConfig(form?: Row) {
  const content = form ? JSON.stringify({ schema_version: 1, ...form }, null, 2) : '---\nname: example-skill\ndescription: 描述工具解决什么问题，以及何时使用。\nmetadata:\n  liushui-name: 示例工具\n---\n\n# 执行步骤\n1. 理解用户目标与材料。\n2. 输出清晰、可操作的结果。\n\n# 输出要求\n先给结论，再说明依据；信息不足时明确指出。\n'
  const url = URL.createObjectURL(new Blob([content], { type: form ? 'application/json' : 'text/markdown' }))
  const a = document.createElement('a'); a.href = url; a.download = form ? String(form.id || 'skill') + '.json' : 'SKILL.md'; a.click(); URL.revokeObjectURL(url)
}

function SkillDocument({ base, onApply, disabled = false, editor = false }: { base?: Row; editor?: boolean; onApply: (item: Row) => Promise<void> | void; disabled?: boolean }) {
  const [file, setFile] = useState<File | null>(null)
  const [legacy, setLegacy] = useState(false)
  const [form, setForm] = useState<Row>({ id: '', name: '', promise: '', scene: 'job' })
  const [preview, setPreview] = useState<Row | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [replace, setReplace] = useState(false)
  async function parse() {
    if (!file) return
    setBusy(true); setError(''); setPreview(null); setReplace(false)
    try {
      if (file.size > 150000) throw new Error('文件不能超过 150 KB')
      let content: string
      try { content = new TextDecoder('utf-8', { fatal:true }).decode(await file.arrayBuffer()) } catch { throw new Error('文件编码无效，请另存为 UTF-8 后上传') }
      const ordinary = file.name.toLowerCase().endsWith('.md') && !content.replace(/^\uFEFF/, '').replace(/\r\n/g, '\n').startsWith('---\n')
      setLegacy(ordinary)
      if (ordinary && !base && (!form.id || !form.name || !form.promise)) throw new Error('普通 MD 没有文件头，请补充下方代号、名称和用途，再解析。')
      const r = await adminApi<Row>('/catalog/skills/preview', 'POST', { ...form, ...(base ? { id:base.id, name:base.name, promise:base.promise, scene:base.scene, target_id:base.id, base } : {}), filename:file.name, content })
      setPreview(r)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <section className="adm-file-panel">
    <h3>上传 Skill 文件</h3><p className="adm-caption">推荐 SKILL.md：YAML 头部填写 name、description，正文写执行步骤和输出要求。name 作为流水英文代号，须为 2—50 位、以小写字母开头。支持 UTF-8 .md / 流水 JSON v1，最大 150 KB。</p>
    <input aria-label="Skill 文件" type="file" accept=".md,.json" disabled={disabled || busy} onChange={e => { setFile(e.target.files?.[0] || null); setPreview(null); setLegacy(false); setError(''); setReplace(false) }} />
    {legacy && !base && <Fields fields={[{ key:'id',label:'英文代号' },{ key:'name',label:'名称' },{ key:'promise',label:'一句话用途' },{ key:'scene',label:'主场景',type:'select',options:getSceneOptions() }]} value={form} onChange={v => { setForm(v); setPreview(null) }} />}
    <div className="adm-actions"><button type="button" disabled={!file || disabled || busy} onClick={parse}>{busy ? '处理中…' : '解析并预览'}</button><button type="button" onClick={() => downloadConfig()}>下载 MD 模板</button><button type="button" onClick={() => downloadConfig(base || { ...blank(), id:'example-skill', name:'示例工具', promise:'填写工具用途' })}>{base ? '导出当前 JSON 配置' : '下载 JSON 模板'}</button></div>
    <p className="adm-caption">MD 正文作为文字指令运行，默认生成一个用户需求输入框；多字段表单使用 JSON。暂不支持含脚本、引用文件的 ZIP 包。</p>
    <Notice error>{error}</Notice>
    {preview && <div className="adm-import-preview"><strong>{preview.format} · 校验通过</strong><span>{preview.item.skill_code || '保存时自动分配编号'} · {preview.item.name}（{preview.item.id}）</span><span>输入字段：{preview.item.fields.map((f: Row) => f.label).join('、')} · 关联场景：{preview.item.scenes.map((x:string) => SCENE_MAP[x as keyof typeof SCENE_MAP]?.name || x).join('、')}</span>{preview.warnings.map((w:string) => <p key={w}>{w}</p>)}<details><summary>查看解析后的执行指令</summary><pre className="adm-product-output">{preview.item.prompt}</pre></details>
      {preview.existing && !base && <label className="adm-field-check"><input type="checkbox" checked={replace} onChange={e => setReplace(e.target.checked)} /> 同代号 Skill 已存在；确认替换其草稿，线上版本不变</label>}
      <div><button type="button" className="adm-primary" disabled={disabled || busy || (preview.existing && !base && !replace)} onClick={async () => { setBusy(true); setError(''); try { await onApply(preview.item); setPreview(null); setFile(null) } catch(e) { setError((e as Error).message) } finally { setBusy(false) } }}>{editor ? '应用到当前编辑内容' : '导入为草稿'}</button></div>
    </div>}
  </section>
}

function ImportSkill({ onClose, onImported }: { onClose: () => void; onImported: (item: Row) => void }) {
  const [busy, setBusy] = useState(false)
  return <Dialog title="上传 Skill" className="adm-skill-import" onClose={onClose} busy={busy}>
    <SkillDocument disabled={busy} onApply={async item => { setBusy(true); try { const result = await adminApi<{item:Row}>('/catalog/skills/draft','POST',item); onImported(result.item) } finally { setBusy(false) } }} />
    <div className="adm-dialog-footer"><button type="button" disabled={busy} onClick={onClose}>关闭</button></div>
  </Dialog>
}

function SkillEditor({ row, readOnly, onClose, onChanged, onNotice }: { row: Row; readOnly: boolean; onClose: () => void; onChanged: () => void; onNotice: (s: string) => void }) {
  useSceneCatalog()
  const sceneOptions = getSceneOptions()
  const [form, setForm] = useState<Row>(() => structuredClone(row.draft || row.published || blank()))
  const [tab, setTab] = useState('basic')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(row.revision || 0)
  const [version, setVersion] = useState(row.version || 0)
  const [skillCode, setSkillCode] = useState(row.skill_code || '')
  const [review, setReview] = useState(row.review || 'draft')
  const [reason, setReason] = useState('')
  const [saved, setSaved] = useState(!!row.draft)
  const [dirty, setDirty] = useState(false)
  const [tested, setTested] = useState(!!row.tested)
  const [input, setInput] = useState<Row>({})
  const [output, setOutput] = useState('')
  const { data: history, reload: reloadHistory } = useRecords(`/catalog/skills/${encodeURIComponent(form.id || 'new')}/history`)
  const change = (next: Row) => { setForm(next); setDirty(true); setSaved(false); setTested(false) }
  const update = (key: string, value: unknown) => change({ ...form, [key]: value })
  async function action(fn: () => Promise<void>) { setBusy(true); setError(''); setNotice(''); try { await fn() } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }
  const special = Boolean(row.code_managed) || form.execution?.type === 'native_skill'
  const reviewLabel = ({ published:'已发布', draft:'草稿', pending:'待审核', rejected:'已驳回' } as Record<string,string>)[review] || display(review)
  return <Dialog className="adm-skill-editor" title={row.id ? `编辑 Skill · ${form.name}` : '新建 Skill'} onClose={onClose} busy={busy}>
    <div className="adm-tabs adm-product-tabs">{[['basic', '基础与展示'], ['execute', '文件与执行'], ['scenes', '场景与积分'], ['publish', '测试与发布']].map(([key, label]) => <button type="button" key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}</div>
    <div className="adm-editor-body"><div className="adm-skill-identity"><strong>{skillCode || '保存后自动分配编号'}</strong><span>{form.id || '新 Skill'} · {version ? '线上 v' + version : '尚未发布'}</span></div><fieldset disabled={busy || readOnly} className="adm-product-fields">
      {tab === 'basic' && <>
        <section className="adm-editor-section"><h3>基础信息</h3><Fields fields={[{ key: 'name', label: '名称', max: 80 }, { key: 'icon', label: '图标（Emoji）', max: 8 }, { key: 'promise', label: '一句话用途', type: 'textarea', max: 300 }]} value={form} onChange={change} />
        <label className="adm-product-label">英文代号<input value={form.id} disabled={!!row.id || revision > 0} onChange={e => update('id', e.target.value)} /></label>
        </section><details className="adm-editor-section"><summary>卡片展示与推荐信息</summary>{[['tags', '标签'], ['good_for', '适合哪些任务'], ['needs', '需要用户提供的材料']].map(([key, label]) => <label className="adm-product-label" key={key}>{label}（每行一条）<textarea rows={3} value={(form[key] || []).join('\n')} onChange={e => update(key, e.target.value.split('\n'))} /></label>)}
        <Fields fields={[{ key: 'recommend_reason', label: '推荐理由', type: 'textarea', required: false }, { key: 'source_repo', label: '来源项目', required: false }, { key: 'source_origin', label: '来源说明', type: 'textarea', required: false }, { key: 'source_badge', label: '卡片推荐词', required: false }]} value={form} onChange={change} />
        </details><details className="adm-editor-section"><summary>输入输出示例</summary><label className="adm-product-label">示例输入<textarea rows={3} value={form.sample?.input || ''} onChange={e => update('sample', { ...form.sample, input: e.target.value })} /></label>
        <label className="adm-product-label">示例输出<textarea rows={4} value={form.sample?.output || ''} onChange={e => update('sample', { ...form.sample, output: e.target.value })} /></label></details>
      </>}
      {tab === 'execute' && <>
        {special && <Notice>此 Skill 使用专门的业务执行流程，提示词和输入字段由研发维护；可配置展示内容、场景与积分。{form.execution && <span> 包 {form.execution.version} · {form.execution.hash?.slice(0,12)} · {form.execution.toolsVersion}</span>}</Notice>}
        <SkillDocument editor base={form.id ? form : undefined} disabled={special || readOnly || busy} onApply={item => { const { revision: _r, version: _v, skill_code: _c, ...config } = item; change(config); setNotice('文件已应用到编辑内容，保存草稿后试运行。') }} />
        <details className="adm-editor-section"><summary>高级编辑 · 执行指令与输入字段</summary><fieldset disabled={special || readOnly || busy}>
          <label className="adm-product-label">执行提示词<textarea rows={12} value={form.prompt} onChange={e => update('prompt', e.target.value)} /></label>
          <p className="adm-caption">使用 {'{字段代号}'} 引用用户输入；每个变量需有对应表单字段。普通花括号请写成双花括号。</p>
          {(form.fields || []).map((f: Row, i: number) => <div className="adm-product-field-row" key={i}>
            <Fields fields={[{ key: 'key', label: '字段代号' }, { key: 'label', label: '字段标题' }, { key: 'type', label: '类型', type: 'select', options: [['text', '单行文字'], ['textarea', '多行文字'], ['select', '单选']] }, { key: 'placeholder', label: '输入提示', required: false }, { key: 'required', label: '必填', type: 'checkbox' }, { key: 'upload', label: '允许上传资料辅助填写', type: 'checkbox' }]} value={f} onChange={next => update('fields', form.fields.map((v: Row, n: number) => n === i ? next : v))} />
            {f.type === 'select' && <label className="adm-product-label">选项（每行一条）<textarea value={(f.options || []).join('\n')} onChange={e => update('fields', form.fields.map((v: Row, n: number) => n === i ? { ...v, options: e.target.value.split('\n') } : v))} /></label>}
            <button type="button" onClick={() => update('fields', form.fields.filter((_: Row, n: number) => n !== i))}>移除字段</button>
          </div>)}
          <button type="button" onClick={() => update('fields', [...form.fields, { key: '', label: '', type: 'text', required: true }])}>添加输入字段</button>
        </fieldset></details>
      </>}
      {tab === 'scenes' && <>
        <section className="adm-editor-section"><h3>关联场景（可多选）</h3><div className="adm-scene-choices">{sceneOptions.map(([key, label]) => <label key={key}><span>{label}</span><input type="checkbox" checked={form.scenes.includes(key)} onChange={e => update('scenes', e.target.checked ? [...form.scenes, key] : form.scenes.filter((s: string) => s !== key))} /></label>)}</div></section>
        <Fields fields={[{ key: 'scene', label: '主场景', type: 'select', options: sceneOptions.filter(([key]) => form.scenes.includes(key)) }, { key: 'credits', label: '每次运行积分', type: 'number', min: 0, max: 10000 }, { key: 'sort', label: '默认展示顺序（数字越小越靠前）', type: 'number', min: 0, max: 10000 }]} value={form} onChange={change} />
      </>}
      {tab === 'publish' && <>
        <p className="adm-caption">当前线上版本：{version || '尚未发布'}；审核状态：{reviewLabel}。保存草稿不影响用户；试运行成功后提交审核。</p>
        <Fields fields={(form.fields || []).map((f: Row) => ({ key: f.key, label: f.label || f.key, type: f.type || 'textarea', options: (f.options || []).map((s: string) => [s, s]), required: !!f.required }))} value={input} onChange={setInput} />
        <div className="adm-actions adm-product-actions"><button disabled={!saved || busy} onClick={() => action(async () => { setTested(false); const r = await adminApi<{ output: string }>(`/catalog/skills/${encodeURIComponent(form.id)}/test`, 'POST', { input }); setOutput(r.output); setTested(true); setNotice('试运行成功，可提交审核。') })}>试运行（消耗模型额度）</button>
          <button disabled={!saved || !tested || busy || review === 'pending'} onClick={() => action(async () => { const r=await adminApi<{revision:number}>(`/catalog/skills/${encodeURIComponent(form.id)}/submit`, 'POST', { revision }); setRevision(r.revision); setReview('pending'); onChanged(); setNotice('已提交审核。') })}>提交审核</button>
          <button className="adm-primary" disabled={!saved || !tested || busy || review !== 'pending'} onClick={() => action(async () => { await adminApi(`/catalog/skills/${encodeURIComponent(form.id)}/publish`, 'POST', { reason: '运营审核通过', revision }); onChanged(); onNotice('Skill 已发布，用户端与场景配置已同步。'); onClose() })}>审核通过并发布</button></div>
        {review === 'pending' && <div className="adm-product-bind"><input aria-label="驳回原因" placeholder="驳回原因" value={reason} onChange={e => setReason(e.target.value)} /><button disabled={!reason.trim()} onClick={() => action(async () => { const r=await adminApi<{revision:number}>(`/catalog/skills/${encodeURIComponent(form.id)}/reject`, 'POST', { reason, revision }); setRevision(r.revision); setReview('rejected'); setNotice('已驳回，草稿保留供修改。') })}>驳回</button></div>}
        {version > 0 && <div className="adm-product-actions adm-actions"><button onClick={() => action(async () => { await adminApi(`/catalog/skills/${encodeURIComponent(form.id)}/status`, 'PATCH', { status: row.status === 'inactive' ? 'active' : 'inactive', reason: '运营调整上架状态' }); onChanged(); onClose() })}>{row.status === 'inactive' ? '重新上架' : '下架 Skill'}</button></div>}
        {output && <pre className="adm-product-output">{output}</pre>}
        <h3 className="adm-section-title">历史版本</h3>
        <div className="adm-product-links">{history.items.map((item: Row) => <div key={item.version} className="adm-product-history"><span>版本 {item.version} · {display(item.created_at)}</span><button disabled={readOnly || busy || item.version === version} onClick={() => action(async () => { await adminApi(`/catalog/skills/${encodeURIComponent(form.id)}/rollback`, 'POST', { version: item.version, reason: '运营恢复历史版本' }); onChanged(); reloadHistory(); onClose() })}>恢复此版本</button></div>)}</div>
      </>}
    </fieldset>
    <Notice error>{error}</Notice><Notice>{notice}</Notice></div>
    <div className="adm-dialog-footer"><span className="adm-editor-footer-status">{dirty ? '有未保存的编辑' : saved ? '草稿已保存' : version ? '当前线上配置' : '尚未保存'} · 保存不影响线上版本</span><button disabled={busy} onClick={onClose}>关闭</button>{!readOnly && <button className="adm-primary" disabled={busy} onClick={() => action(async () => { const result=await adminApi<{item: Row}>('/catalog/skills/draft', 'POST', { ...form, tags: form.tags.filter(Boolean), good_for: form.good_for.filter(Boolean), needs: form.needs.filter(Boolean), version, revision }); setRevision(result.item.revision); setVersion(result.item.version); setSkillCode(result.item.skill_code); setReview('draft'); setSaved(true); setDirty(false); setTested(false); onChanged(); setNotice('已保存草稿。试运行成功后可提交审核。') })}>{busy ? '处理中…' : '保存草稿'}</button>}</div>
  </Dialog>
}

function ScenesPage() {
  const { user } = useAuth()
  const canWrite = user?.admin?.role !== 'viewer'
  const { data, error, loading, reload } = useRecords('/catalog/scenes')
  const { reload: reloadScenes } = useSceneCatalog()
  const { reload: reloadSkills } = useSkills()
  const [selected, setSelected] = useState<Row | null>(null)
  return <>
    <PageHead title="场景配置" description="集中管理用户端场景展示、对话引导及关联 Skill。"><button onClick={reload}>刷新</button></PageHead>
    <Notice error>{error}</Notice>
    <DataTable loading={loading} items={data.items.map((s: Row) => ({ ...s, skills_count: s.skills.length, state: s.draft ? '有未发布草稿' : '已发布' }))} columns={[["name", "场景"], ["enabled", "开放状态"], ["skills_count", "关联 Skill"], ["sort", "展示顺序"], ["state", "配置状态"]]} actions={r => <button className="adm-link" onClick={() => setSelected(r)}>配置场景</button>} />
    {selected && <SceneEditor row={selected} readOnly={!canWrite} onClose={() => setSelected(null)} onChanged={() => { reload(); reloadScenes(); reloadSkills() }} />}
  </>
}

function SceneEditor({ row, readOnly, onClose, onChanged }: { row: Row; readOnly: boolean; onClose: () => void; onChanged: () => void }) {
  const [form, setForm] = useState<Row>({ ...row, ...(row.draft || {}) })
  const [revision, setRevision] = useState<number>(row.revision || 0)
  const [tab, setTab] = useState('display')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [linked, setLinked] = useState<string[]>(row.skills.map((s: Row) => s.id))
  const [candidate, setCandidate] = useState('')
  const { data: catalog } = useRecords('/catalog/skills')
  async function action(fn: () => Promise<void>) { setBusy(true); setError(''); try { await fn(); onChanged() } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }
  return <Dialog title={`${row.icon} ${row.name} · 场景配置`} onClose={onClose} busy={busy}>
    <div className="adm-tabs adm-product-tabs">{[['display', '场景展示'], ['chat', '对话引导'], ['skills', '关联 Skill']].map(([key, label]) => <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}</div>
    <fieldset disabled={readOnly || busy}>
      {tab === 'display' && <Fields fields={[{ key: 'name', label: '场景名称', max: 30 }, { key: 'short', label: '简称', max: 12 }, { key: 'icon', label: '图标', max: 8 }, { key: 'tagline', label: '场景简介', type: 'textarea', max: 150 }, { key: 'sort', label: '展示顺序', type: 'number', min: 1, max: 100 }]} value={form} onChange={setForm} />}
      {tab === 'chat' && <><Fields fields={[{ key: 'greeting', label: '对话开场白', type: 'textarea', max: 300 }, { key: 'placeholder', label: '输入框提示', max: 100 }]} value={form} onChange={setForm} /><label className="adm-product-label">示例问题（每行一个，最多 6 个）<textarea rows={6} value={form.samples.join('\n')} onChange={e => setForm({ ...form, samples: e.target.value.split('\n') })} /></label></>}
      {tab === 'skills' && <>
        <p className="adm-caption">这里与 Skill 管理使用同一份关联关系。可添加其他场景的已上线工具，并调整本场景展示顺序。</p>
        <div className="adm-product-bind"><select aria-label="选择要关联的 Skill" value={candidate} onChange={e => setCandidate(e.target.value)}><option value="">选择已上线 Skill</option>{catalog.items.filter((r: Row) => r.published && r.status === 'active' && !linked.includes(r.id)).map((r: Row) => <option key={r.id} value={r.id}>{r.published.name}</option>)}</select><button disabled={!candidate} onClick={() => { setLinked([...linked, candidate]); setCandidate('') }}>关联</button></div>
        <ol className="adm-product-links">{linked.map((id, i) => <li key={id}><span>{i + 1}. {catalog.items.find((r: Row) => r.id === id)?.published?.name || id}<small>{id}</small></span><div className="adm-actions"><button aria-label={`上移 ${id}`} disabled={i === 0} onClick={() => setLinked(v => { const n = [...v]; [n[i - 1], n[i]] = [n[i], n[i - 1]]; return n })}>↑</button><button aria-label={`下移 ${id}`} disabled={i === linked.length - 1} onClick={() => setLinked(v => { const n = [...v]; [n[i + 1], n[i]] = [n[i], n[i + 1]]; return n })}>↓</button><button onClick={() => setLinked(linked.filter(x => x !== id))}>移除</button></div></li>)}</ol>
        <button className="adm-primary" onClick={() => action(async () => { const result = await adminApi<{ revision: number }>(`/catalog/scenes/${row.id}/skills`, 'PUT', { skill_ids: linked, revision }); setRevision(result.revision); setNotice('关联关系与顺序已更新。') })}>保存关联与顺序</button>
      </>}
    </fieldset>
    <Notice error>{error}</Notice><Notice>{notice}</Notice>
    <div className="adm-dialog-footer adm-product-actions"><button disabled={busy} onClick={onClose}>关闭</button>{!readOnly && <>
      <button disabled={busy} onClick={() => action(async () => { await adminApi('/scenes', 'PATCH', { scene: row.id, enabled: !form.enabled, reason: '运营调整场景开放状态' }); setForm({ ...form, enabled: !form.enabled }); setNotice(form.enabled ? '场景已暂停，历史数据仍保留。' : '场景已开放。') })}>{form.enabled ? '暂停场景' : '开放场景'}</button>
      {tab !== 'skills' && <><button disabled={busy} onClick={() => action(async () => { const result = await adminApi<{ item: Row }>(`/catalog/scenes/${row.id}/draft`, 'PUT', { ...form, revision }); setRevision(result.item.revision); setNotice('场景草稿已保存，尚未影响用户端。') })}>保存草稿</button><button className="adm-primary" disabled={busy} onClick={() => action(async () => { const saved = await adminApi<{ item: Row }>(`/catalog/scenes/${row.id}/draft`, 'PUT', { ...form, revision }); setRevision(saved.item.revision); await adminApi(`/catalog/scenes/${row.id}/publish`, 'POST', { revision: saved.item.revision }); setRevision(saved.item.revision + 1); setNotice('已发布，用户端场景展示与对话引导已同步。') })}>发布展示配置</button></>}
    </>}</div>
  </Dialog>
}

import './jd-decode-report.css'

type Sections = Record<string, string[]>

type Source = { id: string; quote: string }

type Item = {
  title: string
  detail: string
  refs: string[]
  certainty?: string
  priority?: string
}

/**
 * Render the stable output contract of jd-decode as a preparation brief.
 * Parsing happens only in the view layer; Markdown remains the persisted,
 * copyable and downloadable source of truth.
 */
export function JdDecodeReport({ markdown }: { markdown: string }) {
  const sections = splitSections(markdown)
  if (!sections['先准备什么']) return null

  const sources = parseSources(sections['JD 原文依据'] ?? [])
  const role = parseRole(sections['岗位定位'] ?? [])
  const p0 = parseItems(sections['先准备什么'] ?? [])
  const tasks = parseItems(sections['岗位主要在做什么'] ?? [])
  const evidence = parseItems(sections['面试需要证明什么'] ?? [])
  const bonuses = parseItems(sections['可选加分'] ?? [])
  const questions = parseItems(sections['面试时值得确认'] ?? [])
  const next = parseItems(sections['再补强'] ?? [])

  return (
    <article className="jd-report" aria-label="JD 拆解与面试准备">
      <header className="jd-report__hero">
        <div className="jd-report__signal" aria-hidden="true"><i /><i /><i /></div>
        <p className="jd-report__eyebrow">面试准备简报</p>
        <h1>JD 拆解与面试准备</h1>
        <p className="jd-report__summary">{role.summary} <SourceRefs refs={role.refs} /></p>
        {role.note && <p className="jd-report__note">{role.note}</p>}
        <span className="jd-report__source-count">{sources.length || '—'} 条原文依据</span>
      </header>

      <section className="jd-report__section jd-report__priority" aria-labelledby="jd-priority-title">
        <SectionLead index="01" title="先准备什么" detail="优先完成这些，才能让面试有可讲的材料。" />
        <div className="jd-report__action-list">
          {p0.map((item, index) => <ActionRow key={index} item={item} index={index} />)}
        </div>
      </section>

      <div className="jd-report__grid">
        <section className="jd-report__section" aria-labelledby="jd-work-title">
          <SectionLead index="02" title="岗位主要在做什么" />
          <div className="jd-report__list jd-report__list--work">
            {tasks.map((item, index) => <BriefRow key={index} item={item} kind="工作" />)}
          </div>
        </section>

        <section className="jd-report__section" aria-labelledby="jd-proof-title">
          <SectionLead index="03" title="面试需要证明什么" />
          <div className="jd-report__list jd-report__list--proof">
            {evidence.map((item, index) => <BriefRow key={index} item={item} kind="能力" />)}
          </div>
        </section>
      </div>

      {(bonuses.length > 0 || questions.length > 0) && (
        <div className="jd-report__split">
          {bonuses.length > 0 && (
            <section className="jd-report__aside jd-report__aside--bonus" aria-labelledby="jd-bonus-title">
              <SectionLead index="+" title="可选加分" />
              {bonuses.map((item, index) => <CompactRow key={index} item={item} />)}
            </section>
          )}
          {questions.length > 0 && (
            <section className="jd-report__aside jd-report__aside--question" aria-labelledby="jd-question-title">
              <SectionLead index="?" title="面试时值得确认" />
              {questions.map((item, index) => <CompactRow key={index} item={item} question />)}
            </section>
          )}
        </div>
      )}

      {next.length > 0 && (
        <section className="jd-report__section jd-report__next" aria-labelledby="jd-next-title">
          <SectionLead index="04" title="再补强" detail="P0 完成后，再按重要程度补齐。" />
          <ol className="jd-report__next-list">
            {next.map((item, index) => (
              <li key={index}>
                <span className={`jd-report__priority-badge jd-report__priority-badge--${item.priority ?? 'P1'}`}>{item.priority ?? 'P1'}</span>
                <div><strong>{item.title}</strong><p>{item.detail} <SourceRefs refs={item.refs} /></p></div>
              </li>
            ))}
          </ol>
        </section>
      )}

      {sources.length > 0 && (
        <details className="jd-report__sources">
          <summary><span>JD 原文依据</span><span>{sources.length} 条</span></summary>
          <ol>
            {sources.map((source) => <li id={`jd-source-${source.id}`} key={source.id}><b>[{source.id}]</b>{source.quote}</li>)}
          </ol>
        </details>
      )}
    </article>
  )
}

function SectionLead({ index, title, detail }: { index: string; title: string; detail?: string }) {
  return <div className="jd-report__section-lead">
    <span aria-hidden="true">{index}</span>
    <div><h2>{title}</h2>{detail && <p>{detail}</p>}</div>
  </div>
}

function ActionRow({ item, index }: { item: Item; index: number }) {
  return <div className="jd-report__action-row">
    <span className="jd-report__action-number">{String(index + 1).padStart(2, '0')}</span>
    <div><h3>{item.title}</h3><p>{item.detail}</p></div>
    <SourceRefs refs={item.refs} />
  </div>
}

function BriefRow({ item, kind }: { item: Item; kind: string }) {
  return <div className="jd-report__brief-row">
    <span>{kind}</span>
    <div><h3>{item.title}{item.certainty && <em>{item.certainty}</em>}</h3><p>{item.detail} <SourceRefs refs={item.refs} /></p></div>
  </div>
}

function CompactRow({ item, question = false }: { item: Item; question?: boolean }) {
  return <div className="jd-report__compact-row">
    <span aria-hidden="true">{question ? '?' : '+'}</span>
    <div><h3>{item.title}</h3><p>{item.detail} <SourceRefs refs={item.refs} /></p></div>
  </div>
}

function SourceRefs({ refs }: { refs: string[] }) {
  if (refs.length === 0) return null
  return <span className="jd-report__refs">{refs.map((id) => <a href={`#jd-source-${id}`} key={id}>[{id}]</a>)}</span>
}

function splitSections(markdown: string): Sections {
  const sections: Sections = {}
  let current = ''
  for (const line of markdown.replace(/\r\n/g, '\n').split('\n')) {
    const heading = line.match(/^###\s+(.+)\s*$/)
    if (heading) { current = heading[1].trim(); sections[current] ??= []; continue }
    if (current) sections[current].push(line)
  }
  return sections
}

function parseRole(lines: string[]) {
  const prose = lines.filter((line) => line.trim() && !line.trim().startsWith('>'))
  const note = lines.find((line) => line.trim().startsWith('>'))?.replace(/^\s*>\s*/, '').trim() ?? ''
  const summary = clean(prose.join(' '))
  return { summary: removeRefs(summary), refs: refsOf(summary), note }
}

function parseItems(lines: string[]): Item[] {
  return lines.filter((line) => /^\s*-\s+/.test(line)).map((line) => {
    const raw = line.replace(/^\s*-\s+/, '').trim()
    const refs = refsOf(raw)
    // Keep ** markers until the title/detail split is complete. The old code
    // removed them here, so every action was rendered as a single headline.
    const body = raw.replace(/\s*\[S\d+]/g, '').replace(/\s+/g, ' ').trim()
    const match = body.match(/^\*\*(.+?)\*\*(?:（(.+?)）)?\s*(?:[—–-]|：|:)\s*(.+)$/)
    const title = clean(match?.[1] ?? body)
    const priority = title.match(/^(P[012])｜/)?.[1]
    return {
      title: clean(title.replace(/^P[012]｜/, '')),
      detail: clean(match?.[3] ?? ''),
      refs,
      certainty: match?.[2],
      priority,
    }
  })
}

function parseSources(lines: string[]): Source[] {
  return lines.map((line) => {
    const match = line.match(/^\s*-\s+\*\*\[(S\d+)]\*\*\s*[「“]?(.*?)[」”]?\s*$/)
    return match ? { id: match[1], quote: match[2] } : null
  }).filter((item): item is Source => item !== null)
}

function refsOf(text: string) { return [...text.matchAll(/\[(S\d+)]/g)].map((match) => match[1]) }
function removeRefs(text: string) { return clean(text.replace(/\s*\[S\d+]/g, '')) }
function clean(text: string) { return text.replace(/\*\*/g, '').replace(/\s+/g, ' ').trim() }

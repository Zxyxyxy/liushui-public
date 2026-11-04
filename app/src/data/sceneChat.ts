import type { WsKind } from '../lib/api'

/**
 * 场景页用的文案：对话面板的开场白、示例问题，以及场景切换条的顺序。
 * 场景本身的名字、图标、配色在 scenes.ts，这里只放场景页特有的部分。
 */
export const SCENE_ORDER: WsKind[] = ['job', 'abroad', 'exam', 'study']

export const isSceneId = (s: string | undefined): s is WsKind => !!s && (SCENE_ORDER as string[]).includes(s)

export const SCENE_CHAT: Record<WsKind, { greeting: string; samples: string[]; placeholder: string }> = {
  job: {
    greeting: '这里只聊求职。左边的投递、简历版本和 JD 都会带进对话，用工具时不用再贴一遍。',
    samples: ['帮我看看简历和字节产品岗的 JD 匹配度', '下周快手一面，帮我准备高频问题', '我该怎么写一段没有实习的项目经历', '我现在的投递进展怎么样'],
    placeholder: '说说求职上想做的事…',
  },
  abroad: {
    greeting: '这里只聊留学申请。左边每所学校的项目要求和文书版本都会带进对话。',
    samples: ['GPA 3.4 想申英国商业分析，能上什么学校', '帮我改一下 PS 的开头', '这几所学校冲刺、主申、保底怎么分', '推荐信该找谁、怎么开口'],
    placeholder: '说说申请上想做的事…',
  },
  exam: {
    greeting: '这里只聊期末复习。把要考的科目和考试时间记在左边，计划会按考试日期倒排。',
    samples: ['离高数期末还有 5 周，帮我排个复习计划', '把这章的重点整理成一页笔记', '给我出 10 道线代特征值的练习题', '模拟卷只考了 62，怎么补'],
    placeholder: '说说复习上想做的事…',
  },
  study: {
    greeting: '这里只聊作业和汇报。这周要交的东西记在左边，生成的稿子也会留在这里。',
    samples: ['帮我把这份报告搭个结构', '12 页的小组汇报 PPT 怎么分工', '帮我润色这段课程论文', '把这篇文献总结成 300 字'],
    placeholder: '说说作业上想做的事…',
  },
}

/**
 * 首页输入框：一句话属于哪个场景，第一层。只做关键词匹配，不调模型、不用等；
 * 命中最多的场景胜出。一个都没命中返回 null，再交给模型判断（classifyScene），模型也不行才让用户选。
 *
 * 除了场景本身的说法，还认两类名字：
 * - 常见的公司、岗位、学校名，说「投字节 AI 产品」「港大 ecic」就能认出来
 * - 用户自己工作台里已经记下的公司、学校、科目、作业（由调用方传 known），这一条命中算得最重
 */
const SCENE_KEYWORDS: Record<WsKind, string[]> = {
  job: ['求职', '简历', '投递', '面试', '实习', '秋招', '春招', '校招', '内推', 'offer', '笔试', '岗', 'jd', 'hr', '公司', '工作', '找工作', '暑期', '日常实习'],
  abroad: ['留学', '申请', '选校', '文书', 'ps', 'cv', '推荐信', '雅思', '托福', 'gre', 'gmat', 'gpa', '硕士', '录取', '英国', '美国', '香港', '新加坡', '澳洲', '出国', '读研', 'msc', 'master', 'phd'],
  exam: ['期末', '考试', '复习', '考研', '四级', '六级', '刷题', '错题', '模拟卷', '真题', '高数', '线代', '概率论', '挂科', '绩点', '背书', '期中', '补考'],
  study: ['作业', 'ppt', '汇报', '论文', '报告', '润色', '笔记', '总结', '翻译', '小组', '课程', '读书', '文献', '格式', 'excel', '演讲', '大作业', '课设'],
}

// 常见招聘公司：说到它们几乎都是在聊求职
const COMPANIES = ['字节', '抖音', '腾讯', '阿里', '淘宝', '蚂蚁', '美团', '京东', '百度', '快手', '小红书', '网易', '华为', '拼多多',
  '滴滴', '米哈游', 'b站', '哔哩哔哩', '携程', '微软', '谷歌', '苹果', '亚马逊', '小米', '大疆', '比亚迪', '宁德', '中金', '中信',
  '四大', '普华', '德勤', '安永', '毕马威', '麦肯锡', '宝洁', '联合利华', '欧莱雅', '国企', '央企', '银行', '券商', '国网', '电网', '中海油', '中石油']
// 岗位名：前面常带「投」「做」「想去」
const ROLES = ['产品经理', '产品', '运营', '开发', '研发', '算法', '前端', '后端', '测试', '数据分析', '设计', '交互', '市场', '销售',
  '咨询', '投行', '行研', '管培', '财务', '审计', '法务', '人力', '策划']
// 境外院校：中文简称和常见英文缩写
const SCHOOLS = ['港大', '港中文', '港科', '港理工', '港城', '新国立', '南洋理工', '帝国理工', '牛津', '剑桥', '伦敦', '曼大', '曼彻斯特',
  '爱丁堡', '华威', '墨大', '悉尼大学', '哥大', '耶鲁', '哈佛', '斯坦福', 'mit', 'ucl', 'lse', 'kcl', 'nus', 'ntu', 'hku', 'cuhk', 'hkust', 'polyu', 'cityu']

const EXTRA: Partial<Record<WsKind, string[]>> = { job: [...COMPANIES, ...ROLES], abroad: SCHOOLS }

/** known：用户工作台里已有的名字（公司、学校、科目、作业），按场景分好 */
export function matchScene(text: string, known: Partial<Record<WsKind, string[]>> = {}): WsKind | null {
  const q = text.toLowerCase().replace(/\s+/g, '')
  let best: { id: WsKind; hits: number } | null = null
  for (const id of SCENE_ORDER) {
    const words = [...SCENE_KEYWORDS[id], ...(EXTRA[id] ?? [])]
    let hits = words.filter((k) => q.includes(k)).length
    // 工作台里记过的名字最可靠：说的就是那一条
    const mine = (known[id] ?? []).map((k) => k.toLowerCase().replace(/\s+/g, '')).filter((k) => k.length >= 2)
    hits += mine.filter((k) => q.includes(k)).length * 3
    if (hits > 0 && (!best || hits > best.hits)) best = { id, hits }
  }
  return best?.id ?? null
}

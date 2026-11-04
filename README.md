# 流水 · 学生 AI 求职与留学助手

> 流水不争先，争的是滔滔不绝。

流水是给学生用的 AI 助手。在首页说一句你这学期要做成的事，比如「想投字节的 AI 产品」「高数期末还有五周」，它会把你带进对应的场景：求职、留学、期末考试、学习提效。每个场景是一个工作台，左边记进度（投了哪些公司、申了哪些学校、哪门课复习到哪），右边是只属于这个场景的对话：挑合适的工具、把需要的信息预填成表单，你确认后再运行，结果自动存回左边。

## 能做什么

**首页：一句话进场景**
- 输入一句话自动判断属于哪个场景：先按关键词（含常见公司、岗位、院校名，以及你工作台里已有的名字），认不出再问一次模型，还认不出才让你自己选
- 四张场景卡显示各自的进度分布和下一项日程；下面是跨场景的「今日 todo」和「最近在做」

**四个场景工作台**（顶部「工作台」进入，四个标签页切换，左右比例可拖动）
- 求职：想投 → 已投递 → 笔试 → 一面 / 二面 / 三面 → HR 面 → offer，可拖动改阶段；记录 JD 和投递用的简历版本；漏斗数据
- 留学申请：选校中 → 准备材料 → 已提交 → 面试 → 录取 → 已确认入读，可标冲刺 / 主申 / 保底；自动生成材料清单；申请数据
- 期末考试：还没开始 → 复习中 → 模拟卷 → 已考完，考试日期记成日程
- 学习提效：要做 → 在做 → 已交，作业截止和汇报记成日程

**场景内对话 + 工具**
- 54 个 AI 工具，覆盖求职（18）、留学申请（12）、学习提效（13）、考试备考（11）
- 每段对话属于一个场景：模型只看这个场景的进度，优先推荐这个场景的工具
- 模型把对话里已经问到的信息、工作台里存的简历 / JD / 文书预填进表单；有同类工具时可以对比着挑
- 工具结果自动存进工作台，归到某条记录时左边会高亮
- 可以上传 PDF / Word，支持联网搜索（可选）
- 结果可以导出 Word / PDF；简历类工具能只导出修改后的简历，面试题能导出带作答框的练习版
- 生成在后台进行，中途切到别的页面也不会中断，回来能接着看

**进度自动识别**
- 在对话里随口说「今天投了美团」「字节一面过了」「递了 UCL」「NUS 录了」，回答下方会弹出确认条，确认后写入工作台
- 只记用户自己说的、已经发生的事；每条都核对原话，「想投」「同学被录了」这类不会记

**其他**
- 邀请码注册，账号数据都存在服务端，换设备也能看到
- 积分制：运行工具扣积分，失败、超时或中途取消自动退回
- 每日 AI 日报 + 当日日程开屏卡片，可以在卡片里取消订阅
- 社区经验帖、工具评价、收藏

## 技术栈

| 部分 | 技术 |
|---|---|
| 前端 `app/` | React 19 · TypeScript · Vite · Tailwind CSS 4 |
| 后端 `backend/` | Python 3.9 · Flask · LangGraph（Agent 对话流程）· SQLite |
| 模型 | 任意 OpenAI 兼容接口：阿里云百炼 / DeepSeek / OpenAI / 中转网关 |
| 导出 | python-docx（Word）· reportlab（PDF，内嵌中文字体） |
| 后台 demo `admin/` | Vue 3 · TypeScript · Vite（只是形态演示，没有接入线上） |

## 目录结构

```
liushui/
├── app/                     前端
│   └── src/
│       ├── pages/           首页、场景工作台（Scene）、找工具、社区、创作中心；Chat 只留给旧对话
│       ├── components/      ChatPanel（对话界面）、workbench/（工作台部件）、结果卡片、表单……
│       ├── lib/useChatSession.ts  一段对话的全部逻辑，场景页和旧对话页共用
│       ├── data/sceneChat.ts      各场景的开场白、示例问题、首页关键词识别
│       └── lib/api.ts       所有后端接口
├── backend/                 后端
│   ├── simple_server.py     入口，所有 /api 接口
│   ├── graph/agent.py       Agent 对话流程：推荐工具、预填表单、流式输出、场景提示
│   ├── skill_retrieval.py   工具目录（名称、场景、说明）
│   ├── skill_executor.py    每个工具的提示词和执行
│   ├── scene_classify.py    首页一句话属于哪个场景（关键词认不出时调模型）
│   ├── workspace_db.py      工作台数据：四个场景的记录、日程、待办、工具结果
│   ├── workspace_context.py 注入对话的当前场景进度快照、表单预填
│   ├── workspace_stats.py   漏斗统计
│   ├── progress.py          从对话里识别求职 / 留学进度
│   ├── turn_jobs.py         后台生成任务（离开页面不中断）
│   ├── docx_export.py       导出 Word
│   ├── pdf_export.py        导出 PDF
│   ├── auth.py  db.py       登录、邀请码、积分、对话存储
│   └── .env.example         配置模板
├── skills/                  参考和集成的开源 skill（见 skills/README.md）
├── admin/                   后台管理形态 demo
└── docs/                    决策记录、规划
```

## 本地运行

需要 Python 3.9+ 和 Node.js 20+。

**1. 后端**

```bash
cd backend
pip3 install -r requirements.txt
cp .env.example .env
```

打开 `backend/.env`，至少填好一组模型配置（百炼、DeepSeek、OpenAI 兼容接口三选一）和 `AUTH_SECRET`，每一项的说明都写在文件里。然后启动：

```bash
python3 simple_server.py
```

看到 `Running on http://127.0.0.1:5000` 就说明启动好了。这个终端窗口不要关。

**2. 前端**（另开一个终端窗口）

```bash
cd app
npm install
npm run dev
```

浏览器打开 http://127.0.0.1:5173 。前端会把 `/api` 请求转发给本机 5000 端口的后端，不用另外配置。

**3. 生成邀请码**

注册需要邀请码，在 `backend` 目录运行：

```bash
python3 manage_invites.py create --count 1 --max-uses 1 --note "自己用"
```

终端会打印出邀请码。查看已有邀请码和使用情况：

```bash
python3 manage_invites.py list
```

## 常见问题

**运行工具时报「没有支持模型 xxx 的启用渠道」**
网关上这个模型暂时不可用，换一个能用的模型。在 `backend` 目录运行 `python3 probe_models.py`，它会测出网关上哪些模型能调、速度如何；把推荐的模型名填进 `.env` 的 `OPENAI_MODEL`，然后重启后端。

**浏览器打不开 127.0.0.1:5173**
看一下 `npm run dev` 的输出：如果提示端口被占用，说明之前的前端还没关，关掉旧的再启动。后端没启动时，页面能打开，但登录和对话都用不了。

**每次重启后端都要重新登录**
`.env` 里没设 `AUTH_SECRET`，按 `.env.example` 里的说明生成一个填进去。

**想分享给别人试用**
前端和后端都启动后，再开一个终端：

```bash
cloudflared tunnel --url http://127.0.0.1:5173
```

把输出的 `https://xxx.trycloudflare.com` 地址和邀请码发给对方。这是临时地址，每次重开都会变；电脑休眠或断网时，对方就打不开了。

## 数据与隐私

以下内容只保存在本机，已被 `.gitignore` 排除，不会上传到仓库：
- `backend/.env`：模型和服务的密钥
- `backend/*.db`：用户账号、对话记录、工作台数据
- `backend/uploads_data/`：用户上传的简历等文件，默认 7 天后自动删除

发给模型之前，会先把简历里的手机号、邮箱等个人信息替换成占位符（`backend/pii.py`）。

## 致谢

`skills/` 目录收录了以下开源项目，用于参考和改写平台上的工具，版权归原作者所有。本项目不用于商业用途。

| 项目 | 来源 |
|---|---|
| ClaudeSkills | https://github.com/StefanoZaghi1987/ClaudeSkills |
| academic-research-skills | https://github.com/Imbad0202/academic-research-skills |
| agent-skills | https://github.com/maaarcooo/agent-skills |
| claude-code-skills | https://github.com/jasonbhorne/claude-code-skills |
| claude-office-skills | https://github.com/tfriedel/claude-office-skills |
| claude-skill-pdf | https://github.com/wangmhao/claude-skill-pdf |
| claude-writing-skills | https://github.com/nadiem99/claude-writing-skills |
| course-builder | https://github.com/klausners/course-builder |
| essay-skills | https://github.com/clyderankin/essay-skills |
| resume-best-practices | https://github.com/StephanieKoehl/resume-best-practices |
| resume-builder-skill | https://github.com/dabydat/resume-builder-skill |
| resume-tailoring-skill | https://github.com/varunr89/resume-tailoring-skill |
| tutor-skills | https://github.com/bevibing/tutor-skills |

另有一批工具来自黎恬整理的 skill 合集。`skills/resume-jd-match/` 是本项目自己写的 skill。

# 流水 · 学生 AI 助手

> 流水不争先，争的是滔滔不绝。

流水是给学生用的 AI 助手，覆盖求职、留学申请、期末考试、学习提效。在首页说一句你这学期要做成的事，比如「想投字节的 AI 产品」「高数期末还有五周」，就会进入 `/workspace`。左栏下拉选择一个场景，只展示它的会话；左侧「对话 / 进展」切换主区，底部输入框常驻。场景快捷工具贴在输入框上方，空白对话保留常见问题，AI 回复中的推荐工具卡继续由对话数据触发。进展页包含目标进度、日程、待办、工具结果，以及求职 / 留学专用的材料库和数据页签。

公开版已移除内部网关地址、内部文档链接、个人账号标识和本机路径。发布范围与验证见 [公开版说明](docs/PUBLIC_RELEASE.md)。

## 接手先读

- [12/03 管理端主线整合](docs/ADMIN_INTEGRATION_2026-12-03.md)：会话记录、Skill/场景发布、用户与 Skill 分析，以及现有面试/JD 功能兼容。

- [合流记录](docs/INTEGRATION_2026-11-11.md)：新版用户端与统一管理中心的合并范围、验证和运行方式。
- [项目交接说明](交接说明.md)：用户端实现、待办与已知风险；开头附有合流补记。
- [文档导航与 GitHub 上传说明](docs/README.md)：目录分工、文档时效和提交范围。
- [前端说明](app/README.md)、[后端说明](backend/README.md)：运行入口与模块说明。
- [决策记录](docs/决策记录.md)：产品与实现的取舍依据。
- [简历精批本地部署版](docs/RESUME_FIX_PUBLISH_2026-11-18.md)：新版 `resume-fix` 的下载入口、安装与验收；网站在线流程保持原样。

本仓库是经过脱敏的公开版本，用户端和管理中心共用 `app/` React 前端及 `backend/` Flask 后端。管理权限按用户 ID 授予，旧独立 Vue `admin/` 不随本分支分发。历史规划和原型说明不代表当前已实现能力，最新状态以合流记录和代码为准。

## 账号与管理员权限

用户端和管理中心共用同一套账号，管理权限由服务端按用户 ID 校验。仓库不包含可直接登录的账号、密码、管理授权或业务数据库。

- 用户端：http://127.0.0.1:5173/
- 管理入口：http://127.0.0.1:5173/admin/users
- 在自己的环境注册用户，再按 [管理员初始化说明](docs/UNIFIED_ADMIN.md) 创建所有者并授予其他用户相应角色。
- 初始化生成的凭据仅保存在本机 `backend/private/`，不要提交 Git。部署者需要配置自己的模型凭据和登录签名密钥。

## 能做什么

**首页：一句话进场景**
- 输入一句话自动判断属于哪个场景：先按关键词（含常见公司、岗位、院校名，以及你在进展里记过的名字），认不出再问一次模型，还认不出才让你自己选
- 四张场景卡显示各自的进度分布和下一项日程；下面是跨场景的「今日 todo」和「最近在做」

**四个场景进展页**（顶部「进展」进入，左栏下拉选场景，用左侧「对话 / 进展」切换主区；输入框常驻，进展页内再按进度 / 日程 / 待办 / 工具结果切换）
- 求职：想投 → 已投递 → 笔试 → 一面 / 二面 / 三面 → HR 面 → offer，可拖动改阶段；记录 JD 和投递用的简历版本；漏斗数据
- 留学申请：选校中 → 准备材料 → 已提交 → 面试 → 录取 → 已确认入读，可标冲刺 / 主申 / 保底；自动生成材料清单；申请数据
- 期末考试：还没开始 → 复习中 → 模拟卷 → 已考完，考试日期记成日程
- 学习提效：要做 → 在做 → 已交，作业截止和汇报记成日程

**场景内对话 + 工具**
- 54 个 AI 工具，覆盖求职（18）、留学申请（12）、学习提效（13）、考试备考（11）
- 每段对话属于一个场景：模型只看这个场景的进度，优先推荐这个场景的工具
- 模型把对话里已经问到的信息、进展里存的简历 / JD / 文书预填进表单；有同类工具时可以对比着挑
- 工具结果自动存进进展，归到某条记录时左边会高亮
- 可以上传 PDF / Word，支持联网搜索（可选）
- 结果可以导出 Word / PDF；简历类工具能只导出修改后的简历，面试题能导出带作答框的练习版
- 生成在后台进行，中途切到别的页面也不会中断，回来能接着看

**进度自动识别**
- 在对话里随口说「今天投了美团」「字节一面过了」「递了 UCL」「NUS 录了」，回答下方会弹出确认条，确认后记入进展
- 只记用户自己说的、已经发生的事；每条都核对原话，「想投」「同学被录了」这类不会记
- 识别与回答并行；待确认建议保存在服务端，刷新后仍可确认。考试、学习提效场景的自动进度识别尚未实现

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
| 管理区 `app/src/admin/` | 与用户端共用 React 前端和账号；Flask 按用户 ID 校验管理权限 |

## 目录结构

```
liushui/
├── app/                     前端
│   └── src/
│       ├── admin/           管理中心：用户、内容、积分、分析与权限
│       ├── pages/           Home、Workspace、工具市场、社区、创作中心；LegacyRedirect 兼容旧地址
│       ├── components/      ChatPanel（对话界面）、workbench/（工作台部件）、结果卡片、表单……
│       ├── lib/useChatSession.ts  会话、流式回答、表单、附件和进度建议
│       ├── data/sceneChat.ts      各场景的开场白、示例问题、首页关键词识别
│       └── lib/api.ts       所有后端接口
├── backend/                 后端
│   ├── simple_server.py     入口，所有 /api 接口
│   ├── graph/agent.py       Agent 对话流程：推荐工具、预填表单、流式输出、场景提示
│   ├── intent_router.py     对话分流：Skill / 联网搜索 / 直接回答，并识别是否涉及进度
│   ├── skill_retrieval.py   工具目录（名称、场景、说明）
│   ├── skill_executor.py    每个工具的提示词和执行
│   ├── scene_classify.py    首页一句话属于哪个场景（关键词认不出时调模型）
│   ├── workspace_db.py      工作台数据：四个场景的记录、日程、待办、工具结果
│   ├── workspace_context.py 注入对话的当前场景进度快照、表单预填
│   ├── workspace_stats.py   漏斗统计
│   ├── progress.py          规则 + 模型识别求职 / 留学进度，确认后才写入
│   ├── turn_jobs.py         后台生成任务（离开页面不中断）
│   ├── docx_export.py       导出 Word
│   ├── pdf_export.py        导出 PDF
│   ├── auth.py  db.py       登录、邀请码、积分、对话存储
│   └── .env.example         配置模板
├── skills/                  参考和集成的开源 skill（见 skills/README.md）
├── docs/                    文档导航、决策记录、阶段进度与历史规划
├── scripts/                 安装与启动脚本
├── README.md                产品总览和运行入口
└── 交接说明.md              整体项目交接，与本文件放在一起
```

## 统一管理中心

只运行一个前端和一个后端：默认 5173 / 5000，管理中心位于同一网站的 `/admin/users`。旧独立预览使用的 5183 / 5055 可通过环境变量另行选择；不再启动 5184。登录、授权、启动和旧账号迁移见 [统一前端交接](docs/UNIFIED_ADMIN.md)。

同事接手当前版本时，请先阅读 [合流记录](docs/INTEGRATION_2026-11-11.md) 和 [统一前端交接](docs/UNIFIED_ADMIN.md)。[原独立管理端审阅说明](docs/HANDOFF_ADMIN_REVIEW.md) 仅保留作历史参考。

## 本地运行

支持 macOS / Linux；Windows 可在 WSL 中执行。需要 Git、Python 3.9+ 和 Node.js 20.19+ 或 22.12+（含 npm）。公开代码可直接克隆；运行服务需要自行安装依赖并配置模型。

**1. 克隆并安装**

下面以克隆到自己的 `~/liushui` 为例；如果已经克隆，直接进入现有仓库运行安装脚本。

```bash
git clone --branch main https://github.com/Zxyxyxy/liushui-public.git "$HOME/liushui"
cd "$HOME/liushui"
bash scripts/setup.sh
```

脚本创建隔离的 Python `.venv`，安装后端及用户端依赖，按模板生成 `backend/.env` 并随机生成固定的登录签名密钥。重复执行会保留已有 `.env`。

公开版的当前入口为 `main`，已包含统一用户端和 React 管理中心。历史实现记录中的分支名不对应公开仓库可用分支；当前安装与运行方式以本 README 为准。

**2. 配置自己的模型并启动**

打开 `backend/.env`，至少填写一组模型配置（百炼、DeepSeek、OpenAI 兼容接口三选一）。使用兼容接口时同时填写 `OPENAI_API_KEY`、`OPENAI_BASE_URL` 和实际可用的 `OPENAI_MODEL`。仓库不包含原开发者的密钥、账号或数据库；不填模型密钥时可查看界面和工具目录，但 AI 对话与工具执行不可用。

```bash
cd "$HOME/liushui"
bash scripts/dev.sh
```

浏览器打开 http://127.0.0.1:5173 。脚本同时启动用户端与 5000 端口的后端，按 Ctrl+C 同时关闭。首次启动自动建立本机数据库；`/api` 已由 Vite 转发，不需要前端密钥。macOS 安装配置完成后也可双击 `app/启动流水.command`。

**3. 生成自己的邀请码并注册**（服务启动后，另开一个终端）

```bash
cd "$HOME/liushui"
.venv/bin/python backend/manage_invites.py create --count 1 --max-uses 1 --note "本地开发"
```

用终端显示的邀请码在用户端注册即可。查看已有邀请码：

```bash
cd "$HOME/liushui"
.venv/bin/python backend/manage_invites.py list
```

## 常见问题

**运行工具时报「没有支持模型 xxx 的启用渠道」**
网关上这个模型暂时不可用，换一个能用的模型。在 `backend` 目录运行 `python3 probe_models.py`，它会测出网关上哪些模型能调、速度如何；把推荐的模型名填进 `.env` 的 `OPENAI_MODEL`，然后重启后端。

**浏览器打不开 127.0.0.1:5173**
看一下 `npm run dev` 的输出：如果提示端口被占用，说明之前的前端还没关，关掉旧的再启动。后端没启动时，页面能打开，但登录和对话都用不了。

**每次重启后端都要重新登录**
`.env` 里没设 `AUTH_SECRET`，按 `.env.example` 里的说明生成一个填进去。

**想分享给别人试用**
当前仍处于内部测试阶段，外部试用暂缓；当前模型环境不用于外部用户。下面的临时隧道方式仅用于已确认范围的内部试用。

前端和后端都启动后，再开一个终端：

```bash
cd "$HOME/liushui"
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

## 内容展示与换机备份

[EP01 / EP02 / EP04 内容与演示](showcase/README.md) · [本次源码备份与恢复说明](docs/RETURN_BACKUP.md)

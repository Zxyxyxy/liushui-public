# 流水用户端与管理端联通交接

> 公开版说明：本文保留历史实现记录；旧分支、提交与预览环境不是公开版启动入口。请从公开仓库 `main` 获取代码，按根 README 运行。个人标识与内部链接已匿名化。

> 本文为 11/10 的独立 Vue 版本历史快照，不是当前启动文档。11/11 合流后只运行 `app/` 和 `backend/`，管理入口为 `/admin/users`；旧 `admin/` 不再分发。请先读 [合流记录](INTEGRATION_2026-11-11.md) 与 [统一管理权限](UNIFIED_ADMIN.md)。本文中的路径、端口、账号和数据不属于当前合流工作区。

日期：2026-11-10。分支：`codex/commercial-admin`。先创建飞书 PRD，再实施本地研发；[PRD 与功能现状表](internal-document-removed)。

## 查看与数据范围

| 组件 | 本机入口 | 数据来源 |
|---|---|---|
| 用户端 | http://127.0.0.1:5183 | React，通过同源代理请求 5055 |
| 管理端 | http://127.0.0.1:5184 | Vue，通过同源代理请求 5055 |
| 共享后端 | http://127.0.0.1:5055 | Flask，`backend/liushui.db` |

工作目录为 `liushui-commercial`。数据库是从原 `liushui-public/backend/liushui.db` 复制的独立快照，两端在此快照上真正读写，刷新即可看到修改。旧 5173 服务与原数据库未切换，不会自动同步此处的新数据。

本机的 `backend/.env` 软链接至原用户端本机配置，模型沿用 Kimi；依赖目录复用原 checkout。新机器要安装依赖并配置自己的环境，不能依赖这些软链接。密钥、数据库、上传材料和私有登录文件均已被 Git 忽略。

管理员凭据：`backend/private/admin-login.txt`（仅本机文件权限 600）。浏览器已使用本地管理员登录。用户端验收账号是 `qa-commercial@liushui.test`，其本机凭据位于 `backend/private/qa-session.json`。本地保留“联通验收临时套餐”和明确标为测试的积分发放，便于复核；它们不代表运营成果。

## 三个终端启动

在本机当前环境运行：

```bash
cd /path/to/liushui/liushui-commercial/backend
LIUSHUI_PORT=5055 REAL_USAGE_STATS=true /path/to/liushui/liushui-public/.venv/bin/python simple_server.py
```

```bash
cd /path/to/liushui/liushui-commercial/app
APP_PORT=5183 LIUSHUI_API_TARGET=http://127.0.0.1:5055 npm run dev
```

```bash
cd /path/to/liushui/liushui-commercial/admin
ADMIN_PORT=5184 LIUSHUI_API_TARGET=http://127.0.0.1:5055 npm run dev
```

端口占用时不会自动改号，应先检查现有进程。服务均只监听 127.0.0.1。

全新环境：Python 3.9+ 创建虚拟环境，安装 `backend/requirements.txt`，复制 `.env.example` 为 `.env`，设置稳定的 `AUTH_SECRET` 和模型配置；在两个前端目录执行 `npm ci`。首次管理员用 `python setup_admin.py --generate` 初始化；已有管理员时脚本拒绝重复初始化，其他管理员由所有者创建。模型管理页保存的配置在 `backend/private/model-settings.json`，重启后覆盖环境中的模型选择，API 不返回密钥。

## 已联通内容

- 自然用户档案、当前单邮箱、登录事件、跨场景 Skill 使用、账号限制、邀请码核销和渠道备注。
- 用户钱包反馈提交、管理端工单回复、用户端查询回复。
- 54 个目录 Skill 的审核状态、上下架、积分价格；四场景的工具开关，同时限制目录展示和执行。
- 帖子、评论与评价的隐藏/恢复；隐藏内容不进入公开列表与对应统计。示例帖子显式标记，示例基数和示例评论不当成真实互动数据。
- 用户与 Skill 去重统计，Skill 分析中四场景分别统计自然用户；内容社区分析排除示例帖。
- 套餐草稿、免费套餐上架/下架、版本记录、一次领取、订单快照、积分与权益原子到账。
- 积分来源和到期、注册及发帖规则、单人/批量赠送或补偿、人数与总额预览、批次幂等、逐人结果、历史余额迁移。用户端发帖奖励文案读取后台规则，修改后刷新页面即可同步。
- 独立管理员登录、所有者/运营/只读角色、管理员停用与令牌失效、操作审计、模型配置。

## 未开通或后续范围

当前是本地联通版，不是商业化正式上线版本。在线收款、现金退款、线下收款确认、支付回调、对账和异常履约重试均未接入；付费积分包与会员只能保存草稿，订单页当前只显示实际免费领取订单。会员权益说明没有专属工具权限控制。

创作者入驻/投稿/结算、举报队列、官方内容编辑发布、多邮箱绑定、模型 token 成本和数据源配置未开发。Skill 管理针对现有官方目录，不能上传和发布任意创作者 Skill。用户端没有独立订单历史页。

分析目前是已有记录的累计口径与按日注册明细，历史 runs 主要记录成功，不据此推算成功率、留存或漏斗。现有列表搜索在前端完成；积分和审计接口最多返回最近 500 条，未接入完整服务端分页和日期范围筛选，不能用于大规模运营报表。

## 验证

```bash
cd /path/to/liushui/liushui-commercial
/path/to/liushui/liushui-public/.venv/bin/python backend/tests/test_admin_commerce.py
/path/to/liushui/liushui-public/.venv/bin/python backend/tests/test_credits.py
npm --prefix app run build
npm --prefix app run lint
npm --prefix admin run build
git diff --check
```

11 项后端集成测试、25 项原积分检查以及两端构建均通过。测试使用临时数据库并模拟模型，不以真实模型调用作为验收。浏览器已实测免费套餐领取 +25 积分、管理员发放 +30 积分后用户端由 225 变为 255，套餐标记“已领取”，两端流水一致。测试验证普通令牌不能访问管理接口、只读角色不能修改、账户隔离、并发扣款不透支、重复领取/发放不重复入账、旧余额迁移不改原流水、内容审核和规则变更。用户端 lint 无错误，原有 React 警告仍在。

## 迁移与回退

`db.init_db()`、`commerce.init_tables()` 和 `admin_api.init_tables()` 在启动时幂等建表；旧账本余额首次访问时迁入 `credit_lots` 的 `legacy` 来源，不增写虚构收入流水。到期结算与扣费在 SQLite `BEGIN IMMEDIATE` 事务中执行。

迁移其他环境前先停止写入，并用 SQLite backup API 为目标数据库创建完整备份；不要在 WAL 写入期间直接复制单个 `.db` 文件。上线时同时部署用户端、管理端和后端，指向同一数据库，并复制对应上传文件、配置模型与管理员。不得用当前验收快照覆盖仍有新增数据的原用户库。

本次回退只需停止 5183/5184/5055 的新服务，继续使用未改动的原 checkout 和数据库。若未来对正式库执行迁移，回退须同时恢复部署前的代码与数据库备份；旧版扣费逻辑不了解积分来源与有效期，不应继续写新库。回退前导出迁移后新增数据，避免丢失。

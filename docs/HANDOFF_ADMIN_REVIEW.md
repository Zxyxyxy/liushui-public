# 给同事 Codex 的交接：接入本机数据并审阅流水管理端

> 公开版说明：本文保留历史实现记录；旧分支、提交与预览环境不是公开版启动入口。请从公开仓库 `main` 获取代码，按根 README 运行。个人标识与内部链接已匿名化。

> **历史文档，请勿照下文启动当前版本。** 2026-11-11 已将新版工作台和统一 React 管理中心合到本地 `codex/integrate-user-admin`，旧 Vue `admin/` 已从合流结果移除。当前安装、启动与验证见 [合流记录](INTEGRATION_2026-11-11.md)，身份与迁移见 [UNIFIED_ADMIN.md](UNIFIED_ADMIN.md)。下文只记录原 `codex/commercial-admin` 的三服务审阅流程和旧快照；当前分支不再启动 5184 或使用独立管理员登录。

交付分支：`codex/commercial-admin`，仓库：`Zxyxyxy/liushui-public`。本分支同时包含 Vue 管理端、React 用户端、Flask 后端和 SQLite 迁移；**不能只拉取 `admin/`**。产品范围和 16 个二级入口的已开通状态见[飞书 PRD](internal-document-removed)，本机实现细节见 [LOCAL_CONNECTED.md](LOCAL_CONNECTED.md)。

## 请先完成的事

1. 保留你当前的代码和数据库。先检查 `git status` 和当前分支；不要 reset、覆盖或丢弃同事尚未提交的修改。确认本机原用户端实际使用哪一个 `liushui.db`，以及是否还有旧后端在写它。不要用此分支中的空数据库或其他人的测试快照覆盖你的库。
2. 从 GitHub 获取本分支，最好使用独立 worktree，不覆盖正在开发的分支：

   ```bash
   git fetch origin codex/commercial-admin
   git worktree add ../liushui-admin-review origin/codex/commercial-admin
   cd ../liushui-admin-review
   ```

3. **先用真实数据的快照验收**。暂停旧后端写入后，用 Python SQLite backup API 把本机原库备份到新 worktree 的 `backend/liushui.db`。把下方的 `/绝对路径/原项目/backend/liushui.db` 改成你实际确认的源库路径；目标库如果已经存在，先另选新目录，不要覆盖。

   ```bash
   python3 - '/绝对路径/原项目/backend/liushui.db' backend/liushui.db <<'PY'
   import sqlite3, sys
   from pathlib import Path
   source, target = sys.argv[1:]
   source = Path(source).resolve(strict=True)
   target = Path(target).resolve()
   if target.exists():
       raise SystemExit('目标库已存在，拒绝覆盖：' + str(target))
   src = sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)
   target.touch(exist_ok=False, mode=0o600)
   dst = sqlite3.connect(target)
   try:
       src.backup(dst)
       print('快照完成；完整性：', dst.execute('PRAGMA integrity_check').fetchone()[0])
   finally:
       dst.close(); src.close()
   PY
   ```

   这个副本含原有真实用户、积分账本、运行和社区记录，但不会随原库后续写入实时变化。数据库、`backend/uploads_data/`、`.env` 和 `backend/private/` 均被 Git 忽略。若需要验收已上传文件的预览，把原项目的 `backend/uploads_data/` 安全地复制到新 worktree 同名目录，仅保留在本机。

4. 安装依赖。使用 Node.js 22.12+（或满足 Vite 要求的更新版）和 Python 3.9+；本次 Python 测试环境为 3.9，新机器请先确认依赖可安装。在仓库根目录执行：

   ```bash
   python3 -m venv backend/.venv
   backend/.venv/bin/python -m pip install -r backend/requirements.txt
   npm --prefix app ci
   npm --prefix admin ci
   ```

   将 `backend/.env.example` 复制为 `backend/.env`，填入本机稳定的 `AUTH_SECRET`；若已有 `.env` 则保留并核对配置。审阅管理端数据不需要模型密钥；要测试 Skill 执行时再配置你自己的模型服务，切勿把密钥提交到 Git。复制原项目配置时，检查是否存在指向原库的 `LIUSHUI_DB_PATH`，快照验收时应清除该覆盖值，避免误连原库。

5. 在快照中创建**本机管理员**。从仓库根目录执行下面命令，生成的密码只在本机 `backend/private/admin-login.txt`：

   ```bash
   cd backend
   .venv/bin/python setup_admin.py --generate
   ```

   若提示“已有管理员”，说明该数据库已初始化过，不能重复创建。先核对已有管理员的归属，不要用别人的登录文件或改写密码哈希。普通用户账号不能登录管理端。

6. 分别在三个终端启动（以下命令都从仓库根目录执行）：

   ```bash
   cd backend && LIUSHUI_PORT=5055 REAL_USAGE_STATS=true .venv/bin/python simple_server.py
   ```

   ```bash
   cd app && APP_PORT=5183 LIUSHUI_API_TARGET=http://127.0.0.1:5055 npm run dev
   ```

   ```bash
   cd admin && ADMIN_PORT=5184 LIUSHUI_API_TARGET=http://127.0.0.1:5055 npm run dev
   ```

   用户端：`http://127.0.0.1:5183`；管理端：`http://127.0.0.1:5184`。两端 `/api` 都代理到同一个 5055 后端，后端默认使用快照 `backend/liushui.db`。端口被占用时先确认并停止冲突进程，不要误以为管理端自动连接了旧服务。

## 验证与审阅

从仓库根目录运行 `backend/.venv/bin/python backend/tests/test_admin_commerce.py`、`backend/.venv/bin/python backend/tests/test_credits.py`、`npm --prefix app run build`、`npm --prefix admin run build` 和 `npm --prefix app run lint`。上一轮 11 项集成测试、25 项积分检查及两端构建通过，lint 有原有警告、无错误；请在你的机器重新记录结果。这些后端测试使用临时数据库，不会写入你的快照。然后按页面口径比对快照中的 `users`、`runs`、`posts` 和 `ledger`；社区统计排除示例及隐藏内容，不能直接拿全表数量比，流水最多显示最近 500 条。确认用户端同一账号的余额、套餐领取和积分流水与管理端一致。管理端写入会改变**验收快照**，请用明确标为测试的账号/数据操作，勿在真实生产库中做发放、限制用户或隐藏内容测试。

请从产品与工程两个角度审阅这版管理端，重点回答：

- 五个一级模块、16 个二级入口的职责是否清晰；折叠菜单、原水蓝风格与常用操作路径是否合理。
- 自然用户是否按 `user_id` 统计，多个场景是否能并存；Skill 分析的四场景人数是否分别去重，社区示例/隐藏内容是否被正确排除。
- Skill 状态及积分价格、场景开关、内容隐藏/恢复是否同步影响用户端的展示和执行；各操作能否追溯管理员、原因和时间。
- 免费套餐的版本、一次领取、积分到账、权益有效期；单人/批量发放的预览、幂等、失败反馈；普通用户和只读管理员能否越权。
- 空状态、错误提示、加载状态、搜索与数据量增大后的可用性；现有需求中还有哪些管理动作缺失或交叉。

请按 `P0/P1/P2` 给出问题清单，每项包含**页面或接口、复现步骤、实际结果、预期结果、影响、代码位置**，区分“确定缺陷”“产品建议”“本轮未开通能力”。优先给出可执行的修改建议，不要把没有证据的推测写成已发生故障。审阅结束请反馈数据库快照是否成功接入、两端是否都连向同一个后端，以及测试结果；**不要在审阅阶段直接合并或部署到生产**。

## 当前明确边界

本轮只完成本地真实联通：付费套餐只能存草稿，在线收款、现金退款、线下订单确认、支付对账均未接入；创作者入驻/投稿/结算、举报队列、官方内容编辑发布、模型成本和数据源配置未开发。会员权益现为积分、有效期和说明，尚未限制会员专属 Skill。历史运行记录主要记成功，不能据此推断成功率或留存；部分列表尚无服务端分页。请把这些作为范围缺口审视，勿当作已完成能力。

需要切到正在使用的原库时，先备份、停旧后端，并确认迁移影响；再给新版后端显式设置 `LIUSHUI_DB_PATH=/绝对路径/原库/liushui.db`。此变量必须在启动 `simple_server.py` **和** `setup_admin.py` 的进程环境里都设置；仅写进 `.env` 不会被 `setup_admin.py` 读取。旧后端不能继续向已由新版积分逻辑写入的数据库并行写入。审阅阶段优先使用上述独立快照。

启动会幂等建表、补历史字段和初始积分（仅缺失相应发放记录的用户），积分读取可能触发历史余额来源迁移和到期结算，上传文件启动清理也会处理过期文件。因此不要把“只打开页面”视为数据库完全只读；迁移前后的余额和新增账本项应列入审阅。原库切换后若需回退，停止新版服务，保存切换后的增量数据，再恢复配套旧代码和迁移前备份，不能仅把后端代码降级继续写新版库。

## 可直接发给 Codex 的任务

> 请读取 `docs/HANDOFF_ADMIN_REVIEW.md`，拉取 `origin/codex/commercial-admin`，在独立 worktree 中用我本机真实数据库的快照启动管理端、用户端和共享后端。先检查数据库路径及依赖，保留我现有改动和数据；不要接真实支付。跑通文档内验收，再从产品流程、权限隔离、数据口径、积分权益一致性、页面可用性和可维护性审阅这一版。请先输出带复现证据的 P0/P1/P2 问题清单和修改建议，不要直接合并主分支或部署。

# 共用前端与管理员身份鉴权

2026-11-11 本机预览改造。基于 `codex/commercial-admin` 的 `f76e25a46c4d013aa5a235268e96af957d582c07`，统一权限原分支为 `codex/unified-admin`。随后已与新版用户端 `main` 合到本地 `codex/integrate-user-admin`；以下为历史实现记录，实际预览账号标识已移除。当前基线及验证见 [合流记录](INTEGRATION_2026-11-11.md)。

## 本次修改记录（2026-11-11）

- 将 16 个管理入口接入用户端 React 前端，统一登录与会话；管理区使用 `/admin/*`，共用 Flask 后端。
- 管理权限按用户 ID 显式关联，服务端区分所有者、运营管理员和只读管理员，并记录授权及业务操作审计。支持旧独立管理员迁移。
- 运营管理员授权已在隔离环境中验证；公开文档不保留实际账号、昵称和用户 ID。新环境必须由所有者选择自己的用户并显式授权。
- README 记录账号初始化方式、角色与入口；所有者明文密码仅保存在原预览库被忽略的 `backend/private/admin-login.txt`。本机数据库、备份、配置密钥和依赖不随代码提交。
- 授权属于数据库状态，拉取代码不会自动把同名或同邮箱账号变成管理员。其他环境应由所有者核对实际用户后，在管理中心授予权限。
- 已通过统一鉴权 8 项、商业化 11 项、积分 25 项测试，以及 React 构建和 lint 检查（原应用保留已有 React 警告）；已验证统一登录、17 个管理接口与主要页面。

原统一管理分支已提交；新版工作台与管理中心的合流提交为 `1fb7e9c`。用户随后授权推送 `codex/integrate-user-admin` 及修改记录；本次交付分支、修改摘要和验证结果见 [合流与交付记录](INTEGRATION_2026-11-11.md)。

## 使用方式

运行 `app/` React 前端和 `backend/` Flask 后端即可。所有用户在同一网站、同一登录框登录。普通用户使用产品；有管理权限的账号可点击右上角“管理中心”，进入 `/admin/users`，再点击“返回用户端”切回产品。无需重复登录。

管理区沿用五组、16 个入口，保留已接通的查询、审核、配置和商业化能力。旧 Vue `admin/` 不在当前合流仓库中，也不再启动或构建。入口和业务实现位于 `app/src/admin/`，按需加载。

## 权限和账号

- `users` 是唯一登录身份来源。`administrators.user_id` 显式关联用户 ID，唯一索引保证一个用户只有一份管理授权；不按相同邮箱自动授予权限。
- `/api/auth/login`、`/api/auth/register`、`/api/auth/me` 返回 `user.admin`，普通用户为 `null`。注册接口忽略客户端伪造的角色字段。
- 管理请求复用用户令牌。后端每次通过 `current_user()` 验证登录、用户限制状态，再查当前管理授权。前端隐藏入口和路由拦截只是界面行为，服务端拒绝未经授权的请求。
- 未登录或令牌无效返回 401；普通用户访问管理接口返回 403。`owner` 可管理权限及模型配置；`operator` 可处理业务；`viewer` 仅可读。停用授权或降为只读后，旧令牌下一次请求立即按新权限处理。停用管理权限保留普通用户身份，限制用户账号则同时阻止两侧访问。
- `POST /api/admin/administrators` 改为 `{user_id, role}`，角色只允许 `operator`、`viewer`。所有者选择已注册用户授予权限，不为对方设置另一份密码。角色与启用状态可在原记录中编辑。
- 旧 `/api/admin/login` 返回 410，旧管理员专用令牌不再接受。统一登录保留用户令牌原有 30 天有效期，并增加按 IP 的失败尝试限流（5 次 / 10 分钟，当前为进程内存）。
- 管理授权、状态变更、登录及原有业务操作写入审计。所有者不能在界面中停用或限制自己，其他管理员也不能限制所有者。

## 首次初始化 / 旧管理员迁移

先备份数据库，确认 `LIUSHUI_DB_PATH` 指向要修改的数据库。迁移期间停止旧服务。`setup_admin.py` 使用进程环境中的数据库路径，不自动读取 `.env`。全新本地环境在仓库根目录运行 `bash scripts/setup.sh`，后端虚拟环境位于根目录 `.venv/`。

首次使用、还没有任何管理授权时，以下两种方式二选一。为现有用户授予所有者、保留原密码：

```sh
cd /path/to/liushui
.venv/bin/python backend/setup_admin.py --user-id '已核对的用户ID'
```

或者创建一个可在统一入口登录的新本机所有者：

```sh
cd /path/to/liushui
.venv/bin/python backend/setup_admin.py --generate
```

已有旧独立管理员时：

```sh
cd /path/to/liushui
.venv/bin/python backend/setup_admin.py --migrate-legacy
```

该命令为尚未关联用户的管理员建立新的用户账号，沿用旧密码哈希、管理角色、启用状态和审计主体 ID，清空旧管理表中的密码哈希。可重复执行。若发现邮箱与现有用户冲突，整个事务回滚，绝不自动提权。人工核对两条身份记录后，可明确绑定：

```sh
cd /path/to/liushui
.venv/bin/python backend/setup_admin.py --link-legacy-admin-id '旧管理员ID' --user-id '已核对的用户ID'
```

绑定保留目标用户原密码，旧管理员密码不再生效。然后再次运行迁移命令处理余下账号。

原独立预览已迁移 `local-admin@liushui.local`，原预览密码文件仍有效。新增的统一用户按既有初始化规则获得 200 体验积分；当时原 5 个用户、17 条历史账本及余额保持一致。原预览迁移前备份在其 `backend/private/before-unified-login.db`，不应提交 Git。这些文件均未复制到本次合流目录。回退必须配套恢复旧代码和该备份，并先保全迁移后的新增业务数据，不能只回退代码继续写新版数据库。

## 本机启动

```sh
cd /path/to/liushui
bash scripts/dev.sh
```

同一个网站 `http://127.0.0.1:5173/`，管理路径 `http://127.0.0.1:5173/admin/users`，后端默认 `5000`。原独立预览如需保留 5183 / 5055，可分别使用 `APP_PORT`、`LIUSHUI_PORT`、`LIUSHUI_API_TARGET`；不再启动 5184 服务。正式托管 React 构建产物时，服务器需把 `/admin/*` 等前端路径回退到 `index.html`，`/api/*` 交由 Flask，避免刷新管理页面出现 404。

## 验证与剩余范围

```sh
cd /path/to/liushui
.venv/bin/python backend/tests/test_unified_admin.py
.venv/bin/python backend/tests/test_admin_commerce.py
.venv/bin/python backend/tests/test_credits.py
.venv/bin/python backend/tests/test_user_admin_integration.py
npm --prefix app run build
npm --prefix app run lint
```

权限测试覆盖普通用户伪造角色、直接请求管理接口、所有者 / 运营 / 只读、立即降权与撤权、限制账号、旧令牌、迁移冲突与显式身份绑定。合流回归补测用户工作台/进度隔离、免费诊断与付费重写、JD 匹配按后台价格扣费、停用阻止执行。测试使用临时数据库和模拟模型。构建通过；新增管理目录无 lint 警告，原应用仍有已有 React lint 警告。

原独立预览曾在浏览器验证统一入口登录、管理页面、管理员授权表单、积分发放预览、返回用户端与管理入口；测试时取消了授权和积分提交，未发放额外测试积分。随后按用户明确要求在原预览库完成了上文记录的运营管理员授权。当前合流工作区尚未用真实数据或浏览器重新验收。

本次是统一架构。用户对话记录查看、完整失败日志、问题案例管理尚未加入。付费支付、现金退款、创作者结算、模型成本等继续保持未开通状态。列表提供本地搜索和每页 20 条展示，后端部分接口仍未实现服务端分页；账本和审计上限仍为 500 条。当前合流目录未配置模型密钥，AI 执行不可用，原上传文件也未复制。

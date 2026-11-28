# OAuth 接入模式(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:各 provider OAuth 登录的统一三段式命令族(start/complete/cancel)、本地回调服务器、待定状态管理、恢复与取消语义、deep-link 变体;各 provider 特有的注册/密码登录只列差异,不逐行展开。token 落盘见 10/11 篇。

## 0. 结论速览

### 0.1 现在做什么

用户在某个 provider 页点「登录/授权」→ 应用生成一个本地回调地址并打开浏览器授权页 → 授权完成后浏览器回跳本地端口 → 应用拿到 token 交换成账号 → 账号出现在列表。整个过程应用内可取消、可超时、可重启后恢复待定会话。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 命令族统一命名 `{provider}_oauth_login_start / _complete / _cancel`,前端逐 provider 包装 | `src/services/windsurfService.ts:75/80/85`(`windsurf_oauth_login_*`);frontend invoke 全量 grep(`claude_oauth_login_*`、`codebuddy{,_cn}_oauth_login_*`、`codex_oauth_login_*` 等) |
| 2 | 登录会话 = `PendingOAuthState{login_id, state, auth_url, callback_url, port, created_at, expires_at, access_token, callback_error}` 内存互斥锁持有 | `src-tauri/src/modules/windsurf_oauth.rs` · `struct PendingOAuthState` `+0`(行 38);`start_login` `+2~+35`(行 1062) |
| 3 | 回调走本地 HTTP 服务器:`http://127.0.0.1:{port}/windsurf-auth-callback`,tokio spawn 启动 | `src-tauri/src/modules/windsurf_oauth.rs` · `start_login` `+19~+24`(回调 URL 构造与服务 spawn) |
| 4 | `complete_login` 以 250ms 间隔轮询待定状态,直到拿到 token / 超时 / 出错;login_id 不匹配立即报错防串会话 | `src-tauri/src/modules/windsurf_oauth.rs` · `complete_login` `+1~+29`(行 1117) |
| 5 | 已存在未过期会话时 `start_login` 直接复用(日志可见「复用进行中的登录会话」),不重复起服务 | `src-tauri/src/modules/windsurf_oauth.rs` · `start_login` `+2~+15` |
| 6 | 待定状态持久化到 `OAUTH_STATE_FILE`,重启后 `restore_pending_oauth_listener` 恢复监听 | `src-tauri/src/modules/windsurf_oauth.rs` · `const OAUTH_STATE_FILE` `+0`(行 27)、`restore_pending_oauth_listener` `+0`(行 1258) |
| 7 | 手动回调入口:`submit_callback_url(login_id, callback_url)` 允许用户粘贴回跳地址兜底 | `src-tauri/src/modules/windsurf_oauth.rs` · `submit_callback_url` `+0`(行 1171);`windsurfService.ts:93` |
| 8 | zcode 走 `zcode://` deep-link 变体:单实例参数过滤回调 URL,spawn 到 `modules::zcode_oauth::handle_deep_link` | `src-tauri/src/lib.rs` · `handle_zcode_oauth_deep_links` `+0~+16`(行 361) |
| 9 | Windsurf 模块还内置密码登录、本地 auth 状态、token 直接导入、账号级 token 刷新四种旁路 | `src-tauri/src/modules/windsurf_oauth.rs` · `build_payload_from_password` `+0`(行 2116)、`build_payload_from_local_auth_status` `+0`(行 2171)、`build_payload_from_token` `+0`(行 1269)、`refresh_payload_for_account` `+0`(行 2219) |

## 1. 生产视角

### 1.1 参与者与入口

| 参与者 | 做什么 |
|---|---|
| 用户 | 在 provider 页点登录 → 浏览器授权 → 回到应用看到账号 |
| 本地回调服务器 | 接浏览器回跳,校验 state,填回 token |
| provider 授权服务 | 浏览器里完成认证并重定向 |
| Firebase 等 token 交换端 | Windsurf 用 Firebase token 换实际凭证(`build_payload_from_firebase_token`,调用点 `complete_login +27`) |

前置条件:本机有可用端口(`find_available_port` 调用点 `start_login +18`);浏览器可用;网络可达 provider。

### 1.2 生产流程图

```mermaid
sequenceDiagram
    participant U as 用户
    participant FE as 前端
    participant BE as 后端 OAuth 模块
    participant CB as 本地回调服务器
    participant B as 浏览器
    U->>FE: 点「登录」
    FE->>BE: {provider}_oauth_login_start
    BE->>BE: 有未过期会话?复用 : 新建(port+login_id+state)
    BE->>CB: spawn 监听回调端口
    BE-->>FE: 返回授权 URL
    FE->>B: 打开授权页
    B->>CB: 授权后重定向 127.0.0.1:port/callback
    CB->>BE: 校验 state,写入 access_token
    FE->>BE: {provider}_oauth_login_complete(轮询中)
    BE-->>FE: token 交换后的账号 payload
    FE->>U: 账号出现在列表
```

- 前提:端口可用、state 校验通过。
- 分支:超时(「等待授权超时,请重新发起授权」)、回调错误(带回 callback_error)、会话变更(「登录会话已变更,请刷新后重试」)、用户取消。
- 终点:账号 payload 交由账号存储层落盘(10 篇)。

### 1.3 分支与异常表现

| 情形 | 用户看到 | 依据 |
|---|---|---|
| 授权页超时未完成 | 「等待 Windsurf 授权超时,请重新发起授权」 | `complete_login +13~+16` |
| 回调返回错误 | callback_error 内容透出,待定状态清除 | `complete_login +17~+20` |
| 期间又点了一次登录 | 复用同一会话,浏览器再开同 URL | `start_login +2~+15` |
| 换了账号/会话 ID 过期 | 「登录流程已取消,请重新发起授权」 | `complete_login +9` |
| 应用重启后待完成 | 监听恢复,可继续完成 | `restore_pending_oauth_listener` |
| 回调打不开(端口被占等) | 用户可手贴回调 URL 兜底 | `submit_callback_url` |

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 会话状态机 | `src-tauri/src/modules/windsurf_oauth.rs` · `PendingOAuthState` `+0`、`PENDING_OAUTH_STATE`(互斥锁,调用点 `start_login +3`) |
| 会话生命周期 | `start_login` `+0`(行 1062)、`complete_login` `+0`(行 1117)、`cancel_login` `+0`(行 1150) |
| 持久化与恢复 | `OAUTH_STATE_FILE` `+0`(行 27)、`hydrate_pending_login_if_missing`(调用点 `start_login +1`)、`restore_pending_oauth_listener` `+0`(行 1258) |
| 回调服务器 | `start_callback_server`(调用点 `start_login +39~+43`)、`ensure_callback_server_for_state`(调用点 `start_login +6`) |
| deep-link 变体 | `src-tauri/src/lib.rs` · `handle_zcode_oauth_deep_links` `+0`(行 361)→ `modules::zcode_oauth::handle_deep_link` |
| 命令层包装 | `src-tauri/src/commands/`(各 provider 命令文件,命名统一 `{provider}_oauth_login_*`) |
| 前端包装 | `src/services/windsurfService.ts` · 行 75-93;各 provider 同构 service |
| 硬编码端点 | `src-tauri/src/modules/windsurf_oauth.rs` · `WINDSURF_AUTH_BASE_URL` `+0`(行 17)等 8 个 URL 常量、`FIREBASE_API_KEY` `+0`(行 28)、`OAUTH_TIMEOUT_SECONDS` `+0`(行 26) |

### 2.2 真实数据流(自然语言)

点登录后,后端先看内存里有没有未过期的待定会话,有就保证回调服务器在监听并直接把已有 URL 返回——重复点击不会产生第二套端口。新会话则找空闲端口、生成两个随机 token(login_id 给前端轮询用,state 给回调防 CSRF 用),拼出 `http://127.0.0.1:{port}/{provider}-auth-callback` 这样的回调地址,连同过期时间一起存进全局互斥锁保护的待定状态,同时把状态落盘(`OAUTH_STATE_FILE`)以便应用重启后 `hydrate_pending_login_if_missing` 能恢复。前端拿 URL 开浏览器;浏览器授权完成后重定向到本地端口,回调服务器校验 state 一致后把 access_token 写进待定状态。前端此时正在 `complete_login` 里每 250ms 读一次状态:读到 token 就去换真正的账号 payload( Windsurf 是 Firebase token 换凭证),然后清掉待定状态;读到错误或超时就清状态并报错。login_id 全程做会话隔离校验,防止两个登录窗口互相串。

### 2.3 开发实现图

```mermaid
flowchart TD
    A[前端 service<br/>windsurfService.ts:75] -->|invoke start| B[commands windsurf_oauth_login_start]
    B --> C[modules windsurf_oauth.rs<br/>start_login:1062]
    C --> D{PENDING_OAUTH_STATE<br/>有未过期会话?}
    D -->|是| E[复用: ensure_callback_server]
    D -->|否| F[find_available_port<br/>生成 login_id/state<br/>PendingOAuthState 入锁+落盘]
    F --> G[tokio spawn start_callback_server]
    E --> H[返回授权 URL]
    G --> H
    H --> I[浏览器授权]
    I -->|重定向| G
    G -->|state 校验通过| J[access_token 写入状态]
    A -->|invoke complete| K[complete_login:1117<br/>250ms 轮询]
    J --> K
    K --> L[build_payload_from_firebase_token<br/>clear_pending]
    L --> M[账号落盘 10/11 篇]
    X[lib.rs handle_zcode_oauth_deep_links:361] -->|zcode://| Y[zcode_oauth::handle_deep_link]
```

### 2.4 Provider 差异速查

| 维度 | 现象 | 证据 |
|---|---|---|
| 命令命名 | 统一 `{provider}_oauth_login_{start,complete,cancel}` | 前端 invoke 全量 grep(0.2 #1) |
| 特殊流 | codex 有 device auth(`codex_oauth_device_auth_start`)、隐身窗口打开(`codex_oauth_open_incognito_window`)、端口关闭(`close_codex_oauth_port`) | invoke 枚举 |
| 深链回调 | zcode 用 `zcode://` 协议,不走本地 HTTP | `handle_zcode_oauth_deep_links` |
| windsurf_devin | 独立 `src-tauri/src/modules/windsurf_devin_oauth.rs` | `src-tauri/src/modules/` 文件清单 |
| 密码登录旁路 | Windsurf 支持账号密码直接换 payload | `build_payload_from_password` `+0` |

## 3. 证据、缺口与源码索引

- 已回核:`start_login`/`complete_login` 函数体全文(行 1062-1148)、deep-link 处理器(行 361-376)、前端 windsurf service 命令行、invoke 全量枚举。
- `[源码未确认]`:k1ro/claude/codex 各自 OAuth 模块内部差异未逐行读(仅命令面枚举);回调服务器 HTTP 实现细节(`start_callback_server` 函数体)未读。
- `[推断]`:state token 的防 CSRF 用途(命名与常规 OAuth 惯例一致,代码未注释)。
- `[待运行验证]`:实际浏览器回跳、超时表现未实测。
- 源码索引:`src-tauri/src/modules/windsurf_oauth.rs:38:PendingOAuthState;1062:start_login;1117:complete_login;1150:cancel_login;1171:submit_callback_url;1258:restore_pending_oauth_listener;1269:build_payload_from_token;2116:build_payload_from_password;2219:refresh_payload_for_account`;`src-tauri/src/lib.rs:361:handle_zcode_oauth_deep_links`;`src/services/windsurfService.ts:75:windsurf_oauth_login_start`。
- 关联:10(落盘)、30(三件套模式)、31(Windsurf 实例)、20(Codex OAuth)。

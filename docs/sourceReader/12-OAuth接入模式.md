# OAuth 接入模式

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:OAuth 的**统一接入模式**——本地回环回调服务器(双栈绑定/state 校验/手动粘贴兜底)、共享 Google/Antigravity client(authorize→code 交换→刷新)、刷新策略(提前量/invalid_grant 退避/账号代理)、pending 状态与取消语义;provider 分叉只列清单与差异(Codex ChatGPT 流、Kiro 设备流),内部不逐行展开。token 落盘见 10/11 篇。

## 0. 结论速览

### 0.1 这项能力现在能做什么

用户在任何 provider 页面点「登录/授权」,应用会在本机起一个**只活一次的回调服务器**,打开浏览器到授权页;授权完成后浏览器回跳 `http://localhost:{随机端口}/oauth-callback`,应用校验 state、取回 code、换 token、落盘账号——浏览器里看到「✅ 授权成功!」并自动关窗。整个流有 10 分钟总超时、可随时取消;回调失败还能**手动粘贴回调 URL**兜底。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 回调服务器是**单槽**的:全局同时只允许一个 OAuth 流,重复发起返回同一个 auth_url(幂等) | `src-tauri/src/modules/oauth_server.rs` · `OAuthFlowState` `+0`、`ensure_oauth_flow_prepared` `+0`(已有流直接复用) |
| 2 | 监听 **IPv4+IPv6 双栈**后才对外广播 localhost;单栈机器改用显式 IP,防浏览器选到未绑定地址 | 同文件 · `bind_callback_listeners` `+0`、`callback_redirect_uri` `+0`(注释直述) |
| 3 | state 用 uuid v4 生成并全程校验;三档失败文案(缺 code/缺 state/state 不符)各自直出浏览器 | 同文件 · `process_callback_request` `+0` |
| 4 | 授权页超时 **10 分钟**;请求行 5 秒读超时、32KB 上限;页面自带 2 秒自动关窗脚本 | 同文件 · 常量组 `+0`、`oauth_success_html` `+0` |
| 5 | 共享 client 是 Google OAuth(硬编码 client_id/secret),key 只认 `antigravity_enterprise`;UA 伪装成 Antigravity 官方,且「授权路径上不做版本探测与远程发现」 | `crates/cockpit-core/src/modules/oauth.rs` · `Const:CLIENT_ID` `+0` 等、注释 10-12 |
| 6 | 刷新三策略:到期前 **900 秒**提前量;`invalid_grant` 先退避 500ms 复核一次再判死;Codex 支持按账号代理刷新 | 同文件 · `Const:TOKEN_REFRESH_SKEW_SECONDS` `+0`、`refresh_access_token_at` `+0`;`src-tauri/src/modules/codex_oauth.rs` · `refresh_access_token_with_account_proxy` `+0` |
| 7 | 浏览器无 refresh_token 返回时(此前授权过)只告警不失败——靠 refresh 续命 | `crates/cockpit-core/src/modules/oauth.rs` · `exchange_code` `+0`(log_warn「Google 未返回 refresh_token…」) |
| 8 | 事件驱动前端:授权 URL 生成与回调到达各发一个 Tauri 事件 | `src-tauri/src/modules/oauth_server.rs` · `ensure_oauth_flow_prepared` `+0`(emit `oauth-url-generated`/`oauth-callback-received`) |

---

## 1. 生产视角

**小结**:授权是「应用起服务器 → 浏览器走一圈 → 回跳拿 code」的三步;失败模式全在浏览器/对话框可见,不会留下半截账号。

### 1.1 参与者、真实入口与前置条件

**参与者**:用户(浏览器里点授权);应用(起回调服务器、换 token);授权服务器(Google 或 provider 各自的)。

**真实入口**:各 provider 账号页的「登录/授权」按钮;部分页面预生成授权 URL(`prepare_oauth_url`);回调失败时可手动粘贴回调地址。

**前置条件**:

| 条件 | 不满足时 |
|---|---|
| 本机回环端口可绑定(双栈至少一栈) | 授权发起失败并提示 |
| 浏览器可达授权页 | 10 分钟超时后流程作废,需重新发起 |
| 全局无进行中的授权流 | 重复点「授权」返回同一个授权页(不会开两个) |
| (刷新场景)refresh_token 有效 | invalid_grant 复核后判死,需要重新授权 |

### 1.2 生产主流程图

```mermaid
flowchart TD
    U[用户点「登录/授权」] --> P{已有进行中的流?}
    P -->|是| SAME[返回同一授权页,不开新流]
    P -->|否| BIND[双栈绑定回环端口<br/>生成 uuid state+授权 URL]
    BIND --> EV1[事件: 授权 URL 已生成]
    EV1 --> BROWSER[浏览器打开授权页]
    BROWSER --> CB{浏览器回跳<br/>/oauth-callback}
    CB -->|state 不符/缺参| FAILPAGE[浏览器显示 ❌ 失败原因<br/>应用侧等待或超时]
    CB -->|校验通过| OKPAGE[浏览器显示 ✅ 授权成功<br/>2 秒自动关窗]
    OKPAGE --> EX[应用拿 code 换 token]
    EX -->|Google 未给 refresh_token| WARN[告警: 之前授权过,靠刷新续命]
    EX --> SAVE[凭据落盘(11 篇管线)]
    FAILPAGE --> MANUAL[兜底: 手动粘贴回调 URL]
    MANUAL --> EX
    SAVE --> LIST[账号出现在列表]
```

- **前提**:回环端口可绑;浏览器可用。
- **分支**:state 校验三档失败;手动粘贴兜底;取消路径随时可走。
- **终点**:token 落盘或流作废(超时/取消),不留半截状态。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出与接收方 | 失败时 |
|---|---|---|---|---|
| 发起授权 | 用户点击 | 绑定双栈→生成 state+URL→发事件 | 授权 URL 给前端(开浏览器) | 绑定失败提示 |
| 浏览器授权 | 用户登录+同意 | 授权服务器回跳回调地址 | code+state 到回调服务器 | 用户放弃→10 分钟超时 |
| 回调校验 | HTTP 请求 | path/state 校验→返回成功/失败页 | code 经内部通道交回应用 | 三档失败文案直出浏览器 |
| token 交换 | code | POST token 端点(15s 客户端) | access/refresh token | 失败带状态码与 body 长度 |
| 落盘 | TokenResponse | 走 11 篇加密管线 | 账号文件 | 复用 10 篇失败语义 |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到 | 底层行为 |
|---|---|---|
| 重复点授权 | 同一个授权页,不新建流 | 单槽幂等复用 |
| 授权页停留超 10 分钟 | 应用侧流程超时作废 | `OAUTH_FLOW_WAIT_TIMEOUT` |
| 浏览器回跳被拦截/复制失败 | 可手动粘贴回调地址 | `parse_manual_callback_url` 兜底 |
| 之前授权过(Google 不再发 refresh_token) | 授权仍成功,列表出账号 | exchange_code 告警不失败 |
| refresh 时上游偶发 invalid_grant | 第一次先静默复核(0.5 秒),仍失败才报错 | 退避重试一次 |
| 用户点取消 | 流作废,可立即重新发起 | cancel 通道使 accept 循环退出 |

**边界与非目标**:回环服务器只服务 `/oauth-callback` 一个路径(其余 404);不做系统浏览器代理配置;provider 特有的设备码流(Kiro)、ChatGPT 流(Codex)属于各自篇目;本篇不覆盖 token 刷新调度(20/22 篇)。

### 1.5 一次真实操作示例

**主例:Antigravity 账号授权**

1. 用户在 Antigravity 账号页点「登录」→ 应用绑定回环端口(设双栈都成功,回调地址用 `http://localhost:{port}/oauth-callback`),生成 uuid state,拼出 Google 授权 URL(含 openid/cloud-platform/aicode scope),前端收到「授权 URL 已生成」事件并打开浏览器。
2. 用户在浏览器登录并同意 → 浏览器回跳;回调服务器校验 path 与 state,返回「✅ 授权成功!」页面,2 秒后自动关闭。
3. 应用经内部通道拿到 code → POST Google token 端点换 access/refresh token(15 秒超时);Google 本次未返回 refresh_token → 日志告警「可能之前已授权过此应用」,流程继续。
4. 凭据走加密管线落盘 → 账号出现在列表;此后每次使用前按 15 分钟提前量决定是否静默刷新。

**失败对照**:用户在浏览器里改了回调 URL 的 state 参数 → 浏览器显示「❌ 授权失败: 授权状态校验失败,请返回应用重新发起授权」;应用侧 accept 循环把该次回调判死,等待下一次回跳或 10 分钟超时——账号不落盘,无半截数据。

---

## 2. 开发视角

**小结**:三块拼图——oauth_server 模块(回环+state+事件)、oauth.rs 模块(core/GUI 平行的 Google client,全路径见下表)、provider 分叉;刷新侧三个变体函数共用同一 client 配置。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 回环服务器 | `src-tauri/src/modules/oauth_server.rs` · `struct OAuthFlowState` `+0`、`ensure_oauth_flow_prepared` `+0`、`process_callback_request` `+0`、`bind_callback_listeners` `+0`、`callback_redirect_uri` `+0`、`parse_manual_callback_url` `+0`、`cancel_oauth_flow` `+0`、`prepare_oauth_url` `+0` | 单槽+双栈+内置响应页 |
| 共享 client(core) | `crates/cockpit-core/src/modules/oauth.rs` · `Const:CLIENT_ID` `+0`、`Const:TOKEN_REFRESH_SKEW_SECONDS` `+0`、`get_auth_url` `+0`、`exchange_code` `+0`、`refresh_access_token_at` `+0`、`get_user_info` `+0`、`ensure_fresh_token` `+0` | Google/Antigravity |
| 共享 client(GUI) | `src-tauri/src/modules/oauth.rs` · `AICODE_SCOPE` `+0`、`scope_lacks_aicode` `+0` | GUI 侧 scope 检查 |
| Codex 分叉 | `src-tauri/src/modules/codex_oauth.rs` · `refresh_access_token` `+0`(1699)、`refresh_access_token_with_fallback` `+0`(1735)、`refresh_access_token_with_account_proxy` `+0`(1742)、`exchange_code_for_token_internal` `+0`(1304) | ChatGPT 流;内部未逐行读 |
| Kiro 设备流 | `src-tauri/src/modules/kiro_oauth.rs` · `start_login` `+0`(2570) | 设备码模式(有 `kiro_oauth_device_tests.rs`);内部未逐行读 |
| pending 状态 | `src-tauri/src/modules/oauth_pending_state.rs` | 内部未读 `[源码未确认]`;pending 落盘语义经 `Account.pending_oauth`(10 篇)与待授权行(03 篇)侧面证实 |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 | 失败 |
|---|---|---|---|---|---|
| O1 | provider 登录命令(调用点) | 异步 | `prepare_oauth_url` `+0` → `ensure_oauth_flow_prepared` `+0` | 已有流→复用 auth_url(`+2~+6`);否则绑定+生成 | 绑定失败 |
| O2 | `ensure_oauth_flow_prepared` `+10~+13` | 生成 | `crates/cockpit-core/src/modules/oauth.rs` · `get_auth_url` `+0` | redirect_uri+uuid state 拼授权 URL | client key 不符「未知 OAuth client」 |
| O3 | 同上 `+17~+36` | 监听 | tokio spawn + `select!`(v4 accept/v6 accept/cancel) | 每连接进 `process_callback_request`;拿 code 后 emit 事件+oneshot | cancel→退出 |
| O4 | `process_callback_request` `+53~+73` | 校验 | `extract_code_from_callback_url`(调用点) | path 必须 `/oauth-callback`;state 三档校验 | 失败页直出浏览器 |
| O5 | 前端(事件) | invoke | `crates/cockpit-core/src/modules/oauth.rs` · `exchange_code` `+0` | 15s 客户端 POST token 端点;成功打 oauth_client_key | 失败带状态码+body_len |
| O6 | 刷新路径(调用点) | 异步 | `refresh_access_token_at` `+0` | invalid_grant 退避 500ms 复核一次(`+43~+46`);有界重试 | 「刷新失败: …」 |
| O7 | Codex 刷新(调用点) | 异步 | `src-tauri/src/modules/codex_oauth.rs` · `refresh_access_token_with_account_proxy` `+0` | 按账号代理走刷新(出口与代理联动,21 篇) | fallback 链(`refresh_access_token_with_fallback` `+0`) |
| O8 | token 使用前 | 同步 | `ensure_fresh_token` `+0` | 900 秒提前量判定,必要时刷新 | 刷新失败上抛 |

### 2.3 字段、转换、状态、持久化

| 数据 | 结构 | 锚点 | 去向 |
|---|---|---|---|
| TokenResponse | access_token/expires_in/token_type/refresh_token/id_token/scope/oauth_client_key | `crates/cockpit-core/src/modules/oauth.rs` 14-30 | 账号凭据(11 篇加密落盘) |
| UserInfo | id/email/name/given_name/family_name/picture | 同文件 32-41 | 账号身份字段(10 篇身份键) |
| 流状态 | auth_url/redirect_uri/expected_state/cancel/code 通道 | `OAuthFlowState` `+0` | 内存单槽;超时/取消后清空 |
| scope | `AICODE_SCOPE`;桌面端判断缺失则要求重授权 | GUI `AICODE_SCOPE` `+0` | 重授权判定 |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 单槽授权流** —— 全局 `OnceLock<Mutex<Option<OAuthFlowState>>>`,发起时已有流就返回同一 auth_url。**为什么**:OAuth 的 state/端口是一对的,两个并发流会互相吃掉对方的回调;单槽把问题变成「排队」而不是「竞态」。**不这样会怎样**:双流并发时 A 的浏览器回跳可能命中 B 的 state,报「授权状态校验失败」。**失效条件**:无——设计就是串行。**影响面**:所有 provider 的登录入口;若未来要并行授权多 provider,需先改成多槽按 provider 分键。

**M2 双栈绑定后再广播 localhost** —— 注释直述:「Listen on both loopback families before advertising localhost. A single-family machine gets an explicit IP so the browser cannot choose an unbound address.」`callback_redirect_uri` 按 (v4,v6) 组合选 `localhost`/`127.0.0.1`/`[::1]`。**为什么**:`localhost` 在部分系统先解析成 IPv6;若只绑了 v4 而广播 localhost,浏览器可能连到未监听的 `[::1]` 直接失败。**不这样会怎样**:特定 Windows/macOS 网栈配置下授权随机失败,极难复现。**影响面**:任何改回调地址生成的改动都要保住这条规则。

**M3 state 全程校验+失败文案直出浏览器** —— uuid v4 state 拼进授权 URL,回调时逐参校验,三种失败各有专属页面文案。**为什么**:state 是 CSRF 防线;同时回调页是用户唯一能看到的错误面,文案必须自解释(「请返回应用重新发起授权」)。**不这样会怎样**:泛化 400 会让用户以为应用坏了,实际只是刷新一次。**影响面**:回调路径、手动粘贴兜底的解析规则必须同源。

**M4 invalid_grant 先复核再判死** —— 首次 invalid_grant 退避 500ms 重试一次(`refresh_access_token_at` 注释「短暂退避后再次确认」),仍失败才报错;重试次数有界(函数尾部 `unreachable!` 兜底)。**为什么**:部分上游在令牌轮换瞬间会抖出 invalid_grant,立即判死会触发不必要的重新授权。**不这样会怎样**:每次抖动都把用户打到重新登录。**影响面**:刷新调度(20/22 篇)的失败分类;此重试仅一次,不会放大故障。

**M5 授权路径「不做探测」** —— UA 固定为 Antigravity 官方形态,注释禁止「version probes or remote discovery on the authorization path」。**为什么**:授权 URL 的参数面是上游兼容契约;探测/发现请求可能触发风控或拿到不稳定端点。**影响面**:任何想在授权前「自动发现端点」的改动都被此规则禁止。

**M6 无 refresh_token 不是失败** —— `exchange_code` 在 Google 未返回 refresh_token 时告警继续(注释:可能之前已授权过此应用)。**为什么**:Google 对重复授权应用默认不再发 refresh_token;此时 access_token 短命,靠 900 秒提前量刷新续命。**失效条件**:若上游连刷新也返回 invalid_grant,账号进入需重授权态——与 M4 的复核衔接。**影响面**:账号列表的「需要重新授权」标记、10 篇 undisable 语义。

### 2.5 开发实现图

```mermaid
sequenceDiagram
    participant FE as 前端(provider 页)
    participant SRV as oauth_server(单槽)
    participant CLI as oauth.rs 共享 client
    participant GS as 授权服务器(Google)
    participant B as 浏览器
    FE->>SRV: prepare_oauth_url
    SRV->>SRV: 双栈绑定+uuid state(幂等复用)
    SRV-->>FE: 事件 oauth-url-generated(auth_url)
    FE->>B: 打开浏览器
    B->>GS: 登录+同意
    GS->>SRV: 回跳 /oauth-callback?code&state
    SRV->>SRV: 校验 state(三档失败各有文案)
    SRV-->>FE: 事件 oauth-callback-received
    SRV->>CLI: code(内部通道)
    CLI->>GS: exchange_code(15s)
    GS-->>CLI: TokenResponse(可能无 refresh_token→告警继续)
    CLI->>CLI: 落盘走 11 篇加密管线
```

- **前提**:单槽空闲;回环可绑。
- **分支**:state 失败/超时/取消;手动粘贴兜底绕过浏览器回跳。
- **终点**:TokenResponse 落盘,或流作废无残留。

### 2.6 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| 回调路径/端口策略 | M2 双栈规则、provider 注册的重定向 URI 白名单、手动粘贴解析 |
| `TokenResponse` 字段 | 10 篇账号模型、11 篇加密、20 篇刷新调度 |
| 单槽机制 | 多 provider 并行授权需求出现时先改设计(见 M1 影响面) |
| 刷新失败分类 | 22 篇唤醒调度的退避、账号「需重授权」展示 |
| provider 新增 | 走 Codex/Kiro 既有分叉样板;共享 client 仅限 Google/Antigravity |

**本篇未覆盖**:`src-tauri/src/modules/codex_oauth.rs` 2269 行内部(ChatGPT 流细节,20 篇展开);`src-tauri/src/modules/kiro_oauth.rs` 设备流内部(32 篇展开);`src-tauri/src/modules/oauth_pending_state.rs` 内部与 GUI/CLI 两份 oauth.rs(共享 client)的差异清单;`parse_manual_callback_url` 函数体 `[源码未确认]`。

---

## 3. 证据、缺口与源码索引

- **已回核**:`src-tauri/src/modules/oauth_server.rs` 7-63、182-307、318-392;`crates/cockpit-core/src/modules/oauth.rs` 1-58、60-114、116-235、237-267;GUI `src-tauri/src/modules/oauth.rs` 常量与结构(3-13、15-30、70-122)。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`src-tauri/src/modules/oauth_server.rs:10:OAuthFlowState;20:OAUTH_CALLBACK_PATH常量组;182:process_callback_request;271:callback_redirect_uri;281:bind_callback_listeners;318:ensure_oauth_flow_prepared;377:prepare_oauth_url;381:cancel_oauth_flow`;`crates/cockpit-core/src/modules/oauth.rs:3:CLIENT_ID;9:TOKEN_REFRESH_SKEW_SECONDS;84:get_auth_url;117:exchange_code;184:refresh_access_token_at;238:get_user_info;260:ensure_fresh_token`;`src-tauri/src/modules/oauth.rs:10:AICODE_SCOPE`;`src-tauri/src/modules/codex_oauth.rs:1699:refresh_access_token;1742:refresh_access_token_with_account_proxy`;`src-tauri/src/modules/kiro_oauth.rs:2570:start_login`。
- **关联**:10(凭据落盘)、11(加密)、20(Codex ChatGPT 流)、32(Kiro 设备流)、22(刷新调度)。

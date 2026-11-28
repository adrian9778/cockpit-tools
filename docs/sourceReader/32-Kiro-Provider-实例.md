# Kiro Provider 实例

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:Kiro 三件套的差异面——**IDC 设备授权流**、core 侧重凭据逻辑(GUI/CLI 共用)、运行时用量增强;模式共性在 30 篇。**不覆盖**:存储管线(10/11)、设备授权协议细节逐行(`kiro_oauth_device_tests.rs` 为行为锚,内部未展开)。

## 0. 结论速览

### 0.1 Kiro 接入的独特之处

Kiro 是「**设备授权流+core 重逻辑**」的样板:认证走 AWS IDC 的设备授权(register client → device authorization → 轮询换 token),OAuth 件保留标准五件面;但凭据主体逻辑(2657 行)放在 **core**——CLI 也能用。运行时侧独有「用量增强」:payload 可被 runtime usage 补充与按账号刷新。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | OAuth 五件与 Windsurf 完全同构:`start_login`(2570)/`complete_login`(2816)/`cancel_login`(2894)/`submit_callback_url`(2898)/`restore_pending_oauth_listener`(2994)/`build_payload_from_token`(3005)/`build_payload_from_local_files`(1617) | `src-tauri/src/modules/kiro_oauth.rs`(3333 行) |
| 2 | IDC 设备授权双响应模型:`KiroIdcClientRegistrationResponse`(76)→`KiroIdcDeviceAuthorizationResponse`(91)——先注册客户端再发起设备码 | 同文件 |
| 3 | 凭据逻辑住 core:`crates/cockpit-core/src/modules/kiro_oauth.rs`(2657 行)——GUI/CLI 共用,与 Windsurf(逻辑在 GUI)相反 | 双文件规模对照 |
| 4 | 运行时用量增强独有:`enrich_payload_with_runtime_usage`(2039)/`refresh_payload_for_account`(2338)——payload 不是静态快照,可被运行数据丰富 | 同文件 |
| 5 | 本地文件收编:`build_payload_from_local_files` `+0`(1617)——与 Windsurf 的 local_auth_status 同型捷径 | 同文件 |
| 6 | 命令族 kiro:: 16(14 篇);设备流行为锚:`kiro_oauth_device_tests.rs` | 注册面+测试文件 |

---

## 1. 生产视角

### 1.1 场景与承诺

| 场景 | 路径 | 用户可见 |
|---|---|---|
| 登录 | 设备授权:注册客户端→设备码→用户在浏览器确认→轮询换 token | 屏幕显示设备码+确认链接 |
| 本机收编 | `build_payload_from_local_files` | 已登录机器免授权 |
| 用量展示 | `enrich_payload_with_runtime_usage` | payload 带运行用量 |

### 1.2 生产流程图(设备授权流)

```mermaid
flowchart TD
    U[用户点登录] --> REG[注册 IDC 客户端<br/>KiroIdcClientRegistrationResponse]
    REG --> DEV[发起设备授权<br/>device_code+user_code]
    DEV --> SHOW[界面显示设备码+确认 URL]
    SHOW --> POLL[应用轮询令牌端点<br/>complete_login]
    POLL -->|用户已在浏览器确认| TOK[换取 KiroOAuthCompletePayload]
    POLL -->|未确认| WAIT[继续轮询/可取消 cancel_login]
    TOK --> UPS[upsert 入库(30 篇管线)]
    UPS --> ENR[运行时用量增强]
    ENR --> OK[账号列表可见]
```

- **前提**:IDC 端点可达;用户能完成浏览器确认。
- **分支**:确认/超时/取消。
- **终点**:凭据入库;用量增强异步。

### 1.3 一次真实操作示例

**主例:设备授权登录**

1. 点登录 → 应用先注册 IDC 客户端 → 发起设备授权,拿到 device_code/user_code。
2. 界面显示用户码与确认 URL;用户在浏览器(可能另一台机器)输入确认。
3. `complete_login` 轮询命中 → 换出完整 payload;失败超时按取消处理,可重试。
4. 入库后 `enrich_payload_with_runtime_usage` 补运行用量;账号卡片显示。

**失败对照**:用户迟迟不确认 → 轮询超时;会话可 `cancel_login` 或由 pending 监听恢复(`restore_pending_oauth_listener`,应用重启后接续)。

---

## 2. 开发视角

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| OAuth 件(GUI) | `src-tauri/src/modules/kiro_oauth.rs` · `start_login` `+0`(2570)、`complete_login` `+0`(2816)、`build_payload_from_local_files` `+0`(1617)、`enrich_payload_with_runtime_usage` `+0`(2039)、`refresh_payload_for_account` `+0`(2338) | 五件+增强 |
| 凭据主体(core) | `crates/cockpit-core/src/modules/kiro_oauth.rs`(2657 行) | CLI 共用;内部未逐行读 |
| IDC 类型 | 同 GUI 文件 · `KiroIdcClientRegistrationResponse` `+0`(76)、`KiroIdcDeviceAuthorizationResponse` `+0`(91) | 两步授权模型 |
| 行为锚 | `kiro_oauth_device_tests.rs` | 设备流回归 |
| 命令族 | kiro:: 16(14 篇) | — |

### 2.2 核心机制与 why(差异点)

**M1 逻辑住 core 而非 GUI** —— 与 Windsurf 相反。**为什么**:Kiro 的凭据刷新/增强逻辑 CLI 也需要;GUI-only 会让 cockpit-cli 的 kiro 能力残缺。**失效条件**:core 版不能引用 GUI 专属设施(回环服务器等)。**影响面**:改 kiro 凭据逻辑要同时看 CLI 行为。

**M2 payload 可被运行时丰富** —— enrich/refresh 两函数。**为什么**:设备授权拿到的初始 payload 不含用量;运行数据是 Cockpit 侧观测,按账号回填比重新授权轻。**影响面**:payload 结构演进必须保持 serde 兼容(旧快照)。

### 2.3 后续引用与修改联动清单

| 改动 | 同步检查 |
|---|---|
| IDC 端点/字段 | 两响应模型+设备测试 |
| payload 结构 | enrich/refresh 兼容;34 篇矩阵 |
| core 逻辑 | CLI 侧行为 |

**本篇未覆盖**:core kiro_oauth 2657 行内部、设备授权轮询参数(`[源码未确认]`);实例件(Kiro 桌面 App 凭据格式,未深读)。

---

## 3. 证据、缺口与源码索引

- **已回核**:GUI kiro_oauth 七符号行号;双文件规模;IDC 两类型。
- **`[源码未确认]`**:见 2.3。
- **源码索引**:`src-tauri/src/modules/kiro_oauth.rs:76:KiroIdcClientRegistrationResponse;91:KiroIdcDeviceAuthorizationResponse;1617:build_payload_from_local_files;2039:enrich_payload_with_runtime_usage;2338:refresh_payload_for_account;2570:start_login;2816:complete_login;2894:cancel_login;2898:submit_callback_url;2994:restore_pending_oauth_listener;3005:build_payload_from_token`;`crates/cockpit-core/src/modules/kiro_oauth.rs`(2657 行)。
- **关联**:30(模式)、31(Windsurf 对照)、12(回环——设备流不用回环)、34(矩阵)。

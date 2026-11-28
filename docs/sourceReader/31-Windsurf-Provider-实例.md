# Windsurf Provider 实例

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:Windsurf 三件套的差异面——OAuth 件(含密码登录与本地状态两条备选 payload 路径)、实例件(Chromium 式凭据存储三平台加解密)、账号件(core/GUI 双版);模式共性全部在 30 篇,本篇只讲「Windsurf 与众不同在哪」。**不覆盖**:存储管线(10/11)、回环服务器(12)、Devin OAuth 变体(windsurf_devin_oauth.rs 仅登记)。

## 0. 结论速览

### 0.1 Windsurf 接入的独特之处

Windsurf 是「Electron 形态工具」的样板:凭据不在自家服务器,而在**本地 Chromium 式存储**里——所以实例件的重活是三平台加解密;认证走 GitHub OAuth 但凭据主体是 `windsurf_api_key`(带 `sk-ws-` 特征前缀兜底);OAuth 件除标准五件外还有**密码登录**与**本地 auth_status 收编**两条 payload 路径——「官方 CLI 已登录过的机器可以不重新授权」。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | OAuth 件标准五件齐全:`start_login`(1062)/`complete_login`(1117)/`cancel_login`(1150)/`submit_callback_url`(1171)/`restore_pending_oauth_listener`(1258)——与 Kiro 完全同构 | `src-tauri/src/modules/windsurf_oauth.rs`(2445 行) |
| 2 | 两条备选 payload 路径:密码登录(`build_payload_from_password` `+0` 2116)与本地 auth_status(`build_payload_from_local_auth_status` `+0` 2171)——已登录机器免重新授权 | 同文件 |
| 3 | API key 三源兜底:显式 `windsurf_api_key` → `auth_status_raw` JSON(`apiKey/api_key`)→ `github_access_token` 的 `sk-ws-` 前缀 | windsurf_instance.rs · `resolve_account_api_key` `+0`(98-110) |
| 4 | 凭据存储三平台:macOS Keychain Safe Storage(PBKDF2-SHA1 1003 轮→AES-CBC v10)/Windows DPAPI 派生 key→AES-GCM v10/Linux secret-tool→PBKDF2(v10/v11 双格式) | 同文件 · `encrypt_secret_payload` `+0`(362,分支 372-409) |
| 5 | 身份标签四级兜底:github_name→auth_status.name→email→login→`windsurf_user` 字面量 | 同文件 · `resolve_account_label` `+0`(118-125) |
| 6 | API server 默认地址常量兜底(`WINDSURF_DEFAULT_API_SERVER_URL`) | 同文件 · `resolve_account_api_server_url` `+0`(112-116) |
| 7 | GUI 账号件比 core 版多运行态三件:switch_time 保留写/轮换惰性重写/加锁删除 | `src-tauri/src/modules/windsurf_account.rs` 60-71、84、115(30 篇 M2) |
| 8 | state.vscdb 候选扫描:`windsurf_state_db_candidates`——实例件直接面对 VSCode 系存储 | 同模块(符号已证) |

---

## 1. 生产视角

**小结**:Windsurf 用户的三个典型场景——重新登录、收编已登录机器、多账号切换——各自走的路径与失败形态如下。

### 1.1 三场景对照

| 场景 | 路径 | 失败表现 |
|---|---|---|
| 首次登录 | GitHub OAuth 五件流(12 篇回环) | 回调失败/超时按 12 篇 |
| 机器已登录过,免授权收编 | `build_payload_from_local_auth_status` → 直接建号 | 本地存储读不出→回退标准登录 |
| 密码登录 | `build_payload_from_password` | 凭据错误该路失败 |
| 多账号切换 | 实例件三平台加解密写回 | 目标 App 未初始化→提示先启动 |

### 1.2 生产流程图(实例切换的凭据写回)

```mermaid
flowchart TD
    U[用户切换到 Windsurf 账号 B] --> R[读 B 的凭据<br/>api key 三源兜底]
    R --> P{平台}
    P -->|macOS| M[Keychain 取 Safe Storage<br/>PBKDF2 1003 轮→CBC v10]
    P -->|Windows| W[Local State DPAPI 取 key<br/>AES-GCM v10]
    P -->|Linux| L[secret-tool 取密钥<br/>v10/v11 双格式]
    M & W & L --> E[用目标 App 认识的格式写回]
    E --> LAUNCH[启动/重启 Windsurf 实例]
    LAUNCH --> OK[App 内即为账号 B]
```

- **前提**:目标 App 至少初始化过一次(有本地存储与密钥)。
- **分支**:平台三态;v10/v11。
- **终点**:App 自身凭据=B。

### 1.3 一次真实操作示例

**主例:免授权收编已登录机器**

1. 机器上 Windsurf 已登录账号 A;用户在 Cockpit 点「从本机导入」。
2. OAuth 件走 `build_payload_from_local_auth_status`:读本地 auth_status → 组装 payload(github_login/email + windsurf_api_key)。
3. `resolve_account_api_key` 三源兜底解析出 key → 账号入库(kind=`windsurf` 加密)。
4. 实例切换:三平台解密管线把 A 写进目标 App;用户在 Windsurf 内看到的就是 A。

**失败对照**:Linux 上 secret-tool 不可用(无桌面钥匙串) → v10/v11 密钥都取不到 → 实例件报「无法读取 Linux Secret Service 密钥」;账号导入不受影响,只有实例写回失败。

---

## 2. 开发视角

**小结**:差异面集中在 instance 件的平台分支;账号/OAuth 件与 30 篇模式完全同构。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| OAuth 件 | `src-tauri/src/modules/windsurf_oauth.rs`(2445 行) · `start_login` `+0`(1062)、`complete_login` `+0`(1117)、`build_payload_from_password` `+0`(2116)、`build_payload_from_local_auth_status` `+0`(2171)、`restore_pending_oauth_listener` `+0`(1258) | 标准五件+两备选 |
| 账号件(core) | `crates/cockpit-core/src/modules/windsurf_account.rs` · `upsert_account_record` `+0`(157) | 纯存储 |
| 账号件(GUI) | `src-tauri/src/modules/windsurf_account.rs` · `upsert_account_record` `+0`(195)、轮换重写调用点(63) | 运行态三件 |
| 实例件 | `crates/cockpit-core/src/modules/windsurf_instance.rs` · `resolve_account_api_key` `+0`(98)、`encrypt_secret_payload` `+0`(362)、`get_windows_encryption_key` `+0`(220)、`resolve_account_label` `+0`(118) | Chromium 加密 |
| Devin 变体 | windsurf_devin_oauth.rs | 登记,未深读 `[源码未确认]` |
| 命令族 | windsurf:: 18 命令(14 篇;注册于 `src-tauri/src/lib.rs`) | 注册行见 14 篇命令族计数 |

### 2.2 核心机制与 why(差异点)

**M1 「免授权收编」是 Electron 类工具的专属捷径** —— auth_status 路径。**为什么**:Windsurf 本地已有登录态时重新走 GitHub OAuth 是纯摩擦;本地状态就是权威(30 篇 M4 同源原则)。**失效条件**:本地存储加密格式升级(v11)读不出→回退标准登录,不阻塞。**影响面**:类似 Electron 工具(如 Cursor)接入时复制该路径。

**M2 v10/v11 双格式预判** —— Linux 分支按 `get_linux_v11_key()` 有无选择前缀。**为什么**:Chromium 系加密在向 v11 迁移;写入要匹配目标 App 当前读的格式,否则 App 解不开。**影响面**:目标 App 完成迁移后旧 v10 分支退役。

### 2.3 后续引用与修改联动清单

| 改动 | 同步检查 |
|---|---|
| payload 字段 | normalize_login 优先级;34 篇矩阵 |
| 平台加密 | v10/v11;目标 App 版本跟踪 |
| OAuth 五件签名 | 30 篇模式面(与 Kiro 同构) |

**本篇未覆盖**:windsurf_oauth.rs 其余 2200 行(刷新/状态轮询细节)、windsurf_devin_oauth.rs、state.vscdb 扫描细节 `[源码未确认]`;配额刷新联动(20 篇模式)。

---

## 3. 证据、缺口与源码索引

- **已回核**:windsurf_oauth 六符号行号(全路径见上表);windsurf_instance 五符号(30 篇已核);账号件双版对照段。
- **`[源码未确认]`**:见 2.3。
- **源码索引**:`src-tauri/src/modules/windsurf_oauth.rs:1062:start_login;1117:complete_login;1150:cancel_login;1171:submit_callback_url;1258:restore_pending_oauth_listener;2116:build_payload_from_password;2171:build_payload_from_local_auth_status`;实例/账号件见 30 篇索引。
- **关联**:30(模式)、12(回环)、10/11(存储)、32(Kiro 对照)、34(矩阵)。

# Provider 矩阵与差异一览(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:16 个账号 provider 的三件套存在性矩阵、认证方式差异、特殊模块索引;每家内部见 30-33 与对应深潜篇。矩阵由逐 provider 文件枚举生成,不是文档推断。

## 0. 结论速览

| # | 结论 | 证据 |
|---|---|---|
| 1 | 16 个 provider 全部有 `{provider}_account.rs`;除 workbuddy_ai 外全部有 `{provider}_instance.rs`;OAuth 模块除 claude、qoder 外全部有 | 逐 provider 文件枚举(2026-11-28,见 2.1 矩阵) |
| 2 | claude 用桌面认证套件(desktop_auth/profile/plan/restore + gateway)替代标准 oauth 模块 | `src-tauri/src/modules/claude_account.rs` 门面(33 篇) |
| 3 | qoder 命令面只有 `qoder_oauth_login_{cancel,complete}` 无 start,配套 `qoder_open_client` —— 登录由客户端拉起而非浏览器授权 | 前端 invoke 枚举;`src-tauri/src/modules/qoder_native.rs`、`qoder_cn_clients.rs` 存在 |
| 4 | zcode 用 `zcode://` deep-link 回调(不走本地 HTTP 回调服务器) | `src-tauri/src/lib.rs:361`(12 篇) |
| 5 | 地区变体独立成套:codebuddy_cn(三件全)、qoder_cn(命令面 + `qoder_cn_clients.rs`) | 文件枚举 |
| 6 | 借用通道:codex 可经 grok/workbuddy/zcode 的 provider 通道出流量;t3code 以 `t3code_qoder_provider.rs` 挂在 qoder 侧 | `src-tauri/src/modules/codex_account.rs` include 列表;`src-tauri/src/modules/t3code_qoder_provider.rs` |
| 7 | ChatGPT 套餐授权独立:`src-tauri/src/modules/chatgpt_plan.rs`(+ oauth/authorization lifecycle/background 测试),服务 Codex 的 plan 形态 | modules/ 清单(`chatgpt_plan*`) |
| 8 | antigravity(本应用同名体系)不走 provider 三件套,用 core 通用 `Account`/`add_account` | 02 篇 `src/services/accountService.ts` |

## 1. 生产视角:矩阵怎么读

用户侧边栏看到的每个工具页,对应矩阵一行。认证列决定「登录按钮」的行为(浏览器授权/设备码/桌面 App/客户端拉起);实例列决定有没有「实例页」;变体列提示同一家可能有国区/国际两套账号。

### 1.1 生产流程图(按矩阵路由)

```mermaid
flowchart LR
    U[用户进入某 provider 页] --> M{查矩阵行}
    M -->|标准三件套| S[浏览器 OAuth 回调<br/>12 篇三段式]
    M -->|claude| C[桌面认证套件双轨<br/>33 篇]
    M -->|kiro| K[AWS 设备授权<br/>32 篇]
    M -->|qoder| Q[客户端拉起<br/>open_client]
    M -->|zcode| Z[zcode:// 深链回调]
    S --> ACC[账号入库 10 篇]
    C --> ACC
    K --> ACC
    Q --> ACC
    Z --> ACC
    ACC --> I{有 instance 模块?}
    I -->|是除 workbuddy_ai| IP[实例页可配置启动]
    I -->|workbuddy_ai| NO[无实例页]
```

- 前提:provider 行与矩阵一致(以文件存在性为准,非文档记忆)。
- 分支:六类认证路径;实例有无两态。
- 终点:账号入库;实例按矩阵路由。

## 2. 开发视角

### 2.1 三件套存在性矩阵(文件枚举,1=有)

| provider | account | instance | oauth(标准模块) | 认证方式(代码证据) | 备注 |
|---|---|---|---|---|---|
| codex | 1 | 1 | 1 | OAuth + API Key 双形态(20/25 篇) | 最大子系统;device auth 命令存在 |
| claude | 1 | 1 | 0 | 桌面认证套件 + 标准 OAuth 入口在 desktop_auth 内(33 篇) | desktop_* 五分片 + gateway |
| windsurf | 1 | 1 | 1 | 浏览器回调 + Firebase 换凭证(12/31 篇) | windsurf_devin_oauth 变体 |
| kiro | 1 | 1 | 1 | AWS OIDC 设备授权(32 篇) | idc_token + import_credentials |
| cursor | 1 | 1 | 1 | 标准 oauth 模块 | 15 篇:CLI 支持 membership_type |
| github_copilot | 1 | 1 | 1 | 标准 oauth 模块 | CLI 支持 copilot_plan |
| grok | 1 | 1 | 1 | 标准 oauth 模块 | 被 codex 借用通道 |
| qoder | 1 | 1 | 0 | `qoder_oauth_login_{cancel,complete}` + `qoder_open_client`(客户端拉起) | qoder_native/qoder_cn_clients/t3code_qoder_provider |
| trae | 1 | 1 | 1 | 标准 oauth 模块 | — |
| zed | 1 | 1 | 1 | 标准 oauth 模块 | — |
| zcode | 1 | 1 | 1 | `zcode://` deep-link(12 篇) | — |
| codebuddy | 1 | 1 | 1 | 标准 oauth 模块 | 国际版 |
| codebuddy_cn | 1 | 1 | 1 | 标准 oauth 模块 | 国区独立三件 |
| minimax_code | 1 | 1 | 1 | 标准 oauth 模块 | — |
| workbuddy | 1 | 1 | 1 | 标准 oauth 模块 | 被 codex 借用通道 |
| workbuddy_ai | 1 | **0** | 1 | 标准 oauth 模块 | 唯一无 instance 模块者 |

### 2.2 矩阵之外的关联模块

| 模块 | 归属 | 作用 |
|---|---|---|
| `src-tauri/src/modules/chatgpt_plan.rs`(+ 测试) | codex 域 | ChatGPT plan 授权生命周期/后台任务 |
| `src-tauri/src/modules/windsurf_devin_oauth.rs` | windsurf 域 | Devin 认证变体(31 篇) |
| `src-tauri/src/modules/t3code_qoder_provider.rs` | qoder 域 | T3 经 qoder 通道 |
| `src-tauri/src/modules/qoder_cn_clients.rs`、`qoder_native.rs`、`qoder_quota_alert.rs` | qoder 域 | 国区客户端/原生的启动与配额告警 |
| `src-tauri/src/modules/antigravity_*`(约 12 个非测试文件) | antigravity 域 | 本应用同名桌面体系(composer/status/token_usage/wakeup 等) |
| `crates/cockpit-core/src/modules/*_account.rs` | core | CLI 共享的账号逻辑(codex/cursor/github_copilot 等) |

### 2.3 矩阵图

```mermaid
flowchart TD
    M[16 provider 矩阵] --> A[标准三件套 ×12<br/>oauth+instance 齐]
    M --> B[变体群]
    M --> C[特例群]
    B --> B1[codebuddy_cn / qoder_cn<br/>地区独立]
    B --> B2[windsurf_devin<br/>认证变体]
    B --> B3[t3code→qoder / codex借grok·workbuddy·zcode<br/>借用通道]
    C --> C1[claude: 桌面认证套件]
    C --> C2[qoder: 客户端拉起无 start]
    C --> C3[zcode: deep-link]
    C --> C4[workbuddy_ai: 无 instance]
    C --> C5[antigravity: 通用 Account 体系]
```

### 2.4 新增 provider 时先查本矩阵

- 走标准三件套还是特例(对照 30 篇步骤清单);
- 是否地区变体(决定模块命名与命令前缀);
- 是否要进 CLI `Platform` 枚举(15 篇:当前仅三平台);
- 是否被其他 provider 借用通道(改协议时查借用方 include 列表)。

## 3. 证据、缺口与源码索引

- 已回核:16 行矩阵的文件存在性(逐 provider 枚举命令);qoder/claude/zcode 特例的命令面;关联模块文件存在性。
- `[源码未确认]`:各 provider oauth 模块内部差异(仅 windsurf/kiro 深入,见 12/31/32);`src-tauri/src/modules/chatgpt_plan.rs`、`src-tauri/src/modules/qoder_native.rs`、`src-tauri/src/modules/t3code_qoder_provider.rs`、antigravity 群内部。
- `[推断]`:「qoder 登录由客户端拉起」由命令面组合(open_client + 无 start)推断。
- 源码索引:矩阵各行以文件存在性为准(枚举命令可复现);特例锚点:`src-tauri/src/lib.rs:361:handle_zcode_oauth_deep_links`;`src-tauri/src/modules/codex_account.rs:6-8:借用provider分片`。
- 关联:30(模式)、31/32/33(实例)、12(OAuth)、15(CLI)、20(codex)。

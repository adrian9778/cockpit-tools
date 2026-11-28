# Provider 三件套模式(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:provider 接入的统一模式——Rust 侧 `Xxx_account/_instance/_oauth` 三件、前端 `useXxxAccountStore`+`useXxxInstanceStore`+`XxxAccountsPage`+`XxxInstancesPage` 四件、以及新增一个 provider 的完整步骤;各 provider 的差异细节在 31-34 篇。

## 0. 结论速览

### 0.1 这套模式是什么

每个 AI 工具(provider)在仓库里长一个样(`Xxx_account.rs` 等为模式模板写法,非实际文件):Rust 侧三个模块管「账号存储、实例生命周期、OAuth 登录」,前端四个构件镜像它(两个 store + 两个页面;`useXxxAccountStore.ts` 等同为模板写法),IPC 命令以 provider 名为前缀。加新 provider 就是照着一套完整样本复制再改差异,模式不变。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 当前 16 个有账号模块(`Xxx_account.rs` 为模板写法,实际形如 codex_account.rs)的 provider:codex、claude、windsurf、kiro、cursor、github_copilot、grok、qoder、trae、zed、codebuddy、codebuddy_cn、minimax_code、workbuddy、workbuddy_ai、zcode;另有 antigravity 系专项模块(无 antigravity_account.rs,走通用 account.rs 体系) | `src-tauri/src/modules/` 中 `*_account.rs` 枚举(01 篇取证) |
| 2 | 账号模块统一 API 形态(Windsurf 样本):`load_account`/`list_accounts`/`list_accounts_checked`/`upsert_account(OAuthCompletePayload)`/`refresh_account_token`/`refresh_all_tokens`/`remove_account(s)`/`touch_last_used`/`accounts_index_path_string` | `src-tauri/src/modules/windsurf_account.rs` · 行 43/48/102/629/644/662/803/811/868/882 |
| 3 | 实例模块统一以 `InstanceStore` 为载体:`load_instance_store`/`save_instance_store`/`load_default_settings`/`update_default_settings`/`{provider}_user_data_dir_candidates`/`pick_preferred_*` | `src-tauri/src/modules/windsurf_instance.rs` · 行 48(`pub use instance_store::{CreateInstanceParams, UpdateInstanceParams}`)、636/641/646/651/682/761/789 |
| 4 | OAuth 模块统一 `{provider}_oauth_login_{start,complete,cancel}` 命令族与 PendingOAuthState 模式(12 篇深潜) | 12 篇 |
| 5 | 前端镜像四件套已验证(useXxxAccountStore.ts 等为模板写法,实际形如 useWindsurfAccountStore.ts、WindsurfAccountsPage.tsx):Windsurf/Kiro 均有账号 store、实例 store、账号页、实例页 | `src/stores/`、`src/pages/` 文件清单 |
| 6 | 通用账号 store 工厂 `createProviderAccountStore` 注入 `listAccounts`/`deleteAccounts`/`exportAccounts` 等接口,序列计数防旧响应覆盖(41 篇深潜) | `src/stores/createProviderAccountStore.ts` · `listAccounts` 接口行 31、`fetchAccountsSeq` 行 92 |
| 7 | IPC 命令按 provider 前缀分组,参数/返回契约见 14 篇 | 14 篇 |
| 8 | 部分平台有「地区变体」:codebuddy 与 codebuddy_cn 各自成套(账号/实例/OAuth 独立);qoder 同样有 qoder_cn 命令面 | modules/ 清单;invoke 枚举(`update_qoder_cn_account_tags`) |
| 9 | provider 间存在**借用关系**:codex 可借 grok/workbuddy/zcode 的 provider 通道(`codex_account_grok_provider.rs`、`codex_account_workbuddy_provider.rs`、`codex_account_zcode_provider.rs` 分片) | `src-tauri/src/modules/codex_account.rs` include 列表(03 篇) |

## 1. 生产视角

### 1.1 用户视角的统一性

无论哪个 provider,用户操作都一样:侧边栏进入该工具页 → 账号列表(导入/OAuth 登录)→ 实例页(配置启动参数、启动)→ 配额显示与刷新。差异只在:该工具是否支持 OAuth、是否有实例概念、账号字段(如 GitHub Copilot 用 `github_email`/`copilot_plan`,Cursor 用 `membership_type` —— 15 篇 CLI 输出已证)。

### 1.2 生产结构图

```mermaid
flowchart TD
    SB[侧边栏 provider 页] --> AP[XxxAccountsPage<br/>账号列表/导入/配额]
    SB --> IP[XxxInstancesPage<br/>实例配置/启动]
    AP --> AS[useXxxAccountStore<br/>工厂注入 api]
    IP --> IS[useXxxInstanceStore]
    AS -->|invoke {provider}_*| RA[Xxx_account.rs]
    IS -->|invoke {provider}_*| RI[Xxx_instance.rs]
    AP -->|登录| RO[Xxx_oauth.rs<br/>三段式会话]
    RA --> CORE[core account.rs / secure storage]
    RI --> STORE[instance_store InstanceStore]
```

- 前提:provider 已注册(侧边栏配置)。
- 分支:有/无实例概念;有/无 OAuth。
- 终点:统一交互,数据各归各的存储。

## 2. 开发视角

### 2.1 实现地图(Windsurf 为完整样本)

| 层 | Rust | 前端 |
|---|---|---|
| 账号 | `src-tauri/src/modules/windsurf_account.rs` | `src/stores/useWindsurfAccountStore.ts` + `src/pages/WindsurfAccountsPage.tsx` |
| 实例 | `src-tauri/src/modules/windsurf_instance.rs` | `src/stores/useWindsurfInstanceStore.ts` + `src/pages/WindsurfInstancesPage.tsx` |
| OAuth | `src-tauri/src/modules/windsurf_oauth.rs`(+ `src-tauri/src/modules/windsurf_devin_oauth.rs` 变体) | service 包装(12 篇) |
| 类型守卫 | models | `src/types/` 的 `isXxxAccount` 谓词(AGENTS.md 约定,41 篇核证) |

### 2.2 新增一个 provider 的步骤清单(按当前代码约定)

| 步骤 | 内容 | 参照 |
|---|---|---|
| 1 | Rust 三件:`{provider}_account.rs`(复用 core `Account` 或自定义模型 + `upsert/list/remove/refresh`)、`{provider}_instance.rs`(若该工具有实例概念;挂 `instance_store`)、`{provider}_oauth.rs`(若支持 OAuth;照 12 篇三段式) | windsurf 三件全文 |
| 2 | 命令层:`commands/{provider}.rs` 写 `#[tauri::command]`,命名 `{provider}_*`,进 14 篇注册表 | `commands/windsurf.rs:205` |
| 3 | 前端类型:`src/types/` 定义类型与守卫 | AGENTS.md 约定 |
| 4 | 前端 store:简单账号体系用 `createProviderAccountStore` 工厂注入 api;复杂体系(如 codex)可自定义全量 store | 41 篇 |
| 5 | 页面:`src/pages/{Provider}AccountsPage.tsx` + `{Provider}InstancesPage.tsx`(如有实例),CSS 同目录 | windsurf/kiro 页面 |
| 6 | service 包装:`src/services/{provider}Service.ts` | 42 篇 |
| 7 | i18n 键全部落 `src/locales/*.json` 18 个文件,`scripts/check_locales.cjs` 会卡 CI | 44 篇 |
| 8 | 侧边栏注册:App.tsx 的 `RENDERABLE_PAGE_VALUES` 增页 | 40 篇 |
| 9 | CLI 支持(可选):`cockpit-cli` 的 `Platform` 枚举 + core 侧 `list_accounts_for_cli` | 15 篇(仅 codex/cursor/copilot 现支持) |

### 2.3 开发实现图(模式结构)

```mermaid
flowchart LR
    subgraph RUST[Rust: 平铺 modules/]
        A1[Xxx_account.rs<br/>upsert/list/refresh/remove]
        A2[Xxx_instance.rs<br/>InstanceStore + 默认设置 + 用户目录]
        A3[Xxx_oauth.rs<br/>PendingOAuthState 三段式]
    end
    subgraph CMD[commands/]
        C1[commands/{provider}.rs]
    end
    A1 --> C1
    A2 --> C1
    A3 --> C1
    C1 --> REG[lib.rs generate_handler]
    subgraph FE[前端]
        SV[{provider}Service.ts] --> REG
        ST[useXxxAccountStore<br/>工厂/自定义] --> SV
        IST[useXxxInstanceStore] --> SV
        PG[AccountsPage/InstancesPage] --> ST
        PG --> IST
        TY[types 守卫] --> ST
    end
    A1 --> CORE[cockpit-core 通用存储]
```

### 2.4 变体与例外表

| 变体 | 形态 | 证据 |
|---|---|---|
| 地区变体 | codebuddy_cn / qoder_cn 独立成套 | modules 清单;invoke 枚举 |
| OAuth 变体 | windsurf_devin_oauth 独立 Devin 流 | modules 清单(12 篇) |
| 借用 provider | codex 借 grok/workbuddy/zcode 通道 | codex_account.rs include 列表 |
| 无实例概念 | 部分 provider 只有账号面(以 store/page 清单为准) | `src/pages/` 枚举 |
| 通用体系 | antigravity 走 core 通用 `Account`/`add_account`(02 篇 `accountService.ts`) | `src/services/accountService.ts:8-12` |

## 3. 证据、缺口与源码索引

- 已回核:windsurf 账号/实例模块公开面(行 43-882 抽样 grep)、前端四件套文件存在性、工厂接口行。
- `[源码未确认]`:16 个 provider 每家 instance/oauth 的差异矩阵未逐家读(31-34 篇抽样展开);`crates/cockpit-core/src/modules/instance_registry.rs`、`crates/cockpit-core/src/modules/instance.rs` 载体细节未读。
- `[推断]`:「复制完整样本加新 provider」为 AGENTS.md 明文约定 + 三件套同构性佐证。
- 源码索引:`src-tauri/src/modules/windsurf_account.rs:43:accounts_index_path_string;48:load_account;644:list_accounts_checked;662:upsert_account;803:refresh_account_token;868:remove_account`;`src-tauri/src/modules/windsurf_instance.rs:48:pub use instance_store;636:load_instance_store;682:windsurf_user_data_dir_candidates`;`src/stores/createProviderAccountStore.ts:31:listAccounts`。
- 关联:12(OAuth)、31/32/33(provider 实例)、34(矩阵)、41(store)、14(命令)。

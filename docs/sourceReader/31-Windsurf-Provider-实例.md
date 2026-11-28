# Windsurf Provider 实例(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:Windsurf 三件套(账号/实例/OAuth)+ Devin OAuth 变体的模块组织、实例目录发现、账号 API 面;OAuth 通用机制在 12 篇,配额刷新联动在 12/20 篇。

## 0. 结论速览

| # | 结论 | 证据 |
|---|---|---|
| 1 | 四个模块共 6888 行:`src-tauri/src/modules/windsurf_account.rs`(1326)、`src-tauri/src/modules/windsurf_instance.rs`(2511)、`src-tauri/src/modules/windsurf_oauth.rs`(2445)、`src-tauri/src/modules/windsurf_devin_oauth.rs`(606) | 文件计数 |
| 2 | 账号 API 面统一(索引路径、load/list/checked、upsert(OAuthCompletePayload)、单/全量 token 刷新、删除、touch_last_used) | `src-tauri/src/modules/windsurf_account.rs` · 行 43-882(30 篇已列) |
| 3 | 实例模块管「用户数据目录发现」:`windsurf_user_data_dir_candidates` 返回候选列表、`pick_preferred_windsurf_user_data_dir` 择优、`get_default_windsurf_user_data_dir` 兜底 | `src-tauri/src/modules/windsurf_instance.rs` · `windsurf_user_data_dir_candidates` `+0`(行 682)、`pick_preferred_windsurf_user_data_dir` `+0`(行 761)、`get_default_windsurf_user_data_dir` `+0`(行 789) |
| 4 | 实例存储复用共享 `InstanceStore`(`CreateInstanceParams`/`UpdateInstanceParams` re-export),持久化 `load_instance_store`/`save_instance_store`,另有默认实例设置 | `src-tauri/src/modules/windsurf_instance.rs` · 行 48(re-export)、`load_instance_store` `+0`(行 636)、`load_default_settings` `+0`(行 646) |
| 5 | OAuth:标准三段式 + 密码登录/本地 auth 状态/token 直导/账号级刷新四旁路;Devin 有独立 OAuth 变体模块 | `src-tauri/src/modules/windsurf_oauth.rs`(12 篇);`src-tauri/src/modules/windsurf_devin_oauth.rs` |
| 6 | 前端镜像完整:`useWindsurfAccountStore`/`useWindsurfInstanceStore`/`WindsurfAccountsPage`/`WindsurfInstancesPage` | `src/stores/`、`src/pages/` 清单 |
| 7 | Firebase 参与认证:`FIREBASE_API_KEY` 硬编码 + `build_payload_from_firebase_token`(12 篇已核调用点) | `src-tauri/src/modules/windsurf_oauth.rs:28` |

## 1. 生产视角

- 用户在 Windsurf 页导入账号(OAuth 浏览器授权,或账号密码,或粘贴 token)→ 账号列表显示 plan 与用量;实例页配置 Windsurf 用户数据目录与启动参数后启动 IDE。
- 用户数据目录发现:应用自动找本机 Windsurf 安装的候选目录并择优;用户可改默认设置。
- token 失效可单账号刷新或一键全量刷新;刷新失败逐账号返回结果对(`refresh_all_tokens` 返回 `Vec<(String, Result<...>)>`)。

### 1.1 生产流程图

```mermaid
flowchart TD
    U[用户打开 Windsurf 页] --> A{账号来源}
    A -->|OAuth| B[浏览器授权 → Firebase 换凭证]
    A -->|账号密码| C[密码登录旁路]
    A -->|本机状态| D[本地 auth 状态导入]
    B --> E[upsert_account 落盘<br/>四级身份匹配去重]
    C --> E
    D --> E
    E --> F[账号列表可见 plan/用量]
    U --> G[实例页配置用户数据目录]
    G --> H[候选目录发现并择优]
    H --> I[启动 Windsurf 实例]
```

- 前提:本机装有 Windsurf(实例路径);网络可达授权服务(登录)。
- 分支:四种账号来源;目录发现多候选。
- 终点:账号可用、实例可启动;token 失效走单刷/全刷。

## 2. 开发视角

| 职责 | 锚点 |
|---|---|
| 账号持久化 | `src-tauri/src/modules/windsurf_account.rs` · `accounts_index_path_string` `+0`(行 43,索引路径)、`load_account` `+0`(行 48)、`upsert_account` `+0`(行 662) |
| 全量刷新 | `src-tauri/src/modules/windsurf_account.rs` · `refresh_all_tokens` `+0`(行 811,返回逐账号 Result 对) |
| 实例参数 | `src-tauri/src/modules/windsurf_instance.rs` · re-export 行 48;`update_default_settings` `+0`(行 651) |
| 目录发现 | `src-tauri/src/modules/windsurf_instance.rs` · 行 682/761/789 |
| OAuth | 12 篇全景;`src-tauri/src/modules/windsurf_devin_oauth.rs`(606 行,内部未读 `[源码未确认]`) |
| 命令层 | `src-tauri/src/commands/windsurf.rs`(14 篇样本出处) |

- 数据流:OAuth complete payload → `upsert_account` → 10 篇通用加密存储;实例配置 → `InstanceStore` → 13 篇风格的本模块 JSON 持久化(具体文件名未读 `[源码未确认]`)。

### 2.1 开发实现图

```mermaid
flowchart LR
    subgraph RUST[src-tauri/src/modules]
        WA[windsurf_account.rs:1326<br/>upsert/list/refresh/remove]
        WI[windsurf_instance.rs:2511<br/>InstanceStore+目录发现]
        WO[windsurf_oauth.rs:2445<br/>三段式+四旁路]
        WD[windsurf_devin_oauth.rs:606]
    end
    WC[commands/windsurf.rs] --> WA
    WC --> WI
    WC --> WO
    WA --> CORE[cockpit-core 通用存储<br/>10/11 篇]
    WI --> STORE[instance_store<br/>Create/UpdateInstanceParams]
    FE[useWindsurfAccountStore/<br/>useWindsurfInstanceStore] --> WC
    WO -.Devin 变体.- WD
```

- 前提:命令经 14 篇注册面暴露。
- 分支:Devin 变体独立模块。
- 终点:数据收口到 core 通用存储与 instance_store。
- 修改联动:改 OAuth payload 结构须同步 `upsert_account` 与前端类型;改目录发现逻辑须测多平台候选。

## 3. 证据、缺口与源码索引

- 已回核:`src-tauri/src/modules/windsurf_account.rs` 与 `src-tauri/src/modules/windsurf_instance.rs` 公开函数面;实例目录三函数;re-export 行。
- `[源码未确认]`:devin 变体内部;instance store 文件名;`src-tauri/src/modules/windsurf_account.rs` 函数体逐行。
- 源码索引:`src-tauri/src/modules/windsurf_account.rs:662:upsert_account;811:refresh_all_tokens`;`src-tauri/src/modules/windsurf_instance.rs:48:re-export;636:load_instance_store;682:windsurf_user_data_dir_candidates;761:pick_preferred_windsurf_user_data_dir`;`src-tauri/src/modules/windsurf_devin_oauth.rs:1:模块头`。
- 关联:12(OAuth)、30(模式)、10(存储)、44(i18n)。

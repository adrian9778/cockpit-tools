# Claude Provider 实例(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:Claude 账号门面(9 分片)、桌面 App 认证/Profile、OAuth provider、CLI 同步的模块组织与关键锚点;通用机制在 10/12 篇。

## 0. 结论速览

| # | 结论 | 证据 |
|---|---|---|
| 1 | `claude_account.rs` 是 36 行 include! 门面,拼 9 个业务分片(存储/OAuth provider/cookie 快照/桌面 profile/桌面恢复/桌面 plan/桌面认证/CLI 同步/OAuth 更新)+ 4 个测试分片;`claude_desktop_code_sessions.rs` 以 `#[path]` 挂载且 **cfg 门控(any(test, target_os="macos"))** | `src-tauri/src/modules/claude_account.rs` 全文(行 4-16) |
| 2 | 最大两分片:`claude_account_desktop_auth.rs`(3576 行)与 `claude_account_desktop_profile.rs`(3311 行),storage 1629 行 | 文件计数 |
| 3 | Claude 登录有**双轨**:桌面登录三段式(`start_desktop_login`/`complete_desktop_login`/`cancel_desktop_login`)与标准 OAuth(`start_oauth_login`/`import_from_json`),前端命令对应 `claude_desktop_login_{complete,cancel}` 与 `claude_*` 族 | `src-tauri/src/modules/claude_account_desktop_auth.rs` · 行 724/761/776/1221/1233;前端 invoke 枚举 |
| 4 | 桌面认证还有验证窗口:`open_desktop_verification_window(account_id)` | 同文件 · `+0`(行 804) |
| 5 | CLI 侧联动:`import_cli_from_local`(从本机 Claude Code 配置导入)、`sync_cli_account_from_config_dir_if_same`、`claude_account_cli_sync.rs`(321 行) | 同文件 · `import_cli_from_local` `+0`(行 588)、`sync_cli_account_from_config_dir_if_same` `+0`(行 609) |
| 6 | 存储:账号索引路径、load/touch/list/checked 同构;另有 sponsor base urls 同步、Claude Desktop 用户数据目录与 Claude Code 配置目录的默认路径解析 | `src-tauri/src/modules/claude_account_core_storage.rs` · 行 394/443/494/498/506/828/1075/1330 |
| 7 | API Key 与桌面网关两种接入:`import_api_key`、`import_desktop_gateway`/`update_desktop_gateway`、快照合并入库 `upsert_account_from_snapshots`、`list_desktop_gateway_models` | `src-tauri/src/modules/claude_account_oauth_provider.rs` · 行 14(config struct)/187/591/605/749/772 |
| 8 | cookie 快照机制:`claude_account_cookie_snapshot.rs`(181 行)+ 独立测试模块 | 门面行 6/24-26 |
| 9 | 前端命令面含 CLI 启动命令族:`claude_get_cli_launch_command`/`claude_execute_cli_launch_command`/`claude_apply_cli_account_to_user_config`/`claude_get_instance_launch_command`/`claude_execute_instance_launch_command` | 前端 invoke 枚举 |

## 1. 生产视角

- 用户可在 Claude 页用桌面登录(拉起/联动 Claude 桌面 App,必要时开验证窗口)或标准 OAuth;也能从本机 Claude Code CLI 配置直接导入账号。
- API Key 与「桌面网关」两种接入都可导入;账号支持从 JSON 导入与快照合并。
- CLI 启动:可生成/执行 Claude CLI 启动命令,并把账号应用到用户配置(`claude_apply_cli_account_to_user_config`)。

### 1.1 生产流程图(双轨登录)

```mermaid
flowchart TD
    U[用户在 Claude 页登录] --> T{选哪条轨?}
    T -->|桌面登录| D[start_desktop_login<br/>必要时开验证窗口]
    D --> D2[complete_desktop_login<br/>可 cancel]
    T -->|标准 OAuth| O[start_oauth_login<br/>import_from_json 亦可]
    T -->|本机 CLI| C[import_cli_from_local<br/>从 Claude Code 配置导入]
    T -->|API Key / 桌面网关| K[import_api_key /<br/>import_desktop_gateway]
    D2 --> S[core_storage 统一入库<br/>通用加密存储]
    O --> S
    C --> S
    K --> S
    S --> L[账号列表可见]
```

- 前提:桌面轨要求本机 Claude 桌面 App;CLI 轨要求本机装过 Claude Code。
- 分支:四类入口;macOS 门控的会话模块仅 mac 生效。
- 终点:所有入口经 core_storage 收口。

## 2. 开发视角

| 职责 | 锚点 |
|---|---|
| 门面 | `src-tauri/src/modules/claude_account.rs` 行 4-16(分片列表) |
| 桌面登录 | `src-tauri/src/modules/claude_account_desktop_auth.rs` · 行 724/761/776/804;JSON/OAuth 入口行 1221/1233 |
| CLI 同步 | 同文件 · 行 588/609;`src-tauri/src/modules/claude_account_cli_sync.rs` |
| 存储 | `src-tauri/src/modules/claude_account_core_storage.rs` · 行 394-1330 锚点 |
| API Key/网关 | `src-tauri/src/modules/claude_account_oauth_provider.rs` · 行 14/187/591/605/749/772 |
| 会话(macOS 门控) | `src-tauri/src/modules/claude_desktop_code_sessions.rs`(299 行,`#[path]` + cfg) |
| 桌面 profile/恢复/plan | `claude_account_desktop_profile.rs`(3311)/`claude_account_desktop_restore.rs`(206)/`claude_account_desktop_plan.rs`(168)(未读 `[源码未确认]`) |

- 数据流:桌面登录/OAuth/CLI 导入/API Key → 各入口 payload → `core_storage` 统一 load/list → 通用加密存储(10 篇)。

### 2.1 开发实现图

```mermaid
flowchart LR
    FACADE[claude_account.rs 门面<br/>include! 9 分片] --> ST[core_storage:1629<br/>index/load/list/checked<br/>desktop+code 目录解析]
    FACADE --> AUTH[desktop_auth:3576<br/>桌面登录三段+验证窗口<br/>OAuth/JSON/CLI 导入入口]
    FACADE --> PROV[oauth_provider:1037<br/>API Key/桌面网关/快照合并]
    FACADE --> CS[cookie_snapshot:181]
    FACADE --> SYNC[cli_sync:321]
    FACADE --> PROF[desktop_profile:3311<br/>restore/plan]
    AUTH --> ST
    PROV --> ST
    ST --> CORE[cockpit-core 通用存储]
    SESSION[claude_desktop_code_sessions<br/>cfg(test,macos)] -.-> FACADE
```

- 前提:分片共享同一模块作用域(include!,30 篇陷阱表)。
- 分支:macOS 门控分片仅 mac 或测试编译。
- 终点:全部入口收口 core_storage → 通用加密存储。
- 修改联动:桌面认证改动须过 4 个测试分片;macOS 门控分片改动须验证非 macOS 编译。

## 3. 证据、缺口与源码索引

- 已回核:门面全文;三模块公开函数面;前端命令枚举;行数。
- `[源码未确认]`:desktop_auth/profile 函数体;cookie 快照机制;`src-tauri/src/modules/claude_account_oauth_updates.rs`(89 行)。
- 源码索引:`src-tauri/src/modules/claude_account.rs:4:门面include`;`src-tauri/src/modules/claude_account_desktop_auth.rs:588:import_cli_from_local;724:start_desktop_login;761:complete_desktop_login;804:open_desktop_verification_window;1221:import_from_json;1233:start_oauth_login`;`src-tauri/src/modules/claude_account_core_storage.rs:394:accounts_index_path_string;1075:get_default_claude_desktop_user_data_dir;1330:get_default_claude_code_config_dir`;`src-tauri/src/modules/claude_account_oauth_provider.rs:14:ClaudeApiKeyProviderConfig;605:import_api_key;749:import_desktop_gateway`。
- 关联:12(OAuth)、30(模式)、10(存储)、03(导入对照)。

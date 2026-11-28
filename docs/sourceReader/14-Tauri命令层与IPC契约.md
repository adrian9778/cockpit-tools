# Tauri 命令层与 IPC 契约(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:`generate_handler!` 注册面、commands/ 目录组织(物理平铺 vs 逻辑嵌套)、命名与参数大小写契约、错误约定、前端 invoke 对应关系;单条命令的业务实现在各能力篇。

## 0. 结论速览

### 0.1 这层做什么

前端(Rust 之外的 WebView)要干任何本地的事——读账号、起代理、开窗口——都必须走一条「invoke 命令」。这条命令面是前端与 Rust 之间**唯一的官方通道**,共约 1000 条注册命令,集中在 `src-tauri/src/lib.rs:916` 起的 `generate_handler![...]` 列表。命令没注册,前端调用直接失败,业务写得再对也到不了。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 注册命令 ~1000 条:917-2023 行内 `commands::` 条目 998 个 + `modules::` 条目 2 个 | `src-tauri/src/lib.rs:916`(列表开)、`lib.rs:2024`(列表闭)+ awk 计数 |
| 2 | 命令定义共 1066 个 `#[tauri::command]`(commands/ 1046 + lib.rs/modules 20)——**定义多于注册**,新增命令必须手动进注册表 | `grep -rc '#\[tauri::command\]'` 全量统计 |
| 3 | 物理布局平铺:`src-tauri/src/commands/` 109 个 `.rs` 文件、无子目录 | `find src-tauri/src/commands -type d` 仅 1 个 |
| 4 | 逻辑布局嵌套:注册表里出现三级路径,靠 `#[path]` 属性把平铺文件挂成子模块 | `src-tauri/src/commands/account.rs:11-12`(`#[path = "account_cli_launch.rs"] pub(crate) mod cli_launch;`) |
| 5 | commands/ 内部也用 include! 门面拼接(如 `account.rs +533` include account_desktop_switch.rs) | `src-tauri/src/commands/account.rs:533` |
| 6 | 参数命名:前端 camelCase,后端 snake_case,Tauri 自动转换 | `src-tauri/src/commands/windsurf.rs:205`(`windsurf_oauth_submit_callback_url(login_id, callback_url)` ↔ 前端 `{ loginId, callbackUrl }`) |
| 7 | 返回值约定:`Result<T, String>`——错误一律字符串化上抛 | 02/03/12 篇全部命令签名抽检 |
| 8 | 非 Tauri 上下文拿应用句柄走全局 OnceLock | `src-tauri/src/lib.rs` · `APP_HANDLE`(行 68)+ `get_app_handle` `+0`(行 71) |

## 1. 生产视角

### 1.1 用户视角下这层是什么

用户看不到这层,但所有功能都经它:列表加载、导入账号、OAuth、启动实例、配额刷新、代理开关……它的质量直接表现为「点了一个按钮没反应」(命令未注册或命令名不一致)或「正常出结果」。CLI(`cockpit-cli`)不经这层,直接走 core(15 篇)。

### 1.2 生产流程图

```mermaid
sequenceDiagram
    participant UI as React 组件/store
    participant S as services/*.ts 包装
    participant T as Tauri IPC
    participant C as #[tauri::command]
    participant M as modules/ 业务层
    UI->>S: 调 service 函数
    S->>T: invoke('snake_case命令', {camelCase参数})
    T->>C: 反序列化参数(snake_case)
    C->>M: 调业务模块
    M-->>C: Ok(T) / Err(String)
    C-->>T: 序列化结果
    T-->>S: Promise resolve/reject
    S-->>UI: 类型化结果或抛错
```

- 前提:命令已在 916 行注册表内;参数键名按两侧约定。
- 分支:同步命令(`pub fn`)与异步命令(`pub async fn`)并存;错误统一字符串。
- 终点:结果回前端;副作用(落盘/托盘/事件)发生在 Rust 侧。

### 1.3 失败表现

| 情形 | 表现 |
|---|---|
| 命令未注册(定义了但没进列表) | invoke 直接 reject「命令不存在」类错误 |
| 参数名拼错(camelCase 对不上) | 反序列化失败,缺参错误 |
| 业务 Err(String) | 前端拿到中文字符串错误(如 10 篇「保存账号数据失败: …」) |

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 注册表 | `src-tauri/src/lib.rs:916-2024`(`.invoke_handler(tauri::generate_handler![…])`) |
| 命令文件(物理) | `src-tauri/src/commands/` 109 个平铺 `.rs`(109 中含 `*_tests.rs` 测试文件,非命令载体) |
| 嵌套挂载 | `src-tauri/src/commands/account.rs:9-12`(`#[path]` + `pub(crate) mod`) |
| 门面拼接 | `src-tauri/src/commands/account.rs:533`(`include!`) |
| 模块直挂命令 | `lib.rs:917-2023` 内 2 条 `modules::codex_pelican_preview::*` 条目 |
| 全局句柄 | `src-tauri/src/lib.rs` · `APP_HANDLE` `+0`(行 68) |
| 命令计数口径 | 定义 1066(`#[tauri::command]`)/注册 ~1000 —— 差值含未注册与测试面 `[源码未确认]` |

### 2.2 新增命令的强制清单(代码组织即契约)

| 步骤 | 内容 | 依据 |
|---|---|---|
| 1 | 在 `commands/` 建/改文件,写 `#[tauri::command] pub fn/pub async fn` | 既有 1066 个定义的形态 |
| 2 | 函数名 snake_case;参数 snake_case | `windsurf.rs:205` 样本 |
| 3 | 返回 `Result<T, String>`(或 serde 可序列化 T) | 全表抽检 |
| 4 | **必须**把 `commands::x::y` 加进 `src-tauri/src/lib.rs` 的 `generate_handler!` 列表 | 注册表 916-2024;漏加即前端 invoke 失败 |
| 5 | 前端在 `src/services/*.ts` 加同名字符串 invoke 包装,参数键 camelCase | `codexService.ts` 74 处样本 |
| 6 | 若挂成子模块:物理文件平铺 + `#[path]` 属性 | `account.rs:9-12` |

### 2.3 开发实现图(组织关系)

```mermaid
flowchart TD
    subgraph PHYS[物理: 平铺 109 文件]
        F1[commands/account.rs]
        F2[commands/account_cli_launch.rs]
        F3[commands/account_desktop_switch.rs]
    end
    F1 -->|"#[path] pub(crate) mod cli_launch"| F2
    F1 -->|"include! +533"| F3
    subgraph LOGIC[逻辑: 嵌套模块树]
        L1[commands::account::*]
        L2[commands::account::cli_launch::*]
    end
    F1 -.编译为.-> L1
    F2 -.编译为.-> L2
    L1 --> H["lib.rs:916 generate_handler!<br/>917-2023 行 ~1000 条"]
    L2 --> H
    FE["src/services/*.ts<br/>invoke('命令名', {camelCase})"] --> H
```

- 前提:模块声明链(`src-tauri/src/commands/mod.rs` → 各文件)闭合。
- 分支:直挂 modules 的命令(2 条)绕过 commands/。
- 终点:所有可调用命令收口于注册表。

### 2.4 命名规则速查表

| 面 | 规则 | 例 |
|---|---|---|
| 命令名 | snake_case,Rust 函数名 = invoke 字符串 | `import_codex_from_json` |
| 参数键 | TS camelCase ↔ Rust snake_case(Tauri 转换) | `loginId` ↔ `login_id` |
| 返回 | `Result<T, String>`,Err 为人读字符串 | 02 篇链路 |
| provider 前缀 | 命令以 provider 开头分组 | `windsurf_*`、`codex_*`、`kiro_*` |
| OAuth 三段 | `{provider}_oauth_login_{start,complete,cancel}` | 12 篇 |
| 文件↔模块 | 平铺物理名 ≠ 逻辑路径;注册表以逻辑路径为准 | `account_cli_launch.rs` = `commands::account::cli_launch` |

## 3. 证据、缺口与源码索引

- 已回核:注册表边界(916/2024)与计数、commands/ 物理结构、`#[path]`/include! 样本、参数命名样本。
- `[源码未确认]`:1066 定义与 ~1000 注册的差值明细(哪些定义未注册、是否有死命令)未逐个核对;`src-tauri/src/commands/mod.rs` 全貌只看了第一屏。
- `[推断]`:「invoke 未注册命令报『命令不存在』」为 Tauri 框架行为表述,未运行验证。
- 源码索引:`src-tauri/src/lib.rs:916:invoke_handler;2024:列表闭;68:APP_HANDLE`;`src-tauri/src/commands/account.rs:9:#[path]auto_refresh;11:#[path]cli_launch;533:include!`;`src-tauri/src/commands/windsurf.rs:205:windsurf_oauth_submit_callback_url`。
- 关联:01(启动)、02/03(invoke 实例)、12(OAuth 命令族)、15(CLI 对比)、42(service 包装层)。

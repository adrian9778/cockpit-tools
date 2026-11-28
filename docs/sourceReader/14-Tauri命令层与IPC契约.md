# Tauri 命令层与 IPC 契约

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:`generate_handler!` 注册面(规模/命令族分布/门面结构)、命名与参数大小写契约、错误约定、spawn_blocking 纪律、事件清单、前端 invoke 封装;单条命令的业务实现在各能力篇。**不覆盖**:窗口/托盘生命周期(lib.rs 其余部分,01 篇)、前端 store 缓存语义(41 篇)。

## 0. 结论速览

### 0.1 这层是前端与 Rust 的唯一边界

前端一切能力都经 `invoke('命令名', {参数})` 走这条 IPC 边界:全库 **1046 个** `#[tauri::command]`,集中在 `src-tauri/src/commands/` 的 **109 个文件**里,由 `src-tauri/src/lib.rs` 916 行起的 `generate_handler![...]` 一张表注册——**没进这张表的命令,前端 invoke 必失败**。契约三条:命令名 snake_case、参数 TS 侧 camelCase/Rust 侧 snake_case(Tauri 自动转换)、错误一律 `Err(String)` 字符串码。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 规模:1046 个命令、109 个命令文件、注册表约 1048 条 `commands::*` 引用(`src-tauri/src/lib.rs` · `generate_handler` 调用点 916) | `src-tauri/src/lib.rs` 916 起 |
| 2 | 命令族 Top:codex:: 193(经 7 分片门面)、system:: 101、codex_instance:: 48;provider 族各 16-32 | `src-tauri/src/lib.rs` 注册表 grep 计数 |
| 3 | 少数命令**直接注册自 modules::**(`codex_package_launcher`、`codebuddy_cli::*`、`config::*`、`codex_pelican_preview::*`)——不都在 commands/ 目录 | `src-tauri/src/lib.rs` `modules::process::codex_package_launcher` 等注册行 |
| 4 | 两层门面:命令层 `src-tauri/src/commands/codex.rs` include! 7 分片(以 `commands::codex::*` 注册)、模块层 codex_account.rs 模块(include! 23 分片) | `src-tauri/src/commands/codex.rs` 33-45;03 篇 |
| 5 | IO 命令纪律:同步实现 + `tauri::async_runtime::spawn_blocking` 包壳(全库 285 处),注册处注释分段(「// Account Commands」等) | `src-tauri/src/commands/account.rs` · `list_accounts` `+0` |
| 6 | 错误契约:`Result<T, String>`,字符串错误码(如 `PROXY_ENGINE_MISSING`)由前端映射 i18n 文案 | 全库 1266 处 `Result<_,String>`;21 篇 `engineInstallErrorKey` |
| 7 | 事件面 20+:授权回调、登录完成、签到日志、状态机进度(initalizing/switching/restarting/finished/completed)各有命名事件 | `src-tauri/src/` 全量 `emit("…")` grep |

---

## 1. 生产视角

**小结**:用户不感知 IPC;但「按钮没反应」「报英文错误」这类故障的根因几乎都落在本章三条契约上。

### 1.1 它支撑的上游能力与前置条件

| 上游能力 | 经过本层的动作 | 用户可见承诺 |
|---|---|---|
| 一切前端按钮/表单 | invoke 命令 | 命令名写错开发期即失败(注册表缺失),不会静默无反应 |
| 长耗时操作(导入/迁移/测速) | async 命令 + spawn_blocking | 磁盘/网络操作不冻结 UI 线程 |
| 跨页面状态同步 | Tauri 事件 | 授权完成、签到进度等无需轮询 |
| 错误提示 | `Err(String)` | 前端按错误码出本地化文案;漏映射时用户看到原始码 |

**前置条件**:应用初始化完成(`run()` 装好 invoke_handler);命令已注册。

### 1.2 生产流程图(一次 invoke 的全链)

```mermaid
sequenceDiagram
    participant U as 用户(点按钮)
    participant UI as React 组件
    participant SVC as services/xxx.ts 薄封装
    participant T as Tauri IPC(serde)
    participant CMD as #[tauri::command]
    participant BIZ as 业务模块
    U->>UI: 点击
    UI->>SVC: 调用类型化函数
    SVC->>T: invoke('snake_case', {camelCase 参数})
    T->>CMD: 参数转 snake_case 反序列化
    CMD->>BIZ: 调模块(spawn_blocking 若含 IO)
    BIZ-->>CMD: Ok(数据) / Err(错误码)
    CMD-->>T: Result 序列化
    T-->>SVC: Promise resolve/reject
    SVC-->>UI: 数据或映射后的错误文案
```

- **前提**:命令在注册表内;参数名两侧拼写符合契约。
- **分支**:同步命令直返;IO 命令经阻塞线程池。
- **终点**:类型化数据回前端;错误码交 i18n 映射层。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出 | 失败时 |
|---|---|---|---|---|
| 封装层 | 组件调用 | 拼 invoke 参数(类型化) | Promise | 参数拼错=运行时 undefined |
| serde 转换 | camelCase JSON | 转 Rust snake_case 结构 | 强类型参数 | 缺字段→反序列化错误(字符串) |
| 命令体 | Rust 类型 | 校验→业务调用 | `Result<T, String>` | 错误码字符串 |
| 返回 | 数据 | serde 回 camelCase | 前端 Promise resolve | — |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到 | 底层 |
|---|---|---|
| 命令未注册 | 功能不可用(开发期 invoke 报「unknown command」) | 注册表缺项——新增命令的必查项(见 2.5 M1) |
| 长导入卡界面 | **不应该发生**;若发生=有 IO 逃过了 spawn_blocking | 285 处纪律的反例即缺陷 |
| 上游返回英文错误 | 前端显示错误码原文 | i18n 映射缺 key——补映射而非改 Rust |
| 事件重复/丢失 | 页面状态与后端漂移 | 事件是「通知」不是「状态」,状态以查询为准 |

**边界与非目标**:IPC 不做鉴权(桌面单用户模型);不传大文件二进制(走路径);事件不做可靠投递。

### 1.5 一次真实操作示例

**主例:粘贴导入 Codex 账号(链路在 03 篇已逐步核过,这里只看 IPC 面)**

1. 组件调 `codexService.importCodexFromJson(content)`(`src/services/codexService.ts` · `importCodexFromJson` `+0`,477)。
2. 封装层 `invoke('import_codex_from_json', { jsonContent: content })`——TS camelCase 参数。
3. Tauri serde 转 Rust `json_content: String`,进入 `import_codex_from_json`(经 `commands::codex::*` 门面注册,`src-tauri/src/lib.rs` 1235)。
4. 返回 `Vec<CodexAccount>` 序列化回 camelCase;任何失败以 `Err(String)` reject,前端按文案键展示。

**失败对照(契约违例)**:若新增命令忘了加进 `generate_handler!` → 前端 invoke 报 unknown command,功能整体不可用——这就是「新命令必须注册」作为硬规则的原因(2.5 M1)。

---

## 2. 开发视角

**小结**:本章是「加一条命令」的操作契约——四个必改点缺一不可;两张表给出命令族全景与事件全景。

### 2.1 实现地图

| 职责 | 位置 | 说明 |
|---|---|---|
| 注册表 | `src-tauri/src/lib.rs` · `generate_handler` 调用点(916) | 约 1048 条;注释分段 |
| 命令目录 | `src-tauri/src/commands/`(109 文件) | 一文件一命令面 |
| 门面 | `src-tauri/src/commands/codex.rs` 33-45(include! 7 分片) | 注册路径 `commands::codex::*` |
| 模块直注册 | `src-tauri/src/lib.rs`:`modules::process::codex_package_launcher`、`modules::codebuddy_cli::*`、`modules::config::*`、`modules::codex_pelican_preview::*` | 少数例外 |
| 事件源 | `src-tauri/src/` 各模块 `emit("…")` | 清单见 2.4 |

**命令族分布**(`generate_handler` 计数,前 18):codex:: 193、system:: 101、codex_instance:: 48、account:: 32、workbuddy:: 31、claude:: 30、trae:: 25、minimax_code:: 24、zed:: 21、grok:: 21、zcode:: 20、qoder_cn:: 20、codex_proxy_catalog:: 20、wakeup:: 19、windsurf:: 18、qoder:: 17、kiro:: 16、cursor:: 16。

### 2.2 真实调用链(加一条新命令的完整契约)

| 步骤 | 动作 | 锚点/证据 | 失败后果 |
|---|---|---|---|
| N1 | 在 commands/ 合适文件写 `#[tauri::command] pub async fn my_cmd(...) -> Result<T, String>` | 全库 1046 例;IO 用 spawn_blocking(285 例) | 未 pub 无法注册 |
| N2 | **加进 `generate_handler![...]`**(`src-tauri/src/lib.rs` 916 起) | `import_codex_from_json` 注册于 1235 | invoke unknown command |
| N3 | 命令名 snake_case;参数 Rust snake_case | Tauri 契约 | 参数收不到 |
| N4 | 前端在 services/ 下建薄封装 `invoke('my_cmd', { myArg })` | `src/services/codexService.ts` · `importCodexFromJson` `+0`(477)样板 | 组件直接 invoke 散落难维护 |
| N5 | 错误码进前端 i18n 映射 | 21 篇 `engineInstallErrorKey` 样板 | 用户看到原始码 |
| N6 | 若需推送,`emit` 命名事件 + 前端 `subscribeTauriEvent` | AGENTS 前端约定 | — |

### 2.3 字段、转换、状态、持久化

| 数据 | 形态 | 转换点 | 说明 |
|---|---|---|---|
| 参数 | TS camelCase 对象 | serde → Rust snake_case | 大小写自动映射,嵌套结构同理 |
| 返回值 | Rust 类型 | serde → camelCase | `#[serde(rename_all="camelCase")]` 常见于模型 |
| 错误 | `String`(码或中文消息) | 前端映射 i18n key | 两种并存:纯码(`CATALOG_INVALID`)与中文消息(「Token 不能为空」) |

### 2.4 事件全景(emit 清单,主题分组)

| 主题 | 事件 | 锚点 |
|---|---|---|
| OAuth | `oauth-url-generated`、`oauth-callback-received`、`codex-oauth-login-completed`、`ghcp-oauth-login-completed` | 12 篇;`oauth_server.rs` `+0` |
| 账号/计划 | `chatgpt-plan-updated` | ChatGPT 计划链路 |
| 本地访问 | `codex-local-access-state-updated`、`codex-local-access-usage-committed` | 26 篇 |
| 自动签到 | `trae-auto-checkin-{accounts-changed,config-changed,logs-changed}`、`workbuddy-auto-checkin-{config-changed,logs-changed}`、`minimax-code-auto-checkin-{config-changed,logs-changed}` | 各 provider 篇 |
| 迁移进度 | `backup-directory-migration-progress` | 50 篇 |
| 实例状态机 | `initializing`、`switching`、`restarting`、`finished`、`completed` | 22/23 篇 |

(清单来自全库 `emit("…")` grep,20+ 种;前端经 `subscribeTauriEvent`/`listenSafely` 订阅。)

### 2.5 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 注册表是唯一准入** —— `generate_handler!` 宏展开成静态分发表;没登记的命令在运行期直接 unknown command。**为什么**:Tauri 的安全模型默认白名单;1046 个命令显式列出也给出了一览面。**不这样会怎样**:隐式注册会让「命令存在但永远调不通」的僵尸代码混进仓库。**失效条件**:无。**影响面**:N1-N6 契约第 N2 步是提交前 diff 必查项。

**M2 门面注册、分片实现** —— `src-tauri/src/commands/codex.rs` include! 7 分片后以 `commands::codex::*` 注册;注释明说「对外调用仍使用原有 `commands::codex::<command>` 路径,避免拆分影响命令注册和现有调用方」。**为什么**:god-file 拆分不能破坏注册路径与前端契约。**不这样会怎样**:拆一次文件就要改 193 行注册+全部前端调用。**影响面**:03 篇 M8;给 codex 命令定位时必须知道「物理文件 ≠ 注册路径」。

**M3 IO 必须让出主线程** —— 285 处 spawn_blocking;命令体保持 async 壳。**为什么**:Tauri 命令默认跑在异步运行时;同步磁盘/网络 IO 会卡其他命令与窗口事件。**不这样会怎样**:一次慢导入冻结整个应用。**失效条件**:逃过封装的直接 `std::fs` 调用(在 async 上下文)即违规——review 时按「命令体里不许出现裸 IO」检查。**影响面**:所有新增命令。

**M4 错误是字符串码,不是枚举** —— `Result<T, String>` 1266 处。**为什么**:IPC 序列化简单、前端映射灵活;代价是没有编译期穷尽检查,漏映射只在使用时暴露。**不这样会怎样**:枚举方案更严但跨 1046 命令改造成本巨大——现状是务实取舍。**影响面**:新增错误码必须同步前端映射表(21 篇样板)。

**M5 事件是通知不是状态** —— 事件命名按主题域(owner-prefixed);状态一致性靠重新查询。**为什么**:Tauri 事件不保证送达;以事件为准会让偶发丢事件变成持久状态漂移。**影响面**:前端订阅处必须「事件触发→查询刷新」,不得直接信任事件 payload 为完整状态。

### 2.6 开发实现图

```mermaid
flowchart LR
    subgraph FE[前端]
        C[组件] --> S[services/ 124 文件薄封装]
        S --> EVT[subscribeTauriEvent 订阅]
    end
    S -->|invoke snake_case/camelCase| H[gate_handler 注册表 lib.rs:916<br/>约 1048 条]
    H --> F1[commands::codex::* 门面 7 分片<br/>193 命令]
    H --> F2[commands::system:: 101]
    H --> F3[provider 族各 16-48]
    H --> F4[modules::* 直注册少量]
    F1 & F2 & F3 & F4 --> BIZ[modules/ 业务层<br/>spawn_blocking 285 处]
    BIZ -->|emit 20+ 事件| EVT
```

- **前提**:注册表完整;参数符合大小写契约。
- **分支**:同步/阻塞线程池;轮询/事件。
- **终点**:类型化数据回前端;错误码交 i18n。

### 2.7 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| 新增命令 | N1-N6 六步全走;`src-tauri/src/lib.rs` 注册表 diff |
| 拆分命令文件 | 保持 `commands::codex::*` 注册路径(门面注释红线) |
| 新错误码 | 前端 i18n 映射 + 该篇异常表 |
| 新事件 | 命名沿用域前缀;前端订阅走 `subscribeTauriEvent` |
| 参数重命名 | Rust/TS 两侧同步;camelCase 映射不自动改老前端 |

**本篇未覆盖**:前端 123 个 service 文件的逐一清单(41/42 篇展开);各命令族业务语义(各自能力篇);`subscribeTauriEvent` 实现细节(45 篇)。

---

## 3. 证据、缺口与源码索引

- **已回核**:`src-tauri/src/lib.rs` 905-935(run/invoke_handler 段)与注册表 grep 计数(1048/1046/109/285/1266 五项均当日统计);`src-tauri/src/commands/account.rs` 192-235(list_accounts spawn_blocking 样板);`src-tauri/src/commands/codex.rs` 门面注释 33-45;emit 事件全量 grep。
- **`[推断]`**:AGENTS.md 记载 ~124 个 service 文件,当日实测 123 个(.ts 非测试文件)。
- **源码索引**:`src-tauri/src/lib.rs:916:generate_handler;1235:import_codex_from_json注册行`;`src-tauri/src/commands/account.rs:193:list_accounts`;`src-tauri/src/commands/codex.rs:33:门面注释;38:include`;`src/services/codexService.ts:477:importCodexFromJson`。
- **关联**:03(命令样板链)、13(命令层薄壳样板)、21(错误码映射样板)、41/42(前端侧)。

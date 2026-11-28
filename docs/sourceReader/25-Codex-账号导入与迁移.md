# Codex 账号导入与迁移(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:Codex 账号的四条导入入口(JSON/文件/本地/token)、批量导入会话、本地自动导入(auto_local_import)、可携带元数据;03 篇已覆盖的 JSON 链路函数体细节不重复,只给交叉引用。

## 0. 结论速览

### 0.1 现在做什么

Codex 账号能从四种来源进来:粘贴 JSON(auth.json 或 token 行)、选本地文件、扫本机已装的 Codex 客户端(auto_local_import)、直接给 access token;大批量文件导入走会话制(启动批次拿 session_id,后台推进),可关掉配额检测换速度。导入的账号可携带「可携带元数据」(备注、分组等),跨机器导入不丢整理成果。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 导入命令族五条:`import_codex_access_token_account`(行 2115)、`import_codex_from_local`(2151)、`import_codex_from_json`(2169)、`import_codex_from_files`(2189)、`start_codex_batch_import_from_files`(2202) | `src-tauri/src/commands/codex_account_commands.rs` 各行 |
| 2 | JSON 导入三形态(token 行 / auth.json / auth.json+apikey 模式)与前置存储可写检查 —— 详见 03 篇 | `src-tauri/src/modules/codex_account_import.rs` · `import_from_json` `+0`(行 1665) |
| 3 | 文件直导是「快路径」:docstring 明说不做事前/事后配额检测,防网络拖慢单账号导入;批量路径才有 `check_quota` 开关 | 同 commands 文件 · `import_codex_from_files` docstring(行 2185-2188);`start_codex_batch_import_from_files +3`(check_quota 参数,行 2205) |
| 4 | 批量导入是会话制:`start_codex_batch_import_from_files` 返回 `CodexBatchImportStartResult{session_id}`(行 3113-3144),前端凭 session 跟进 | `codex_account_import.rs` · `struct CodexBatchImportStartResult` `+0`(行 1851)、`start_codex_batch_import_from_files` `+0`(行 3113) |
| 5 | 本地自动导入是独立子系统:`ensure_started`(应用启动挂载)、`notify_config_changed(enabled)`(开关热切换)、`scan_now` 返回 `AutoLocalImportScanResult{scanned, imported, failed, platforms}` | `src-tauri/src/modules/auto_local_import.rs` · `ensure_started` `+0`(行 51)、`notify_config_changed` `+0`(行 73)、`struct AutoLocalImportScanResult` `+0`(行 83)、`scan_now` `+0`(行 92) |
| 6 | 可携带元数据:`CodexPortableAccountMetadata`(行 332)经 `apply_portable_account_metadata`(行 365)回填,配合 `assign_imported_account_to_group_by_name`(行 387)按名归组 | `src-tauri/src/modules/codex_account_import.rs` outline(03 篇取证) |
| 7 | 本地导入有 `import_from_local_at`(指定目录)与 `_inner` 内层(行 12/19),支持非默认安装位置 | 同文件 outline |
| 8 | 导入后的固定后处理:`reactivate_imported_current_if_needed` + `schedule_imported_codex_quota_refresh`;文件直导成功且非空时刷新托盘 | commands 文件 · `import_codex_from_json +5~+7`、`import_codex_from_files +5~+7` |
| 9 | 身份隔离有专项测试:`codex_account_tests_identity_isolation.rs`、`codex_account_tests_local_import.rs`、`codex_account_tests_portable_import_metadata.rs`(经门面 tests 模块挂载) | `src-tauri/src/modules/codex_account.rs` tests include 列表(行 31-50) |

## 1. 生产视角

### 1.1 用户入口与前提

| 入口 | 操作 | 前提 | 失败表现 |
|---|---|---|---|
| 添加账号对话框 | 粘贴 JSON/token 行 | 存储可写 | 解析/校验错误,列表不变 |
| 从文件导入 | 选一个或多个 auth 文件 | 存储可写(同 JSON 入口的前置检查) | 逐文件报错;成功的照常导入 |
| 批量导入 | 大量文件,可勾选跳过配额检测 | 存储可写 | 会话式推进,部分失败不影响其余 |
| 本地自动导入 | 开开关后自动扫本机 Codex 安装 | 本机装有官方客户端 | 扫描结果计数(scanned/imported/failed) |
| access token 导入 | 直接提供 token | token 有效 | token 无效报错 |

### 1.2 生产流程图

```mermaid
flowchart TD
    U[用户发起导入] --> F{哪种来源?}
    F -->|粘贴 JSON| A[import_codex_from_json<br/>三形态解析]
    F -->|选文件少量| B[import_codex_from_files<br/>直导快路径, 不查配额]
    F -->|大量文件| C[start_codex_batch_import_from_files<br/>check_quota 开关 → session_id]
    F -->|本机客户端| D[auto_local_import<br/>ensure_started/scan_now]
    F -->|token| E[import_codex_access_token_account]
    A --> P[落盘 + 可携带元数据/分组归位]
    B --> P
    C --> P
    D --> P
    E --> P
    P --> Q[reactivate 当前账号 + 排程配额刷新]
    B -->|导入非空| R[托盘菜单刷新]
    Q --> S[列表可见新账号]
```

- 前提:见 1.1 表。
- 分支:批量会话推进中的部分失败;自动导入的开关态。
- 终点:账号入库(10 篇身份匹配去重),配额刷新排程。

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 命令族 | `src-tauri/src/commands/codex_account_commands.rs` · 行 2115/2151/2169/2189/2202 五命令 |
| 导入核心(3516 行分片) | `src-tauri/src/modules/codex_account_import.rs` · `import_from_local` `+0`(行 4)、`import_from_local_at` `+0`(行 12)、`import_account_struct` `+0`(行 141)、`upsert_account_from_auth_tokens` `+0`(行 268) |
| 可携带元数据 | 同文件 · `struct CodexPortableAccountMetadata` `+0`(行 332)、`apply_portable_account_metadata` `+0`(行 365)、`assign_imported_account_to_group_by_name` `+0`(行 387)、`apply_imported_group_assignment` `+0`(行 412) |
| 备注迁移 | 同文件 · `codex_account_note_update_from_value` `+0`(行 427)一族(至行 521) |
| token 行/待定账号 | 同文件 · `pending_oauth_account_from_value` `+0`(行 548)、`is_opaque_access_token` `+0`(行 648)、`is_importable_access_token` `+0`(行 654) |
| 批量会话 | 同文件 · `struct CodexBatchImportStartResult` `+0`(行 1851)、`start_codex_batch_import_from_files` `+0`(行 3113) |
| 本地自动导入 | `src-tauri/src/modules/auto_local_import.rs` · `ensure_started` `+0`(行 51)、`notify_config_changed` `+0`(行 73)、`scan_now` `+0`(行 92) |
| 导入排程联动 | 20 篇 `schedule_imported_codex_quota_refresh`(commands 调用点) |
| 身份与去重 | 10 篇 `find_matching_account_id` 四级匹配(core 层) |
| 测试 | `codex_account_tests_{identity_isolation,local_import,portable_import_metadata,identity_import_refresh,batch_import_pressure}.rs`(门面挂载) |

### 2.2 真实数据流(自然语言)

以批量导入为例:前端收集文件路径列表与 `check_quota` 开关,调 `start_codex_batch_import_from_files`;后端创建会话、返回 `session_id`,随后批次在后台推进(每个文件经 `import_account_struct`/`upsert_account_from_auth_tokens` 解析并 upsert,身份匹配由 10 篇的四级规则决定是新建还是更新),`check_quota=false` 时跳过导入前后的配额网络检测。每条账号导入时可携带 `CodexPortableAccountMetadata`(备注经 `codex_account_note_update_*` 一族解析落盘,分组按名字经 `assign_imported_account_to_group_by_name` 归位),使「A 机器整理好的备注分组在 B 机器导入后仍在」。全部来源殊途同归:命令层统一调 `reactivate_imported_current_if_needed`(导入前若当前账号被顶掉则恢复激活语义)与 `schedule_imported_codex_quota_refresh`(异步排程一次刷新,不阻塞返回);文件直导路径额外在导入非空时调 `update_tray_menu` 刷新托盘(02/03 篇已核)。本地自动导入则由 `ensure_started` 在应用启动时挂载,配置开关变化经 `notify_config_changed` 热切换,手动触发走 `scan_now` 返回四字段统计。

### 2.3 开发实现图

```mermaid
flowchart TD
    FE[前端对话框/设置] --> CMD[commands 五命令族]
    CMD --> CORE[codex_account_import.rs 分片<br/>解析/upsert/元数据/分组]
    CMD --> BATCH[批量会话 session_id]
    CMD --> AUTO[auto_local_import.rs<br/>ensure/notify/scan]
    CORE --> MATCH[10篇 四级身份匹配]
    MATCH --> SAVE[10篇 save_account<br/>加密落盘]
    SAVE --> POST[reactivate + schedule quota refresh]
    POST --> TRAY[import_codex_from_files → update_tray_menu]
    POST --> FE2[返回账号数组 → store 权威快照]
```

### 2.4 必须保持的规则

| 规则 | 依据 |
|---|---|
| 文件直导不得加同步配额检测 | `import_codex_from_files` docstring |
| 导入必须先过存储可写检查 | `import_from_json +1`(03 篇) |
| 身份归并不得复制账号;失败不丢账号 | 迁移契约第 7 条 + 10 篇匹配规则 |
| 可携带元数据回填不得覆盖目标端更新的同名字段 `[推断]` | `apply_portable_account_metadata` 语义待核 |
| 新导入入口必须挂入 14 篇注册表 | IPC 契约 |

## 3. 证据、缺口与源码索引

- 已回核:五命令签名与行号;`auto_local_import.rs` 行 51-92 公开面;批量会话结构与启动函数;门面测试清单;03 篇已核的 `import_from_json` 前半函数体。
- `[源码未确认]`:批量会话推进/状态查询命令(前端如何跟 session);`import_from_local_at_inner`、`import_account_struct`、token 校验函数体;auto_local_import 扫描的平台枚举值。
- `[推断]`:可携带元数据的合并语义;「session_id 由前端轮询/事件跟进」。
- `[待运行验证]`:批量导入与本地扫描实际表现。
- 源码索引:`src-tauri/src/commands/codex_account_commands.rs:2115:import_codex_access_token_account;2151:import_codex_from_local;2169:import_codex_from_json;2189:import_codex_from_files;2202:start_codex_batch_import_from_files`;`src-tauri/src/modules/codex_account_import.rs:332:CodexPortableAccountMetadata;365:apply_portable_account_metadata;1851:CodexBatchImportStartResult;3113:start_codex_batch_import_from_files`;`src-tauri/src/modules/auto_local_import.rs:51:ensure_started;92:scan_now`。
- 关联:02/03(JSON 链路)、10(身份)、20(配额排程)、13(分组)、50(数据目录)。

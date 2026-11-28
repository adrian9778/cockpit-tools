# Codex 账号导入与迁移

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:①**本机导入**(官方凭据存储优先级:Keychain/config.toml/auth.json)、②**批量导入会话**(文件扫描+配额预检+可恢复快照)、③导出与账号回收站(命令面+指针);粘贴导入链的函数体细节在 03 篇,本篇只交叉引用。**不覆盖**:T3 供应商回滚快照(34 篇关联)、会话回收站(23 篇)、加密管线(11 篇)。

## 0. 结论速览

### 0.1 这项能力现在能做什么

Codex 账号有四条导入入口:粘贴文本(03 篇)、本机导入(一键收编官方 CLI 已登录的账号)、批量导入(丢一批凭据文件,后台扫描+预览+确认)、恢复导入会话(中途关闭应用后接着来)。核心承诺:**官方存储是认证权威源**——本机导入 OAuth 账号时必须从官方统一凭据存储(Keychain)取,不能因为 auth.json 存在就抄近路;批量导入是**可恢复**的——快照落盘,重启后扫描中的会话标记为已取消但已解析的进度保留。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 本机导入七级优先:agent identity → apikey 模式 → personal_access_token → **官方统一凭据存储(OAuth 必走)** → auth.json tokens 兜底 → fallback api_key → 报「未找到可导入的官方 Codex 凭据」 | `src-tauri/src/modules/codex_account_import.rs` · `import_from_local_at_inner` `+0`(19-139) |
| 2 | OAuth 优先级硬规则有注释背书:「OAuth 则必须走官方统一凭据存储,不能因为 auth.json 存在就绕过 Keychain」 | 同文件 注释(28-29)+分支(94-108) |
| 3 | 本机导入的供应商配置**也读 config.toml**(不只 auth.json) | 同文件 · `read_api_provider_from_config_toml` 调用点(57) |
| 4 | 权威源声明:「官方存储(auth.json 或 Keychain)是认证权威源,账号库只保存管理索引」 | `codex_account_authority_sync.rs` · `load_local_oauth_snapshot_from_official_store` docstring(384-385) |
| 5 | 批量导入是**会话态**:状态机+进度游标+缓存项,快照(version 1)best-effort 落盘,checkpoint 在异步运行时与会话锁之外写 | 同文件 · `struct CodexBatchImportSession` `+0`(1928)、`save_codex_batch_import_checkpoint` `+0`(2116,注释在 2115) |
| 6 | 重启恢复语义:快照里 `status=="scanning"` 恢复为 **`cancelled`**——扫描不能续,已解析项保留 | 同文件 · `codex_batch_import_session_from_snapshot` `+0`(2054-2072) |
| 7 | 批量预览合并配额窗口,并广播 `codex:batch-import-preview` 事件 | 同文件 · `codex_batch_import_preview_from_session` `+0`(2231-2253) |
| 8 | 会话 ID 消毒后落 `data_dir/{批量导入目录}/{id}.json`,防路径注入 | 同文件 · `sanitize_codex_batch_import_session_id` `+0`(2001)、`codex_batch_import_session_snapshot_path` `+0`(2015) |

---

## 1. 生产视角

**小结**:四条入口对应四种用户场景——迁移官方 CLI 登录、批量收编账号、粘贴、断点续导;每条的失败表现独立。

### 1.1 参与者、真实入口与前置条件

| 入口 | 用户动作 | 前置条件 | 失败表现 |
|---|---|---|---|
| 本机导入 | 「从官方 CLI 导入」 | CODEX_HOME 存在且有凭据 | 「未找到可导入的官方 Codex 凭据: <路径>」 |
| 批量导入 | 选择多个凭据文件 | 文件可读 | 单项失败进预览标记,不整批失败 |
| 粘贴导入 | 对话框粘贴(03 篇) | 存储可写 | 见 03 篇失败表 |
| 恢复会话 | 应用重启后继续 | 快照文件存在 | 读不到快照报路径+错误 |
| 导出 | 选中账号导出 | — | 见命令面 |

### 1.2 生产主流程图(批量导入会话生命周期)

```mermaid
flowchart TD
    U[用户选择多个凭据文件] --> START[创建会话: 生成会话 ID+状态 scanning]
    START --> SCAN[逐文件解析<br/>每步 checkpoint 异步落盘]
    SCAN -->|解析出账号| CACHED[缓存项+预览<br/>含配额窗口可选预检]
    CACHED --> MORE{还有未扫描项?}
    MORE -->|是| SCAN
    MORE -->|否| PREVIEW[预览就绪<br/>广播 codex:batch-import-preview]
    PREVIEW --> CONFIRM[用户确认导入]
    CONFIRM --> DONE[落库,快照删除]
    SCAN -->|用户取消/应用关闭| SAVE[快照保留]
    SAVE --> RESUME[重启后恢复会话<br/>scanning→cancelled,进度保留]
    RESUME --> CONFIRM
```

- **前提**:文件可读;存储可写(确认落库时)。
- **分支**:扫描/取消/恢复;预览可选配额预检。
- **终点**:确认后快照删除;取消的会话可手动清理。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出与接收方 | 失败时 |
|---|---|---|---|---|
| 本机导入 | CODEX_HOME 路径 | 七级优先识别 | 单账号 | 逐级落空报「未找到」 |
| 批量扫描 | 文件列表 | 逐项解析成缓存项 | 快照+预览事件 | 单项失败不中断 |
| 预览 | 会话 | 合并配额窗口 | 前端预览面板 | — |
| 确认 | 预览确认 | 逐项落库(身份键幂等,10 篇) | 账号列表 | 单项失败在预览标记 |
| 导出 | 账号 ID 集 | JSON 导出 | 文件内容 | — |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到 | 底层 |
|---|---|---|
| 官方 CLI 登录过但 auth.json 是别的账号 | 导入的是 Keychain 里的真 OAuth 账号 | 官方存储优先 |
| 批量导入一半关掉应用 | 重启后可恢复;扫描中状态显示已取消 | 快照+恢复语义 |
| 同一文件重复导入 | 幂等(身份键合并) | 10 篇 upsert |
| 会话 ID 被构造恶意串 | 被消毒拒绝 | sanitize |
| 快照写失败 | 不中断导入(日志告警) | best-effort |

**边界与非目标**:本机导入只收编**一个**默认实例账号(多 profile 用批量/粘贴);批量导入不做粘贴;回收站与会话回收站是两套(账号回收站命令面在 codex 门面)。

### 1.5 一次真实操作示例

**主例:一键收编官方 CLI 登录的账号**

1. 用户在官方 Codex CLI 已登录(凭据在 Keychain);点「从官方 CLI 导入」。
2. `import_from_local_at_inner`:auth.json 存在但非 apikey 模式 → 按 #2 硬规则直取官方统一凭据存储(Keychain)→ 拿到 OAuth 快照(tokens/account_id/organization_id/订阅期)。
3. 走带提示的 upsert(身份键幂等);日志「Codex 本机导入已采用官方凭据存储: account_id=…」。
4. 列表出现账号;若是当前账号则触发重激活(03 篇 A11)。

**失败对照**:全新机器无任何官方凭据 → 七级全落空 → 「未找到可导入的官方 Codex 凭据: <CODEX_HOME>」——错误里带路径,用户能自查是装错目录还是没登录。

---

## 2. 开发视角

**小结**:入口全部汇入同一套 upsert(10 篇);差异只在「凭据从哪读」与「会话怎么续」。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 本机导入 | `src-tauri/src/modules/codex_account_import.rs` · `import_from_local` `+0`(4)、`import_from_local_at_inner` `+0`(19) | 七级优先 |
| 官方存储快照 | `src-tauri/src/modules/codex_account_authority_sync.rs` · `load_local_oauth_snapshot_from_official_store` `+0`(375) | 带可注入 keychain reader 的变体(378) |
| 批量会话 | `src-tauri/src/modules/codex_account_import.rs` · `struct CodexBatchImportSession` `+0`(1928)、`struct CodexBatchImportSessionSnapshot` `+0`(1974)、`codex_batch_import_session_from_snapshot` `+0`(2054)、`save_codex_batch_import_checkpoint` `+0`(2115)、`codex_batch_import_preview_from_session` `+0`(2231) | 同文件 1925-2260 段 |
| 命令族 | `start_codex_batch_import_from_files`/`resume_codex_batch_import`/`confirm_codex_batch_import`/`get_codex_batch_import_preview`(经 codex 门面注册) | 关系图已证 |
| 粘贴链 | 03 篇全链(交叉引用) | `import_from_json` `+0` |
| 导出 | 同文件 · `export_accounts` `+0`(1822);通用导出 `src-tauri/src/commands/import.rs` · `export_accounts` `+0`(38) | 两套导出面 |
| 回收站 | `src-tauri/src/commands/codex.rs` include `codex_recycle_bin_commands.rs` | 命令面;语义未深读 |
| T3 回滚 | `src-tauri/src/modules/t3code_provider_rollback.rs` · `restore` `+0`(192) | Absent/Regular/Symlink 三态恢复;34 篇关联 |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 |
|---|---|---|---|---|
| L1 | 本机导入命令 | 同步 | `import_from_local_at_inner` `+0` | 七级优先(19-139);config.toml 供应商(57) |
| L2 | 第 ④ 级 | 同步 | `load_local_oauth_snapshot_from_official_store` `+0` | Keychain reader 可注入(378-382) |
| L3 | 批量启动 | 异步 | `start_codex_batch_import_from_files`(调用点) | 会话创建+扫描循环+checkpoint |
| L4 | 扫描循环 | 异步 | `save_codex_batch_import_checkpoint` `+0` | 运行时+会话锁外写(2115) |
| L5 | 恢复命令 | 异步 | `load_codex_batch_import_session_snapshot` `+0`(2170) | 读→scanning 转 cancelled(2057) |
| L6 | 确认 | 异步 | `confirm_codex_batch_import`(调用点)→逐项 upsert | 完成后 `remove_codex_batch_import_session_snapshot`(2195) |

### 2.3 字段、转换、状态、持久化

| 数据 | 结构 | 锚点 | 持久化 |
|---|---|---|---|
| 会话快照 | `{version:1, status, check_quota, source_items, next_index, total, items, updated_at}` | `CodexBatchImportSessionSnapshot` `+0` | `data_dir/{dir}/{id}.json` |
| 会话 ID | `codex-import-{毫秒}-{计数}` | `next_codex_batch_import_session_id` `+0`(1985) | 文件名(消毒后) |
| 官方快照 | `LocalCodexOAuthSnapshot{tokens, account_id, organization_id, subscription_active_until}` | `load_local_oauth_snapshot_from_official_store` docstring 使用面 | 内存(不入库,凭据进 upsert) |
| 预览项 | item.preview+quota_windows | `codex_batch_import_preview_from_session` `+0` | 事件+命令返回 |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 「官方存储是认证权威源」** —— authority_sync docstring 直述;本机导入 OAuth 绕过 auth.json 直取 Keychain。**为什么**:官方 app-server 登录后写 Keychain,auth.json 可能滞后或被其他工具改写;账号库只是管理索引,不能反客为主。**不这样会怎样**:收编到过期/被改写的凭据,用户以为导入了官方正在用的账号。**失效条件**:无 Keychain 的平台(Windows/Linux)官方存储即 auth.json,第 ④ 级自然落到它。**影响面**:24 篇注入是反向(写官方存储);两向都要维持「官方存储权威」原则。

**M2 七级优先级的每级语义不同** —— identity/apikey/personal_access_token 按 auth.json 原格式;只有 OAuth 走官方存储。**为什么**:前三类凭据本来就只在 auth.json 里(Keychain 只存 OAuth);把它们也推给 Keychain 会全落空。**影响面**:调整顺序会改变同文件多凭据时的归属。

**M3 批量导入「扫描可断、解析可续」的不对称恢复** —— scanning→cancelled,已解析项保留。**为什么**:扫描依赖文件句柄与时序,跨进程不可续;解析结果是纯数据,可续。**不这样会怎样**:假装能续扫描,恢复后卡死或重扫全量。**影响面**:前端恢复 UI 必须把 cancelled 会话的「继续」按钮语义做成「以已解析项继续」。

**M4 checkpoint 写在锁外与运行时外** —— 注释:「Serialize and write large checkpoints outside the async runtime and session lock」。**为什么**:大快照序列化会阻塞异步线程;锁内写会拉长会话锁持有时间。**失效条件**:进程崩溃丢最近一个 checkpoint——best-effort 是明确取舍。**影响面**:新增会话类任务沿用该写法。

**M5 会话 ID 消毒** —— trim+格式校验后才拼路径。**为什么**:session_id 会从前端回流拼进文件路径;不消毒即路径穿越。**影响面**:一切「前端字符串→文件名」的命令都要有同款消毒。

**M6 两套导出面并存** —— Codex 专用 `export_accounts`(1821)与通用导入导出命令(commands/import.rs 38)。**为什么**:通用面服务多平台打包导出;Codex 专用面服务本篇的 JSON 往返。**影响面**:新增导出字段先确认走哪一面。

### 2.5 开发实现图

```mermaid
flowchart LR
    subgraph ENTRIES[四条入口]
        LOCAL[本机导入<br/>七级优先] --> UPS
        PASTE[粘贴(03 篇)] --> UPS
        BATCH[批量文件导入] --> SESS
        RESUME[恢复会话] --> SESS
    end
    SESS[批量会话<br/>snapshot v1 best-effort<br/>checkpoint 锁外异步] --> PREV[预览+配额窗口<br/>codex:batch-import-preview 事件]
    PREV --> CONFIRM[确认导入]
    CONFIRM --> UPS[统一 upsert(10 篇)<br/>身份键幂等]
    LOCAL --> AUTHST[(官方存储<br/>Keychain/auth.json<br/>认证权威源)]
    UPS --> STORE[(加密账号库)]
    CONFIRM --> CLEAN[删除会话快照]
```

- **前提**:凭据可读;存储可写。
- **分支**:七级优先;扫描/恢复;确认/取消。
- **终点**:统一账号库;官方存储保持权威。

### 2.6 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| 快照 version/字段 | `codex_batch_import_session_from_snapshot` 兼容旧快照(serde default) |
| 七级优先 | 注释 28-29 语义;24 篇注入反向一致性 |
| 会话 ID 规则 | 消毒函数;旧快照文件名兼容 |
| 预览事件名 | 前端订阅侧 |
| 新入口 | 汇入统一 upsert;不复刻解析 |

**本篇未覆盖**:`start_codex_batch_import_from_files`/`resume`/`confirm` 函数体(命令族关系已证,主体未逐行读 `[源码未确认]`);账号回收站命令语义(`codex_recycle_bin_commands.rs`);`export_accounts` 字段结构;T3 回滚(34 篇)。

---

## 3. 证据、缺口与源码索引

- **已回核**:`codex_account_import.rs` 3-139、141-146、1821-1826、1925-2018、2036-2072、2103-2118、2167-2258;`codex_account_authority_sync.rs` 375-385;`t3code_provider_rollback.rs` 34-62、189-212。
- **`[推断]`**:「Windows/Linux 第 ④ 级自然落到 auth.json」由 keychain reader 平台实现推断;「回收站与会话回收站是两套」由命令面归属推断。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`src-tauri/src/modules/codex_account_import.rs:4:import_from_local;19:import_from_local_at_inner;141:import_account_struct;1822:export_accounts;1928:CodexBatchImportSession;1974:CodexBatchImportSessionSnapshot;2001:sanitize_codex_batch_import_session_id;2054:codex_batch_import_session_from_snapshot;2116:save_codex_batch_import_checkpoint;2231:codex_batch_import_preview_from_session`;`src-tauri/src/modules/codex_account_authority_sync.rs:375:load_local_oauth_snapshot_from_official_store`;`src-tauri/src/commands/import.rs:38:export_accounts`。
- **关联**:03(粘贴链)、10(upsert 语义)、24(注入反向)、34(T3 回滚)。

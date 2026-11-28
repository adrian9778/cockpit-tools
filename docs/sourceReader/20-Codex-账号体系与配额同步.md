# Codex 账号体系与配额同步(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:Codex 账号的模块组织(include! 分片全景)、索引与身份隔离、配额同步的并发防护与落盘语义、事件发布/历史/恢复三件套;导入链在 25 篇,代理与唤醒在 21/22 篇。

## 0. 结论速览

### 0.1 现在做什么

Codex 账号是整个应用最复杂的账号体系:53 个 `codex_account*` 分片文件拼成一个模块,支持 OAuth 账号与 API Key 账号两种形态,配额(小时/周窗口、重置积分)由后台同步合并写入,配合历史记录、恢复检测与前端事件发布。多个来源并发刷新同一账号时,靠「身份匹配 + 提交去重 + 变更锁」三重防护防止旧数据覆盖新数据。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | `src-tauri/src/modules/codex_account.rs` 门面拼接 **23 个业务分片 + 20 个测试分片**(`include!` 同作用域),另有 `codex_account_mutations_quota.rs` 挂在 tests 模块之外 | `src-tauri/src/modules/codex_account.rs` · include 列表 `+4~+27`、`+53` |
| 2 | 配额写入的防串台三件套:①全局 `CODEX_ACCOUNT_MUTATION_LOCK` 变更锁;②`quota_request_identity_matches` 五字段身份校验(token_generation/access_token/agent_identity/account_id/organization_id);③`QUOTA_QUERY_COMMITS` 按「查询开始时刻」去重(600s 保留) | `src-tauri/src/modules/codex_account_quota_sync.rs` · `QUOTA_QUERY_COMMITS` `+0`(行 3)、`quota_request_identity_matches` `+0`(行 6)、`save_refreshed_quota` `+5~+20`(行 72) |
| 3 | 身份不匹配或已有更新提交时返回 `CODEX_STALE_QUOTA_REQUEST` / `CODEX_STALE_ACCOUNT` 哨兵错误,而不是覆盖 | `save_refreshed_quota +10~+21` |
| 4 | OAuth 账号的配额恢复检测:写入前用 `codex_quota_recovery::Recovery::detect(previous, &quota)` 对比旧配额,异常恢复入队处理 | `save_refreshed_quota +23~+25` |
| 5 | plan_type 只在「当前值与请求发起时一致」时才更新,防止并发改计划被配额结果回写覆盖 | `save_refreshed_quota +28~+30` |
| 6 | 写入成功后固定顺序:发布事件(`codex_quota_sync::publish`)→ 记历史(`codex_quota_history::record`),注释强调 commit 与通知同序 | `save_refreshed_quota +36~+40` |
| 7 | API Key 账号走独立快照路径 `save_provider_usage_snapshot`:把 `provider_usage` 合并进 `quota.raw_data`,失败记 `provider_usage_query_failed` 标记而非清空数据 | `save_provider_usage_snapshot` `+0~+55`(行 14) |
| 8 | Codex 有专属索引子系统:摘要提取、详情↔索引调和(reconcile)、迁移排程、checked 读取 | `src-tauri/src/modules/codex_account_index.rs` · `reconcile_account_index_with_details_if_needed` `+0`(行 244)、`schedule_codex_index_migration` `+0`(行 307)等 outline 全景 |
| 9 | 配额窗口字段:hourly/weekly 百分比与重置时间、窗口分钟数与存在标记、重置积分列表及其过期时间 | `save_provider_usage_snapshot +21~+33` 构造的 `crate::models::codex::CodexQuota` 字段面 |

## 1. 生产视角

### 1.1 用户能看到什么

- 账号列表里每个 Codex 账号有配额条(小时/周窗口用量百分比)、套餐类型(plan)、最近用量更新时间;API Key 账号显示 provider 用量快照。
- 配额自动刷新:打开应用、导入账号、定时任务都会触发;刷新失败时账号上有错误标记但**旧数据保留**(查询失败只打失败标记,不清空)。
- 并发安全的表现:切换账号、重新授权、删除的同时若有一笔旧配额查询返回,系统不会把旧结果写进去(用户不会看到「刚切完号配额又跳回旧值」)。
- 配额异常恢复:OAuth 账号配额出现异常回弹时,恢复机制入队处理(用户可能看到配额自动修正)。

### 1.2 生产流程图

```mermaid
sequenceDiagram
    participant T as 触发(打开/导入/定时)
    participant Q as 配额查询
    participant W as 写入层(quota_sync)
    participant S as 存储
    participant E as 事件/历史
    T->>Q: 发起查询(带发起时的账号快照)
    Q->>W: 返回配额
    W->>W: 变更锁 + 身份五字段匹配 + 提交时刻去重
    alt 当前账号已变
        W-->>Q: CODEX_STALE_QUOTA_REQUEST(丢弃)
    else 有效
        W->>S: 合并写入(保留团队历史/plan 守卫)
        W->>E: publish 事件 + record 历史
        W->>W: Recovery::detect 异常→enqueue
    end
```

- 前提:账号存在且未被删除(墓碑保护 `save_account_with_tombstone_guard`,调用点 `save_provider_usage_snapshot +49`)。
- 分支:OAuth 与 API Key 两条写入路径;失败只标记不清空。
- 终点:前端经事件收到新配额;历史可追溯。

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 模块门面 | `src-tauri/src/modules/codex_account.rs` `+4~+27`(23 分片)、`+29~+51`(tests include)、`+53`(mutations_quota 在 tests 外) |
| 配额同步写层 | `src-tauri/src/modules/codex_account_quota_sync.rs` · `save_provider_usage_snapshot` `+0`(行 14)、`save_refreshed_quota` `+0`(行 72)、`save_subscription_refresh` `+0`(行 133)、`save_quota_sync_failure` `+0`(行 185)、`quota_sync_refresh_allowed_ids` `+0`(行 213)、`quota_activity_profiles` `+0`(行 229) |
| 并发原语 | 同文件 · `QUOTA_QUERY_COMMITS` `+0`(行 3)、`quota_request_identity_matches` `+0`(行 6)、`CODEX_ACCOUNT_MUTATION_LOCK`(调用点 `+19`/`+78`) |
| 事件/历史/恢复 | `crate::modules::codex_quota_sync::publish`(调用点 `+68`/`+112`)、`codex_quota_history::record`(调用点 `+113`)、`codex_quota_recovery::Recovery::detect`(调用点 `+98`)、`recovery.enqueue()`(`+41`) |
| 账号保存(带墓碑) | `save_account_with_tombstone_guard`(调用点 `+49`/`+35`) |
| 索引子系统 | `src-tauri/src/modules/codex_account_index.rs` · `extract_user_info` `+0`(行 7)、`sync_loaded_accounts_to_index_cache` `+0`(行 81)、`should_reconcile_account_index_with_details` `+0`(行 216)、`reconcile_account_index_with_details_if_needed` `+0`(行 244)、`codex_index_store` `+0`(行 298)、`schedule_codex_index_migration` `+0`(行 307)、`load_account_index_checked` `+0`(行 342) |
| core 侧 | `crates/cockpit-core/src/modules/codex_account.rs`、`crates/cockpit-core/src/modules/codex_account_core_authority.rs`、`crates/cockpit-core/src/modules/codex_account_core_mutations_quota.rs`、`crates/cockpit-core/src/modules/codex_account_core_provider.rs`、`crates/cockpit-core/src/modules/codex_account_core_tokens.rs`、`crates/cockpit-core/src/modules/codex_account_index_store.rs`、`crates/cockpit-core/src/modules/codex_quota.rs`(CLI 共享;本篇未逐行读) |
| 身份库 | `src-tauri/src/modules/codex_api_identity.rs`(使用 `identity.sqlite`,13 篇全景表) |
| 前端 | `src/stores/useCodexAccountStore.ts`(02 篇已展开 fetch/snapshot 语义) |

### 2.2 真实数据流(自然语言)

一笔配额刷新的完整旅程:触发方(导入排程、定时、手动)拿着**发起时刻的账号快照**去查配额;查询返回后进入 `save_refreshed_quota`,第一件事是抢 `CODEX_ACCOUNT_MUTATION_LOCK`——同一账号的所有变更写串行化;然后从磁盘重新加载当前账号(`load_account`),如果账号已被删,报 `CODEX_STALE_ACCOUNT`;接着五字段身份比对——只要 token 换过代、access_token 变了、agent 身份变了、或者 account/organization 变了,这笔结果就作废(`CODEX_STALE_QUOTA_REQUEST`)。再查提交登记表:如果这个账号在本次查询**开始之后**已有别的提交落盘,同样作废(后发起但先返回的查询不允许被先发起但后返回的结果覆盖)。全部通过后:`Recovery::detect` 对比新旧配额判断是否需要恢复入队;`replace_quota_preserving_team_history` 合并窗口数据但保留团队历史;`plan_type` 只在发起后没人改过时才允许更新;带墓碑守卫落盘;登记提交时刻(600s 清理);**按固定顺序** publish 事件给前端、record 历史;有恢复需求就 enqueue。API Key 账号是平行路径:不做身份五字段比对,而是校验 API key/base/provider 选项未变,把用量摘要写进 `quota.raw_data.provider_usage`,查询失败写 `provider_usage_query_failed: true` 标记——原始用量数据不丢。

### 2.3 开发实现图

```mermaid
flowchart TD
    TRG[触发: 导入排程/定时/手动] --> QRY[配额查询<br/>携带发起时快照]
    QRY --> LOCK["CODEX_ACCOUNT_MUTATION_LOCK<br/>(写串行化)"]
    LOCK --> RELOAD{账号还在?}
    RELOAD -->|否| STALE1[CODEX_STALE_ACCOUNT]
    RELOAD -->|是| ID5{身份五字段一致?<br/>token_generation/access_token/<br/>agent_identity/account_id/org_id}
    ID5 -->|否| STALE2[CODEX_STALE_QUOTA_REQUEST]
    ID5 -->|是| COMMITS{提交时刻去重<br/>QUOTA_QUERY_COMMITS}
    COMMITS -->|已有更新| STALE2
    COMMITS -->|通过| OAUTH{账号类型}
    OAUTH -->|OAuth| REC[Recovery::detect<br/>→enqueue]
    REC --> MERGE[replace_quota_preserving_team_history<br/>plan_type 守卫]
    OAUTH -->|API Key| SNAP[save_provider_usage_snapshot<br/>raw_data.provider_usage]
    MERGE --> SAVE[save_account_with_tombstone_guard]
    SNAP --> SAVE
    SAVE --> PUB[codex_quota_sync::publish 事件]
    PUB --> HIST[codex_quota_history::record]
```

- 前提:门面 include! 使这些分片共享符号;命令层经 14 篇注册面暴露。
- 分支:图中三处丢弃分支 + 两种账号类型路径。
- 终点:存储、事件、历史三者一致。

### 2.4 异常对照表

| 异常/哨兵 | 处理 | 出处 |
|---|---|---|
| `CODEX_QUOTA_WRITE_LOCK_POISONED` | 变更锁中毒即失败,不硬闯 | `save_provider_usage_snapshot +5` |
| `CODEX_STALE_ACCOUNT` | 账号已被删,丢弃结果 | `save_refreshed_quota +9` |
| `CODEX_STALE_QUOTA_REQUEST` | 身份不匹配/已有更新 | `save_refreshed_quota +11~+20` |
| 查询失败(API Key) | 仅记 `provider_usage_query_failed` 标记 | `save_provider_usage_snapshot +46~+47` |
| 提交表膨胀 | 每次提交 retain 600s 内记录 | `save_refreshed_quota +33~+35` |

### 2.5 必须保持的规则

| 规则 | 依据 |
|---|---|
| commit 与 publish/record 顺序不可换 | `save_refreshed_quota +35~+37` 注释 |
| API Key 身份校验字段集不可减少 | `save_provider_usage_snapshot +7~+15`(key/generation/base_url/provider_id/mode) |
| plan_type 守卫不可绕过 | `save_refreshed_quota +28~+30` |
| 新分片必须经门面 include! 挂入,且「只在完整顶层 item 之间切开」 | 门面文件头注释(03 篇) |

## 3. 证据、缺口与源码索引

- 已回核:`codex_account_quota_sync.rs` 行 1-115 函数体全文;门面文件全文;`codex_account_index.rs` outline。
- `[源码未确认]`:`save_subscription_refresh`/`save_quota_sync_failure`/`quota_sync_refresh_allowed_ids`/`quota_activity_profiles` 函数体未读;`codex_account_lifecycle.rs`(830 行)、`codex_account_authority_sync.rs`、`codex_account_runtime_switch.rs`、core 侧 `codex_account_core_*.rs` 未读;`codex_quota_recovery`/`codex_quota_history`/`codex_quota_sync` 三模块内部未读(仅调用点)。
- `[推断]`:「后发起先返回的查询不得覆盖先发起后返回的查询」的提交去重动机;恢复机制的入队语义。
- `[待运行验证]`:并发刷新、恢复入队的实际表现未实测。
- 源码索引:`src-tauri/src/modules/codex_account_quota_sync.rs:3:QUOTA_QUERY_COMMITS;6:quota_request_identity_matches;14:save_provider_usage_snapshot;72:save_refreshed_quota;133:save_subscription_refresh;185:save_quota_sync_failure;213:quota_sync_refresh_allowed_ids`;`src-tauri/src/modules/codex_account.rs:4:include门面`;`src-tauri/src/modules/codex_account_index.rs:244:reconcile_account_index_with_details_if_needed;307:schedule_codex_index_migration`。
- 关联:03(导入链)、10(通用存储)、21(代理)、22(唤醒)、25(导入)、34(provider 矩阵)。

# Codex 账号体系与配额同步

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:Codex 账号的数据模型(auth_mode 双态与账号种类判定)、配额数据的落盘语义(错误分类/归一化/free 判定/重置额度)、配额刷新调度器(每账号单飞+等待者合并)、导入后重激活;导入链在 25/03 篇,代理资格在 21 篇,唤醒与自动切换在 22 篇。

## 0. 结论速览

### 0.1 这项能力现在能做什么

Codex 账号分两大类——**OAuth 账号**(ChatGPT 凭据)与 **API Key 账号**(自带第三方供应商配置);账号列表页看到的「计划类型/订阅状态/五小时窗口用量/重置额度」全部来自配额同步:一个**每账号单飞**的后台刷新器拉上游数据,归一化后写进账号文件。刷新失败分两类对待:**本地基建故障**(代理没起等)不覆盖已有配额缓存,真上游错误才落错误标记。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | `CodexAuthMode` 只有两态 `{OAuth, Apikey}`(default OAuth);API Key 账号的供应商模式 `{OpenaiBuiltin, Custom}`;agent identity/web session 是**按凭据形态判定的账号种类**,不是 auth_mode 变体 | `src-tauri/src/models/codex.rs` · `enum CodexAuthMode` `+0`、`enum CodexApiProviderMode` `+0`;判定函数 `is_api_key_auth` `+0` 等 |
| 2 | 配额错误**分类落盘**:本地代理类错误不覆盖缓存配额、连续本地错误还会清掉旧错误;真上游错误才写 `{code,message,timestamp}` | `src-tauri/src/modules/codex_quota.rs` · `write_quota_error` `+0`(docstring 直述) |
| 3 | 窗口归一化保留**正分数余量**:`(100-used).ceil()`——整数阈值判定在边界处不丢可用额度 | 同文件 · `normalize_remaining_percentage` `+0`(注释直述) |
| 4 | free 账号判定要「确认过」:`subscription_query_last_success_at` 有值且无到期时间才算,不凭推测 | 同文件 · `has_confirmed_free_subscription` `+0` |
| 5 | 重置额度(ResetCredit)解析兼容**多套键名**(status\|state、expires_at\|expire_at\|expiresAt…),缺 status 时按过期时间推导 `expired` | 同文件 · `parse_reset_credit_record` `+0`、`normalize_reset_credit_status` `+0` |
| 6 | 配额刷新是**每账号单飞+等待者合并**:手动/后台各并发 1、待处理上限 16、每账号最多 16 个等待者共享同一次结果、队列与刷新各 120s 超时 | `src-tauri/src/modules/codex_quota_refresh_scheduler.rs` · 常量组 `+0` |
| 7 | 导入命中当前账号时**自动重激活**:「避免库内 token 已更新但运行中仍用旧凭证」;失败只记日志不打断导入 | `src-tauri/src/modules/codex_account_runtime_switch.rs` · `reactivate_if_imported_matches_current` `+0` |
| 8 | lifetime token 统计走 `GET /backend-api/wham/profiles/me`,带 `authorization: bearer` 与 `chatgpt-account-id` 双头 | 同文件测试 `codex_profile_lifetime_tokens_uses_the_selected_oauth_and_exact_total` `+0` |

---

## 1. 生产视角

**小结**:用户看到的是账号卡片上的计划徽标、用量条与「需要重新授权」;本章解释每种显示背后的数据从哪来、失败时显示什么。

### 1.1 参与者、真实入口与前置条件

| 上游能力 | 经过本层的动作 | 用户可见承诺 |
|---|---|---|
| 账号列表页 | 读账号文件中的配额/订阅字段 | 本地代理故障不会让已有用量「消失」或被错误标记覆盖 |
| 手动「刷新配额」 | 前台单飞刷新 | 重复点击合并为一次上游请求,结果共享 |
| 导入账号(03 篇) | 导入后重激活+排程刷新 | 当前账号凭据同步更新,无需手动重切 |
| 自动切换(22 篇) | 读配额余量阈值 | 整数阈值边界精确(ceil 语义) |

**前置条件**:OAuth 账号有有效凭据(API Key 账号的配额语义不同,见 1.4);代理故障时的行为见 0.2 #2。

### 1.2 生产主流程图(一次配额刷新)

```mermaid
flowchart TD
    T[触发: 手动刷新/导入后排程/后台轮转] --> S{该账号已有刷新在进行?}
    S -->|是| W[加入等待者队列<br/>上限 16,队列等待 120s]
    S -->|否| F[成为单飞执行者<br/>刷新超时 120s]
    F --> U{上游响应}
    U -->|成功| N[归一化: 余量 ceil/窗口分钟/重置时间]
    N --> SAVE[写账号文件配额字段<br/>清错误标记]
    U -->|本地代理类错误| L{旧错误也是本地类?}
    L -->|是| CLR[清掉旧错误标记<br/>保留缓存配额]
    L -->|否| KEEP[什么都不动<br/>缓存配额与旧错误都保留]
    U -->|真上游错误| ERR[写错误标记 code+message+时间]
    W --> R{执行者结果}
    R --> SAVE
    SAVE & CLR & KEEP & ERR --> UI[列表页用量条/错误徽标更新]
```

- **前提**:账号存在;OAuth 凭据有效。
- **分支**:单飞/等待;成功/三类失败。
- **终点**:账号文件是配额唯一权威;UI 只读它。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出与接收方 | 失败时 |
|---|---|---|---|---|
| 刷新请求 | account_id | 单飞调度(并发 1) | 新配额或错误标记 | 本地错误不覆盖缓存 |
| 归一化 | 上游窗口数据 | used_percent→余量 ceil;秒→分钟;reset_at | 配额结构 | 「配额窗口缺少 used_percent」等域错误 |
| 订阅判定 | plan_type/active_until/查询成功时间 | free 双条件确认 | 免费态标记 | 未确认过则不判定 |
| 重置额度 | 上游记录(多键名) | 兼容解析→可用性判定(status/过期时间) | 可用重置额度列表 | 解析不出则字段缺省 |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到 | 底层 |
|---|---|---|
| 代理没起时手动刷新 | 用量条保持原值,可能显示旧错误被清除 | 本地错误不落盘语义 |
| 上游真报错(订阅失效等) | 错误徽标带错误码 | `CodexQuotaErrorInfo` |
| 疯狂点刷新 | 无请求风暴 | 单飞+等待者合并(16 上限) |
| 账号是 API Key 型 | 不走 ChatGPT 配额链路 | `is_api_key_auth` 分流(且导入后配额刷新明确排除 API Key,03 篇 M5) |
| 长期不动的免费账号 | 不会误标 free | 需查询成功过才确认 |

**边界与非目标**:本篇不含唤醒时机(22 篇)、代理资格(21 篇 M8)、导入流程(03/25 篇);配额历史与自动切换阈值语义在 22 篇。

### 1.5 一次真实操作示例

**主例:导入一个 OAuth 账号后的第一次配额刷新**

1. 导入成功(03 篇链 A),命令层排程后台刷新(排除 API Key,03 篇)。
2. 调度器发现该账号无进行中刷新 → 本批后台执行者开始(后台并发=1)。
3. 上游返回窗口数据 → 归一化:余量 `(100-used).ceil()`、窗口秒→分钟、重置时间取上游值。
4. 写账号文件配额字段,清旧错误;列表页用量条出现。
5. 若此刻代理引擎恰好没起,上游请求失败且错误是本地代理类 → **账号文件保持原样**(首次无旧错误时也不新增),用户看到的是「无数据」而非假错误。

**失败对照**:上游返回「订阅已过期」类真错误 → 写入 `{code, message, timestamp}`;随后代理恢复了,下一次刷新成功 → 错误标记被成功结果清除——错误始终只有「最新一次真实结果」这一个来源。

---

## 2. 开发视角

**小结**:账号模型在 models/codex.rs(core/GUI 平行),配额语义在 codex_quota.rs(2500+ 行),单飞在 codex_quota_refresh_scheduler.rs(349 行);全路径见下表。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 账号模型 | `src-tauri/src/models/codex.rs` · `enum CodexAuthMode` `+0`(15)、`enum CodexApiProviderMode` `+0`(29)、`struct CodexAccount` `+0`(198)、`is_api_key_auth` `+0`(787)、`is_agent_identity_auth` `+0`(835)、`is_web_session_auth` `+0`(840);core 侧 `crates/cockpit-core/src/models/codex.rs` · `CodexAuthMode` `+0`(14,GUI 版在 15)、`is_api_key_auth` `+0`(344) | core/GUI 平行定义 |
| 配额语义 | `src-tauri/src/modules/codex_quota.rs` · `write_quota_error` `+0`(156)、`normalize_remaining_percentage` `+0`(228)、`normalize_window_minutes` `+0`(240)、`has_confirmed_free_subscription` `+0`(283)、`parse_reset_credit_record` `+0`(376)、`refresh_account_quota_background` `+0`(2049) | 2500+ 行 |
| 刷新调度 | `src-tauri/src/modules/codex_quota_refresh_scheduler.rs` · `refresh_account` `+0`(79)、`refresh_account_background` `+0`(89)、`refresh_account_with_priority` `+0`(115)、常量组(21-27) | 单飞+合并;内部未逐行读 |
| 配额度量 | `src-tauri/src/modules/codex_account_mutations_quota.rs` · `struct CodexQuotaMetric` `+0`(832)、`extract_quota_metrics` `+0`(839)、`metric_above_threshold` `+0`(906);core 对应 `codex_account_core_mutations_quota.rs` | 自动切换阈值(22 篇) |
| 重激活 | `src-tauri/src/modules/codex_account_runtime_switch.rs` · `reactivate_if_imported_matches_current` `+0`(821) | 03 篇命令层消费 |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 |
|---|---|---|---|---|
| Q1 | 手动命令/导入排程(调用点) | 异步 | `refresh_account`/`refresh_account_background` `+0`(2046/2049) | 直通 scheduler 同名函数 |
| Q2 | scheduler `refresh_account*` | 异步 | 单飞槽+`MAX_WAITERS_PER_ACCOUNT`(16) oneshot | 已有执行者→注册等待者 |
| Q3 | 执行者 | 异步 | 上游请求(profiles/me 等,测试 2503 证头) | bearer+chatgpt-account-id |
| Q4 | 结果处理 | 同步 | `normalize_remaining_percentage` `+0` 等 | ceil 余量/分钟/重置时间 |
| Q5 | 失败处理 | 同步 | `write_quota_error` `+0` | 本地类→清或不动(`+2~+12`);真错误→落 `{code,message,timestamp}`(`+13~+17`) |
| Q6 | 导入后(03 篇 A11) | 异步 | `reactivate_if_imported_matches_current` `+0` | current 命中→`switch_account_managed`(调用点 832);失败仅日志 |

### 2.3 字段、转换、状态、持久化

| 数据 | 字段/结构 | 锚点 | 持久化与消费 |
|---|---|---|---|
| 账号模型 | `CodexAccount` 全字段(id/email/auth_mode/openai_api_key/api_*/bound_oauth_*/egress_proxy_*/upstream_grok_account_id…) | `struct CodexAccount` `+0`(198) | 加密账号文件(10/11 篇管线);全部 Codex 子系统读它 |
| 配额窗口 | used_percent/limit_window_seconds/reset_at→余量(i32 ceil)/窗口分钟/重置时间 | `normalize_remaining_percentage` `+0` 等 | 账号文件配额字段→列表展示+22 篇阈值 |
| 错误标记 | `CodexQuotaErrorInfo{code,message,timestamp}`;code 从消息内 `[error_code:…]` 提取 | `write_quota_error` `+0` | 错误徽标;成功刷新清除 |
| 重置额度 | `CodexResetCredit{id,status,reset_type,granted_at,expires_at,…}` | `parse_reset_credit_record` `+0` | 重置额度展示与自动重置策略 |
| 订阅 | plan_type/subscription_active_until/subscription_query_last_success_at | `has_confirmed_free_subscription` `+0` | 计划徽标/free 判定 |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 本地错误不污染配额缓存** —— `write_quota_error` 三分支(154-172 docstring 直述)。**为什么**:代理没起是「我方基建」问题,不是账号问题;若照写错误标记,用户会误以为账号坏了,且会把上次成功缓存顶掉。**不这样会怎样**:每次代理抖动都让全列表亮红。**失效条件**:错误分类函数(`is_local_proxy_error`,126 起)复用 preflight 错误清单(21 篇 `is_prerequisite_error`)——新增本地类错误必须登记进该清单,否则会被当上游错误落盘。**影响面**:22 篇自动切换不能拿被本地错误污染的状态做决策。

**M2 ceil 保留正分数余量** —— `(100-used).ceil()`,注释:「整数阈值阈值判定在 ceil 下保持精确边界;raw_data 保留全精度」。**为什么**:自动切换用整数余量阈值(如「余量 <5 就切」);floor 会把 4.9 变 4(提前触发),ceil 把 4.9 保留为 5(边界精确)。**不这样会怎样**:阈值边界抖动,账号在临界值附近被过早切换。**影响面**:22 篇阈值语义;展示层想要精确值用 raw_data。

**M3 单飞+等待者合并** —— 手动/后台并发各 1、每账号等待者上限 16、队列与刷新各 120s。**为什么**:上游配额接口按账号计数,并发打只会浪费与限流;等待者合并让「连点十次」=一次请求十人共享。**不这样会怎样**:刷新风暴触发上游限流,反而拖慢所有账号。**失效条件**:等待者满 16 后新请求按队列等待 120s 后失败——极端并发下宁可报错不排队。**影响面**:前端刷新按钮防抖可简化(后端已合并);23 篇 CLI 走同一调度器。

**M4 free 必须「确认过」** —— `has_confirmed_free_subscription` 要求查询成功过且无到期时间。**为什么**:免费态是「查过才知道」的事实,不是「查不到就当免费」的默认;误标 free 会影响展示与策略。**失效条件**:上游结构变化导致 `subscription_query_last_success_at` 长期不更新——free 判定退化为「未知」。**影响面**:账号筛选与计划徽标。

**M5 导入后重激活是「尽力而为」** —— docstring 直述三点:为什么要(避免运行中用旧凭证)、失败怎么办(只记日志)、不打断导入结果。**为什么**:导入已成功,重激活只是把运行态对齐;若因重激活失败报错,用户会以为导入失败而重复导入。**影响面**:03 篇 A11;切号副作用( Hermes/OpenCode/OpenClaw 投影)在 switch_account_managed 内。

**M6 多键名兼容解析是迁移缓冲带** —— ResetCredit 解析接受 4-5 组键名别名。**为什么**:上游字段命名在历史版本间变过;兼容层让老数据/新数据都能解析。**失效条件**:别名清单停止维护后新字段名会被静默丢弃(解析不出→字段缺省)。**影响面**:新增字段别名进 `parse_reset_credit_record` 的键名表。

### 2.5 开发实现图

```mermaid
flowchart LR
    subgraph TRIG[触发源]
        M[手动刷新] --> SCH
        IMP[导入排程(03)] --> SCH
        WAK[唤醒(22)] --> SCH
    end
    SCH[codex_quota_refresh_scheduler<br/>手动/后台并发各 1<br/>待处理 16/等待者 16/120s×2] --> UP[(上游 ChatGPT 接口<br/>bearer+account-id)]
    UP --> NORM[codex_quota.rs 归一化<br/>ceil 余量/分钟/重置]
    NORM --> W[write_quota_error 分类]
    W -->|成功| SAVE[(账号文件配额字段)]
    W -->|本地类| KEEP[缓存保留/错误清理]
    W -->|上游类| ERR[(错误标记 code+ts)]
    SAVE & KEEP & ERR --> UI[列表/自动切换(22)]
```

- **前提**:账号凭据有效;调度槽可用。
- **分支**:单飞/等待;成功/本地错/上游错。
- **终点**:账号文件是唯一权威,UI 与切换只读它。

### 2.6 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| `CodexAuthMode`/账号种类判定 | 21 篇 eligible、10 篇 upsert 清场、25 篇导入分支 |
| `write_quota_error` 分类清单 | `is_local_proxy_error` 与 21 篇 `is_prerequisite_error` 同步 |
| 归一化 ceil 语义 | 22 篇阈值与展示 |
| scheduler 常量 | 前端防抖假设、CLI 超时(15 篇 120s 同源) |
| 重激活副作用 | `switch_account_managed` 内投影链(23/24 篇) |

**本篇未覆盖**:`codex_quota_refresh_scheduler.rs` 内部函数体(常量与入口已证 `[源码未确认]`);codex_quota.rs 其余 2000 行(订阅查询/窗口拉取细节,按需展开);wakeup scheduler(22 篇);配额历史库(50 篇数据目录)。

---

## 3. 证据、缺口与源码索引

- **已回核**:`src-tauri/src/models/codex.rs` 14-37、195-259(21 篇)、787/835/840;`src-tauri/src/modules/codex_quota.rs` 71-100、126-172、228-286、318-408、2046-2054、2503-2552;`src-tauri/src/modules/codex_quota_refresh_scheduler.rs` 16-27、79/89/115 签名;`codex_account_runtime_switch.rs` 818-850。
- **`[推断]`**:「agent identity/web session 是凭据形态判定而非 auth_mode 变体」来自枚举只有两态而判定函数有三个的事实组合。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`src-tauri/src/models/codex.rs:15:CodexAuthMode;29:CodexApiProviderMode;198:CodexAccount;787:is_api_key_auth`;`src-tauri/src/modules/codex_quota.rs:156:write_quota_error;228:normalize_remaining_percentage;283:has_confirmed_free_subscription;376:parse_reset_credit_record;2049:refresh_account_quota_background`;`src-tauri/src/modules/codex_quota_refresh_scheduler.rs:21:常量组;79:refresh_account;89:refresh_account_background`;`src-tauri/src/modules/codex_account_runtime_switch.rs:821:reactivate_if_imported_matches_current`。
- **关联**:03(导入链)、21(代理资格)、22(唤醒与自动切换)、10(存储)。

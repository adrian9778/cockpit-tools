# Codex 唤醒调度与配额刷新

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:唤醒任务的**调度核心**(五种时刻规划/运行标记/作用域取消/启动触发)、唤醒执行与配额刷新的衔接、**自动切换判定链**(双阈值/候选择优)、唤醒历史存储与前端刷新调度;任务模型文件与网关执行流内部标注未读。**不覆盖**:配额数据语义与刷新单飞(20 篇)、托盘/切号执行(23 篇)、Antigravity 侧平行件(31 篇关联)。

## 0. 结论速览

### 0.1 这项能力现在能做什么

用户可以给 Codex 账号建「唤醒任务」:每天/每周/每 N 小时/配额重置时刻,自动唤醒一次(刷新配额、必要时**自动切号**)。调度器保证同一任务不会并发跑两次、任务被删或禁用时运行中的执行会被取消、GUI 重启后自动补触发到期的任务;当前账号余量跌破阈值时,按「短周期窗口/周窗口」双阈值从监控范围内择优切换。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 五种调度类型:`daily`(每日时刻,向后搜 7 天)/`weekly`(周几+时刻,14 天)/`interval`(小时间隔,默认 4h)/`quota_reset`(重置时刻)/`startup`(一次性) | `src-tauri/src/modules/codex_wakeup_scheduler.rs` · `calculate_next_run_at` `+0` |
| 2 | 同任务防并发:`RUNNING_TASKS` HashSet 标记;另设 `ACTIVE_RUN_SCOPES` 记录运行作用域,任务被删/禁用即取消 | 同文件 · `mark_running` `+0`、`cancel_disabled_tasks` `+0` |
| 3 | 锁中毒自恢复:「检测到锁中毒,继续使用恢复数据」后 `into_inner`——调度不因 panic 链死掉 | 同文件 · `lock_or_recover` `+0` |
| 4 | 唤醒内配额刷新限时 **60 秒**;主窗口重置后 **30 秒**复检(`PRIMARY_RESET_RECHECK_DELAY`) | 同文件 · 常量组 `+0`(15-16) |
| 5 | 自动切换**三重门禁**:托盘布局禁用平台不切;原子标志单飞;当前账号不在监控范围不切 | `codex_account_mutations_quota.rs` · `pick_auto_switch_target_if_needed` `+0`(1055-1146) |
| 6 | 双阈值语义:窗口 ≥7 天(分钟 ≥10079)用周阈值,否则用短周期阈值;无窗口信息时按键名兜底 | 同文件 · `quota_metric_threshold` `+0`(877-895,注释「Match the existing quota-label tolerance」) |
| 7 | 候选择优在**监控范围内**进行,候选为空时明确告警「命中阈值但没有可切换候选账号」而不是乱切 | 同文件 · `pick_auto_switch_target_if_needed` `+46~+80` |
| 8 | 前端另有轻量 tick 调度器管「界面打开时的当前账号自动刷新」,与后端唤醒相互独立 | `src/utils/autoRefreshScheduler.ts` · `createAutoRefreshScheduler` `+0` |

---

## 1. 生产视角

**小结**:用户视角是「设置页建任务 → 到点自动执行 → 账号在低余量时被换上」;失败与取消全部有明确行为。

### 1.1 参与者、真实入口与前置条件

| 上游能力 | 经过本层的动作 | 用户可见承诺 |
|---|---|---|
| 唤醒任务设置页 | 建/改/删任务(daily/weekly/interval/quota_reset/startup) | 同一任务绝不并发跑;删任务时运行中的会停 |
| 到点执行 | 唤醒→配额刷新(60s 上限) | GUI 重启后到期的任务会被补触发 |
| 自动切换开关 | 低余量判定+切换 | 只在监控范围内选目标;平台被托盘禁用时不切 |
| 历史记录 | 唤醒/切换历史落盘 | 旧格式后台迁移,迁移失败历史照读 |

**前置条件**:任务启用(`run_enabled_tasks_now` 只跑启用项);自动切换需配置开启且监控范围非空。

### 1.2 生产主流程图

```mermaid
flowchart TD
    T[到点: daily/weekly/interval/quota_reset/startup] --> D{任务已启用且未在运行?}
    D -->|否| SKIP[跳过: 去重/禁用]
    D -->|是| RUN[标记运行中→执行唤醒]
    RUN --> Q[配额刷新 60s 上限]
    Q --> A{自动切换开启?}
    A -->|否| DONE[记录历史,结束]
    A -->|是| G1{平台在托盘被禁用?}
    G1 -->|是| DONE
    G1 -->|否| G2{当前账号在监控范围?}
    G2 -->|否| DONE
    G2 -->|是| T1{任一窗口余量破阈值?<br/>短周期阈值/周阈值}
    T1 -->|否| DONE
    T1 -->|是| C[监控范围内择优候选]
    C -->|有| SW[切换到目标账号]
    C -->|无| WARN[告警: 命中阈值但无候选]
    SW --> DONE
```

- **前提**:任务启用;自动切换需开且范围非空。
- **分支**:调度五种;门禁三层;候选有无两路。
- **终点**:历史落盘;切换后运行态对齐(20 篇 M5 重激活语义)。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出 | 失败时 |
|---|---|---|---|---|
| 时刻规划 | 任务 schedule | 五类型分别算下次运行 | next_run_at | daily 无时刻→None(不调度) |
| 到点执行 | task_id | 标记→刷新→自动切换判定 | 历史+可能的新当前账号 | 锁中毒用恢复数据继续 |
| 阈值判定 | 配额指标 | 周窗口≥10079 分钟→周阈值 | 是否切换 | 无指标→不动 |
| 候选择优 | 监控账号集 | build_switch_candidate→pick_best | 目标账号 | 空集→告警不切 |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到/日志 | 底层 |
|---|---|---|
| 同一任务双触发 | 第二次跳过(无重复执行) | `mark_running` 返回 false |
| 任务执行中被删除 | 运行作用域被取消 | `cancel_disabled_tasks` |
| 上次执行 panic 过 | 调度照常(用恢复数据) | `lock_or_recover` |
| 周窗口与短窗口阈值不同 | 各按各的阈值判定 | `quota_metric_threshold` 分钟判定 |
| 所有候选都没余量 | 「命中阈值但没有可切换候选账号」告警 | 候选空分支 |
| 平台在托盘布局被禁用 | 不自动切 | 门禁 ① |

**边界与非目标**:唤醒不做无任务的空转;自动切换不切出监控范围;quota_reset 类时刻由上游重置时间推导;本篇不含切号执行内部(23 篇)。

### 1.5 一次真实操作示例

**主例:每天 09:00 唤醒 + 低余量自动切换**

1. 用户建任务「每日 09:00」并开启自动切换(短周期阈值 20%、周阈值 10%,范围=全部账号)。
2. 次日 09:00 调度器算出时刻命中 → 标记运行 → 执行唤醒 → 配额刷新(60 秒上限)完成。
3. 自动切换判定:当前账号短周期余量 15% < 20% → 命中;在监控范围内选余量最高的候选账号。
4. 执行切换(23 篇链路),记录切换历史;当前账号的运行态(出口/实例注入)随切号对齐。
5. 用户看到:账号列表当前账号变更、历史页多一条唤醒+切换记录。

**失败对照**:范围内所有候选账号余量都不足(或都被排除) → 日志「当前账号命中阈值 (short_cycle<=20%, weekly<=10%),但没有可切换候选账号」,当前账号保持不变——**宁可不动也不切到一个马上也会枯竭的账号**。

---

## 2. 开发视角

**小结**:调度器三张静态表(标志/运行集/作用域)保证并发正确性;判定链在 mutations_quota 的 GUI/core 平行实现。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 调度核心 | `src-tauri/src/modules/codex_wakeup_scheduler.rs` · `calculate_next_run_at` `+0`(197)、`mark_running` `+0`(237)、`cancel_disabled_tasks` `+0`(256)、`run_task_now` `+0`(284)、`run_enabled_tasks_now` `+0`(473)、`trigger_startup_tasks_if_needed` `+0`(566)、`ensure_started` `+0`(681)、`lock_or_recover` `+0`(30) | 766 行 |
| 任务模型 | `src-tauri/src/modules/codex_wakeup.rs`(任务/状态) | 本篇只登记,内部未逐行读 |
| 执行衔接 | 同目录 `codex_wakeup_confirmation.rs`、`codex_wakeup_run_store.rs` | 未逐行读 `[源码未确认]` |
| 自动切换 | `src-tauri/src/modules/codex_account_mutations_quota.rs` · `pick_auto_switch_target_if_needed` `+0`(1055)、`quota_metric_threshold` `+0`(877)、`build_switch_candidate` `+0`(932)、`pick_best_candidate` `+0`(965)、`run_quota_alert_if_needed` `+0`(1148);core 平行版 `crates/cockpit-core/src/modules/codex_account_core_mutations_quota.rs` · `pick_auto_switch_target_if_needed` `+0`(654) | CLI 用 core 版(无托盘门禁) |
| 历史存储 | `src-tauri/src/modules/wakeup_history_store.rs` · `read_available` `+0`、`track_read` `+0`、`wakeup` `+0`(93) | 迁移跟踪与 13 篇同型 |
| 前端调度 | `src/utils/autoRefreshScheduler.ts` · `createAutoRefreshScheduler` `+0`(62);`src/hooks/useAutoRefresh.ts` · `setupAutoRefresh` `+0`(331) | tick+并发上限 |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 |
|---|---|---|---|---|
| W1 | `ensure_started` `+0`(681,启动/事件后调用点) | 触发 | `trigger_startup_tasks_if_needed` `+0`(566) | STARTUP_TRIGGERED 标志防重;startup 类任务即刻执行 |
| W2 | 定时循环(调度器内部) | 判定 | `calculate_next_run_at` `+0` | 五类型分派(197-236);daily 7 天/weekly 14 天搜索窗 |
| W3 | 到点 | 执行 | `run_task_now`/`run_enabled_tasks_now` `+0` | mark_running 去重→scope 登记→执行→unmark |
| W4 | 唤醒体内 | 刷新 | 20 篇调度器 `refresh_account*` | 60s 超时(`WAKEUP_QUOTA_REFRESH_TIMEOUT`) |
| W5 | 刷新后 | 判定 | `pick_auto_switch_target_if_needed` `+0` | 三重门禁→阈值→候选(1055-1146) |
| W6 | 命中 | 切换 | `switch_account_managed`(23 篇) | CodexAutoSwitchSelection{current_id,target_id} |
| W7 | 各处读历史 | 读 | `read_available` `+0` | 迁移中照读可用行+后台续迁(track_read 62-91) |

### 2.3 字段、转换、状态、持久化

| 数据 | 结构 | 锚点 | 存储 |
|---|---|---|---|
| 任务 | `CodexWakeupTask{id, schedule{kind,daily_time,weekly_time,weekly_days,interval_hours}, last_run_at, created_at,…}` | `calculate_next_run_at` `+0` 使用面 | 任务状态文件(codex_wakeup.rs) |
| 运行态 | RUNNING_TASKS/ACTIVE_RUN_SCOPES(内存) | 静态组(9-16) | 不落盘,重启即清 |
| 切换结果 | `CodexAutoSwitchSelection{current_id, target_id}` | GUI 1052 | 供执行方 |
| 历史 | HistoryRow(id,timestamp)+迁移跟踪 | `wakeup_history_store.rs` | JSON 历史+后台迁移 |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 运行集与作用域分离** —— `RUNNING_TASKS`(HashSet,防重)与 `ACTIVE_RUN_SCOPES`(HashMap,可取消)是两张表。**为什么**:防重只需要「在不在跑」;取消需要「拿什么取消」(scope 句柄)。合一会让防重检查背上取消语义。**不这样会怎样**:要么取消不了运行中的任务,要么防重判断被取消逻辑污染。**失效条件**:进程重启后内存态清空——进行中的执行确实终止(进程没了),无残留。**影响面**:任务删除/禁用路径必须调 `cancel_disabled_tasks`。

**M2 锁中毒恢复而非崩溃** —— `lock_or_recover` 全部静态锁经它访问。**为什么**:某次持锁 panic 会毒化 Mutex;调度器是常驻循环,毒化等于永久停摆——「继续用恢复数据」比死掉好。**代价**:中毒瞬间可能读到不一致集合,但集合只用于去重/取消,自愈。**影响面**:调度器所有静态状态的访问纪律。

**M3 双阈值按窗口长度选择** —— 注释:「Match the existing quota-label tolerance for a weekly window」(与配额标签的容差一致)。**为什么**:周窗口天然比 5 小时窗口更耐低余量,同阈值会让周窗口过早切换;用户配置两个阈值分别对应。**不这样会怎样**:周窗口账号被频繁误切。**影响面**:阈值命名(short_cycle/weekly)进告警文案;改判定必须同步文案括号里的说明。

**M4 自动切换三重门禁的顺序** —— 托盘禁用→单飞→范围。**为什么**:平台禁用是「用户明确不想让 Codex 自动化」的信号,优先级最高;单飞防抖;范围是用户划定的安全边界。**不这样会怎样**:托盘隐藏的账号被悄悄切上,用户困惑「谁动了我的账号」。**失效条件**:core 版(CLI)无托盘门禁——CLI 场景无托盘,合理;但语义差异要记住。**影响面**:GUI/core 平行实现的行为差异清单。

**M5 候选空时「不动+告警」** —— 命中阈值但无候选只告警。**为什么**:切到一个同样枯竭的账号比留在当前账号更糟(至少当前账号的重置时间已知)。**影响面**:阈值配置界面应提示「范围内至少保留一个有余量账号」;22 篇告警键。

**M6 前后端双调度器各自管各的** —— 后端唤醒管全局定时任务;前端 `autoRefreshScheduler` 管界面打开时的当前账号轮询(带并发上限与 tick 合并)。**为什么**:界面刷新要贴 UI 生命周期(页面关了就停),全局唤醒要贴任务生命周期;合一会让任一侧拿到错误的生命周期。**影响面**:区分「为什么没刷新」时先看是哪一层调度器(44 篇日志键)。

### 2.5 开发实现图

```mermaid
flowchart LR
    subgraph SCHED[codex_wakeup_scheduler]
        ENS[ensure_started<br/>启动触发] --> CALC[calculate_next_run_at<br/>daily/weekly/interval/quota_reset/startup]
        CALC --> RUN[run_task_now<br/>mark_running 去重]
        RUN --> SCOPE[ACTIVE_RUN_SCOPES<br/>可取消]
        SCOPE --> CANCEL[cancel_disabled_tasks]
    end
    RUN --> Q[配额刷新 60s<br/>20 篇单飞调度器]
    Q --> AS{自动切换}
    AS --> G[三重门禁: 托盘禁用/单飞/范围] --> T[双阈值判定<br/>周窗口≥10079min→weekly 阈值]
    T --> CAND[pick_best_candidate<br/>监控范围内择优]
    CAND --> SW[switch_account_managed(23)]
    SW & Q --> HIST[(唤醒/切换历史<br/>迁移中照读)]
```

- **前提**:任务启用;调度循环已 start。
- **分支**:五类型时刻;门禁三层;候选有无。
- **终点**:历史+可能的新当前账号;无任务空转不存在。

### 2.6 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| schedule.kind 新类型 | `calculate_next_run_at` 分支 + 任务编辑 UI + 迁移兼容 |
| 阈值语义 | GUI/core 两份、告警文案括号说明、20 篇 ceil 归一化 |
| 门禁顺序 | core 版无托盘门禁的差异记录;CLI 行为预期 |
| RUNNING/SCOPE 结构 | `lock_or_recover` 纪律;取消路径完整 |
| 历史迁移 | 与 13 篇 maintenance 纪律同源,改一处三处同步 |

**本篇未覆盖**:`codex_wakeup.rs` 任务模型内部、`codex_wakeup_confirmation.rs`/`codex_wakeup_run_store.rs`(执行确认与运行存储 `[源码未确认]`);切换执行内部(23 篇);Antigravity 侧唤醒(`antigravity_wakeup_quota_refresh.rs`/`antigravity_wakeup_store.rs`,31 篇)。

---

## 3. 证据、缺口与源码索引

- **已回核**:`codex_wakeup_scheduler.rs` 10-45、190-260、284/473/566/681 签名;`codex_account_mutations_quota.rs` 874-1146;core `codex_account_core_mutations_quota.rs` 467-737;`wakeup_history_store.rs` 全文 193 行。
- **`[推断]`**:「重启后进行中执行终止且无残留」由内存态特性推断;「quota_reset 由上游重置时间推导」由类型名与 `quota_reset_timing` 推断。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`src-tauri/src/modules/codex_wakeup_scheduler.rs:15:常量组;30:lock_or_recover;197:calculate_next_run_at;237:mark_running;256:cancel_disabled_tasks;284:run_task_now;473:run_enabled_tasks_now;566:trigger_startup_tasks_if_needed;681:ensure_started`;`src-tauri/src/modules/codex_account_mutations_quota.rs:877:quota_metric_threshold;1055:pick_auto_switch_target_if_needed;1148:run_quota_alert_if_needed`;`crates/cockpit-core/src/modules/codex_account_core_mutations_quota.rs:470:quota_metric_threshold;654:pick_auto_switch_target_if_needed`;`src-tauri/src/modules/wakeup_history_store.rs:48:read_available;93:wakeup`;`src/utils/autoRefreshScheduler.ts:62:createAutoRefreshScheduler`。
- **关联**:20(配额数据/单飞)、23(切号执行)、13(迁移纪律)、44(日志键)。

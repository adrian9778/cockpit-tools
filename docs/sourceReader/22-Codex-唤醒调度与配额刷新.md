# Codex 唤醒调度与配额刷新(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:Codex 唤醒任务的调度核心(时刻规划、运行标记、作用域)、唤醒执行常量与退避、历史记录、前端命令面;Antigravity 侧唤醒只列平行件。wakeup 网关与执行流内部为 `[源码未确认]`。

## 0. 结论速览

### 0.1 现在做什么

配额用完的 Codex 账号,可以在其配额窗口重置时刻被自动「唤醒」刷新——调度器按账号的小时/周重置时间计算下次唤醒时刻,支持主窗口/副窗口过滤、延迟等待、账号池模式;唤醒执行带指数退避与取消语义;历史落库可查。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 调度器四个全局态:`STARTED`/`RUNNING_TASKS`/`ACTIVE_RUN_SCOPES`/`STARTUP_TRIGGERED`(OnceLock<Mutex> 保启动单次) | `src-tauri/src/modules/codex_wakeup_scheduler.rs` · 行 11-14 |
| 2 | 两个硬超时:配额刷新 60s(`WAKEUP_QUOTA_REFRESH_TIMEOUT`)、主窗口重置后复查 30s(`PRIMARY_RESET_RECHECK_DELAY`) | 同文件 · 行 15-16 |
| 3 | 时刻规划核心 `quota_reset_timing`:按任务的 `quota_reset_window`(either/primary_window/secondary_window)过滤小时/周重置时间;到期取 max、未来取 min;带延迟时维护 `QuotaResetPlan{account_id, primary, reset_at}` | 同文件 · `struct QuotaResetTiming` `+0`(行 69)、`quota_reset_timing` `+0~+76`(行 75) |
| 4 | 池模式:任务可标记 `use_api_service_pool`,账号列表改从 `codex_local_access::configured_active_pool_member_ids()` 读,并按 `is_pool_wakeup_account` 过滤 | 同文件 · `quota_reset_timing +7~+17、+32~+36` |
| 5 | 「已知重置已过、任务还在延迟等待」时,保留旧计划允许配额刷新换出下一窗口(代码注释直述该语义) | 同文件 · `quota_reset_timing +54~+60`(retained 过滤) |
| 6 | 运行互斥:任务级 `mark_running`/`unmark_running`(HashSet),作用域级 `ActiveRunScope`(HashMap) | 同文件 · `mark_running` `+0`(行 237)、`unmark_running` `+0`(行 242)、`struct ActiveRunScope` `+0`(行 247) |
| 7 | 唤醒执行常量面:流式路径、模型拉取路径、默认尝试次数、退避基数/上限、客户端网关轮询间隔与轮次、取消消息与作用域 | `src-tauri/src/modules/wakeup.rs` · `STREAM_PATH` `+0`(行 11)~`WAKEUP_CANCEL_SCOPES` `+0`(行 23) |
| 8 | 历史持久化:`wakeup_history.sqlite`(13 篇全景)经 `wakeup_history_store.rs`/`wakeup_history.rs`;前端可清空 | `src-tauri/src/modules/wakeup_history_store.rs`(文件清单);命令 `codex_wakeup_clear_history` |
| 9 | 前端命令面 4 条:`codex_wakeup_get_pool_accounts`/`cancel_scope`/`release_scope`/`clear_history` | `src/services/codexWakeupService.ts:337` 等 invoke 枚举 |
| 10 | Antigravity 平行件:`antigravity_wakeup_{store,quota_refresh}.rs`,后者有 `schedule(app, ids)` 排程入口 | `src-tauri/src/modules/antigravity_wakeup_quota_refresh.rs` · `schedule` `+0`(行 35) |

## 1. 生产视角

### 1.1 用户能看到什么

- 在 Codex 唤醒设置里创建任务:选账号(或加入 API 服务池)、选重置窗口(小时/周/两者)、设延迟分钟;任务到点自动执行唤醒刷新。
- 唤醒历史页可看每次执行与结果,可清空历史。
- 池账号成员变化会反映到唤醒任务的账号集合;取消作用域后任务不再执行该范围。
- 后台刷新失败受 60s 超时保护,不会永久挂起。

### 1.2 生产流程图

```mermaid
flowchart TD
    A[启动应用/任务变更] --> B[调度器启动标记 STARTED<br/>STARTUP_TRIGGERED 防重]
    B --> C[对每个任务算 quota_reset_timing]
    C --> D{有到期 due?}
    D -->|是| E[mark_running 领任务锁<br/>记 ActiveRunScope]
    E --> F[执行唤醒: 流式请求+退避重试<br/>60s 配额刷新超时]
    F --> G[写 wakeup_history.sqlite]
    G --> H[unmark_running + 释放作用域]
    D -->|否| I[记录 next 最早未来时刻<br/>sleep 到点]
    C -->|池模式| J[从 local_access 读活跃池成员]
    K[用户取消] --> L[codex_wakeup_cancel_scope<br/>WAKEUP_CANCEL_SCOPES 标记]
```

- 前提:账号有配额窗口数据;任务未被删除。
- 分支:窗口过滤三种;池/显式账号两模式;到期/未来两类时刻。
- 终点:刷新完成入历史;取消立即生效。

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 调度静态与常量 | `src-tauri/src/modules/codex_wakeup_scheduler.rs` · 行 11-16 |
| 时刻规划 | 同文件 · `quota_reset_timing` `+0`(行 75)、`calculate_next_run_at` `+0`(行 197)、`parse_time_to_minutes` `+0`(行 43)、`build_local_datetime` `+0`(行 56) |
| 运行标记 | 同文件 · `started_flag` `+0`(行 18)、`mark_running` `+0`(行 237)、`unmark_running` `+0`(行 242)、`active_run_scopes` `+0`(行 252)、`lock_or_recover` `+0`(行 30,锁中毒恢复) |
| 任务模型 | `src-tauri/src/modules/codex_wakeup.rs` · `QuotaResetPlan`(调用点 `+2`)、`is_pool_wakeup_account`(调用点 `+35`)、`CodexWakeupTask`/`schedule`(字段访问点 `+7~+38`) |
| 执行常量 | `src-tauri/src/modules/wakeup.rs` · `DEFAULT_ATTEMPTS` `+0`(行 14)、`BACKOFF_BASE_MS`/`BACKOFF_MAX_MS` `+0`(行 15-16)、`CLIENT_GATEWAY_POLL_INTERVAL_MS` 等 `+0`(行 18-21)、`WAKEUP_CANCELLED_MESSAGE`/`WAKEUP_CANCEL_SCOPES` `+0`(行 22-23) |
| 任务状态 | `src-tauri/src/modules/codex_wakeup_task_state.rs`、`codex_wakeup_run_store.rs`、`codex_wakeup_confirmation.rs`(文件清单,内部未读) |
| 历史 | `src-tauri/src/modules/wakeup_history_store.rs`、`wakeup_history.rs`、`wakeup_history.sqlite`(13 篇) |
| 网关 | `src-tauri/src/modules/wakeup_gateway.rs`(未读 `[源码未确认]`) |
| 前端 | `src/services/codexWakeupService.ts:337`(`codex_wakeup_get_pool_accounts`)等 4 命令 |
| Antigravity 平行件 | `src-tauri/src/modules/antigravity_wakeup_quota_refresh.rs` · `schedule` `+0`(行 35)、`src-tauri/src/modules/antigravity_wakeup_store.rs` |

### 2.2 真实数据流(自然语言)

调度器启动时把 `STARTED` 置位(`STARTUP_TRIGGERED` 保证只触发一次启动扫描)。对每个唤醒任务调 `quota_reset_timing`:先决定账号集合——任务若开了 `use_api_service_pool`,从 local access 的活跃池成员拿账号并按池唤醒资格过滤,否则用任务显式账号;再按任务的窗口设置决定看小时重置(`primary_window`)还是周重置(`secondary_window`)还是都看;对每个账号取 `quota.hourly_reset_time`/`weekly_reset_time`,加上任务的延迟分钟数后,已过期的取最大值作为 `due`(意味着可以立刻补跑),未过期取最小值作为 `next`(最近一次未来唤醒)。有一个细腻的保留逻辑:如果任务配置了延迟且已知重置时刻已经过去,允许用刚刷新出来的新窗口替换旧计划——注释明说这是为了「任务还在等待延迟时,配额刷新可以换出下一窗口」。执行时 `mark_running` 抢互斥、登记 `ActiveRunScope`,唤醒本体按 `src-tauri/src/modules/wakeup.rs` 的常量走流式请求,失败按指数退避重试(基数/上限可查),全程受 60s 配额刷新超时与取消作用域控制;完成后写历史库并释放标记。

### 2.3 开发实现图

```mermaid
sequenceDiagram
    participant S as 调度器(scheduler.rs)
    participant T as 任务定义
    participant A as 账号库(quota 窗口)
    participant X as 唤醒执行(wakeup.rs)
    participant H as 历史库
    S->>T: 逐任务读取
    T->>A: 池模式→local_access 池成员 / 显式账号
    A-->>T: hourly/weekly reset_time
    T-->>S: QuotaResetTiming{plan, due, next}
    alt due 到期
        S->>S: mark_running + ActiveRunScope
        S->>X: 执行(流式+退避, 60s 上限, 可取消)
        X-->>S: 完成/失败
        S->>H: 记录
        S->>S: unmark_running
    else 仅 next
        S->>S: sleep 至最早未来时刻
    end
```

### 2.4 常量表

| 常量 | 值 | 位置 | 含义 |
|---|---|---|---|
| `WAKEUP_QUOTA_REFRESH_TIMEOUT` | 60s | `codex_wakeup_scheduler.rs:15` | 配额刷新上限 |
| `PRIMARY_RESET_RECHECK_DELAY` | 30s | `:16` | 主窗口重置后复查 |
| `quota_reset_window` 默认 | `"either"` | `quota_reset_timing +23~+25` | 未配置时两窗口都看 |
| `DEFAULT_ATTEMPTS` | outline 可查 | `src-tauri/src/modules/wakeup.rs:14` | 唤醒尝试次数 |
| `BACKOFF_BASE_MS`/`BACKOFF_MAX_MS` | `src-tauri/src/modules/wakeup.rs` | 行 15-16 | 退避参数 |
| `CLIENT_GATEWAY_POLL_INTERVAL_MS`/`MAX_POLL_ROUNDS`/`UPSTREAM_RETRY_DELAY_MS`/`SLOW_ATTEMPT` | `src-tauri/src/modules/wakeup.rs` | 行 18-21 | 网关轮询 |

## 3. 证据、缺口与源码索引

- 已回核:`src-tauri/src/modules/codex_wakeup_scheduler.rs` 行 1-20、69-152 函数体全文;`src-tauri/src/modules/wakeup.rs` 常量区(行 11-23);前端命令枚举;文件清单与行数。
- `[源码未确认]`:`calculate_next_run_at` 函数体、`src-tauri/src/modules/wakeup_gateway.rs`、`src-tauri/src/modules/codex_wakeup.rs` 任务结构全貌、`wakeup_history_store.rs` schema、Antigravity 平行件内部。
- `[推断]`:due 取 max/next 取 min 的动机(补跑最晚过期窗口 vs 最早未来唤醒)。
- `[待运行验证]`:实际唤醒触发与取消时序。
- 源码索引:`src-tauri/src/modules/codex_wakeup_scheduler.rs:11:STARTED;75:quota_reset_timing;197:calculate_next_run_at;237:mark_running;247:ActiveRunScope`;`src-tauri/src/modules/wakeup.rs:11:常量区`;`src-tauri/src/modules/antigravity_wakeup_quota_refresh.rs:35:schedule`;`src/services/codexWakeupService.ts:337:get_pool_accounts`。
- 关联:20(配额写入)、21(代理/池)、13(wakeup_history.sqlite)、34(provider 矩阵)。

# 证据索引 — 22 Codex 唤醒调度与配额刷新(重写)
基准 adrian@b5024ba9;核实 2026-11-28;已确认。

## codex_wakeup_scheduler.rs(766 行)
- 常量(15-16): WAKEUP_QUOTA_REFRESH_TIMEOUT=60s;PRIMARY_RESET_RECHECK_DELAY=30s
- 静态(10-14,31-33): STARTED/STARTUP_TRIGGERED 标志;RUNNING_TASKS HashSet;ACTIVE_RUN_SCOPES HashMap<task_id, ActiveRunScope{scope,automatic}>
- lock_or_recover(35-45): 锁中毒→log「检测到锁中毒,继续使用恢复数据」+into_inner
- calculate_next_run_at(197-236): schedule.kind 分派——daily(daily_time 分钟,向后搜 7 天)/weekly(weekly_time+weekly_days,14 天)/interval(interval_hours default 4,last_run_at+interval)/quota_reset(quota_reset_timing)/startup(None,一次性)
- mark_running/unmark_running(238-250): HashSet 去重;ActiveRunScope(252-255);cancel_disabled_tasks(256+): 任务消失/禁用→取消其 scope
- run_task_now(284)/run_enabled_tasks_now(473)/trigger_startup_tasks_if_needed(566)/ensure_started(681)
- 关联文件: codex_wakeup.rs(任务/状态模型)、codex_wakeup_confirmation.rs、codex_wakeup_run_store.rs、dispatch_tests(554 行)

## 自动切换 codex_account_mutations_quota.rs(GUI)+core 平行版
- pick_auto_switch_target_if_needed(GUI 1055-1146): ①tray_layout::is_platform_enabled("codex") 门禁(1057)②CODEX_AUTO_SWITCH_IN_PROGRESS swap 单飞(1061)③cfg.codex_auto_switch_enabled④primary/secondary 阈值 normalize+account_scope_mode→monitored ids⑤current 不在范围跳过(1096)⑥metrics 空→None⑦any metric_crossed_threshold→找候选⑧候选空 warn「当前账号命中阈值 (short_cycle<={}%, weekly<={}%),但没有可切换候选账号」(1132)⑨pick_best_candidate→CodexAutoSwitchSelection{current_id,target_id}(1138);core 版(654-737)无托盘门禁,返回 CodexAccount
- quota_metric_threshold(877-895 GUI/470-488 core): window_minutes>=7*24*60-1→周窗口用 secondary;否则 primary;key 兜底 primary_window/secondary_window;注释「Match the existing quota-label tolerance for a weekly window」
- 配套: CodexSwitchCandidate(925)/build_switch_candidate(932)/pick_best_candidate(965)/build_quota_alert_cooldown_key(988)/run_quota_alert_if_needed(1148)

## 唤醒历史存储 wakeup_history_store.rs
- HistoryRead{records, migration_pending, migration_error}(12-16);track_read(62-91): 迁移中重调度、错误记录、retry 清错;schedule_tracked→background_maintenance(24-42)——与 13 篇同型的迁移跟踪
- wakeup/daily_checkin/switches 三个 HistoryStore 工厂(93-111)

## 前端刷新调度
- src/utils/autoRefreshScheduler.ts: createAutoRefreshScheduler(62)/AutoRefreshSchedulerTask(1)/DEFAULT_MAX_CONCURRENT/DEFAULT_TICK_MS;useAutoRefresh.ts setupAutoRefresh(331)——前端当前账号自动刷新 tick 调度
- 与后端唤醒独立:前端管「界面打开时的轻量刷新」,后端管「GUI 全局定时唤醒」

## 关联
- 20 篇: refresh_account_* 调度器单飞;唤醒任务执行里调 quota 刷新(60s 超时)
- reset credit 前端 5-7h 抖动(codexResetCreditLoader)是**配额历史缓存**刷新,非唤醒调度(21 篇证据)

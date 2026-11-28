# 证据索引 — 20 Codex 账号体系与配额同步(重写)
基准 adrian@b5024ba9;核实 2026-11-28;已确认。

## 账号模型 src-tauri/src/models/codex.rs
- CodexAuthMode(14-19): {OAuth, Apikey} lowercase;default OAuth
- CodexApiProviderMode(29-32): {OpenaiBuiltin, Custom} snake_case;default OpenaiBuiltin
- CodexAccount(198-388,21 篇已读前段): id/email/auth_mode/openai_api_key/api_base_url/api_provider_*/api_model_catalog/api_model_mappings/api_wire_api/api_auth_scheme/api_supports_vision/api_instance_access_mode(DeepSeek gateway|direct)/api_image_generation_*/bound_oauth_*/egress_proxy_*(21 篇)/upstream_grok_account_id
- 判定函数: is_api_key_auth(787)/is_agent_identity_auth(835)/is_web_session_auth(840)/is_pending_oauth_account(10 篇引用)
- CodexAccountSummary(553)/CodexTokens(392)
- core 版: CodexAuthMode:14/is_api_key_auth:344/new:279/new_api_key:316

## 配额语义 src-tauri/src/modules/codex_quota.rs
- write_quota_error(156-172) docstring(154-155):「Local infrastructure failures leave both cached quota and any genuine upstream error untouched」:is_local_proxy_error(126 起,preflight 错误复用+PROXY_RUNTIME_LIMIT 等)且旧错误也是本地→清空 return true;本地且旧错误非本地→false 不动;真上游错误→写 CodexQuotaErrorInfo{code=[error_code:] 提取(93-100),message 截断 HTTP_ERROR_BODY_DISPLAY_MAX_CHARS(73),timestamp}
- 归一化: normalize_remaining_percentage(228-238)=(100-used).ceil() 保留正分数余量「Integer reserve thresholds retain their exact boundary under ceil」;normalize_window_minutes(240-246)=(s+59)/60;normalize_reset_time(248)
- free 判定(276-280): plan_type==free && subscription_missing_or_expired;has_confirmed_free_subscription(283-286): subscription_query_last_success_at 有 && active_until 无
- CodexResetCredit 解析(376-408): 多键名兼容 status|state/expires_at|expire_at|expiresAt/id|credit_id|creditId/type|reset_type…;normalize_reset_credit_status(342): 无 status 且 expires_at<=now→"expired";is_available_reset_credit(355-374): 非 expired/非已用/expires 未过
- 入口: refresh_account(2046→scheduler.refresh_account)/refresh_account_quota_background(2049→refresh_account_background)/refresh_active_account_quota(2054)
- profile lifetime tokens 测试(2503-2552): GET /backend-api/wham/profiles/me,authorization bearer + chatgpt-account-id 头;stats.lifetime_tokens/peak_daily_tokens;401 合成上游

## 刷新调度器 codex_quota_refresh_scheduler.rs(349 行)
- 常量(21-27): MANUAL_CONCURRENCY=1/BACKGROUND_CONCURRENCY=1/MAX_BACKGROUND_PENDING_ACCOUNTS=16/MAX_MANUAL_PENDING_ACCOUNTS=16/MAX_WAITERS_PER_ACCOUNT=16/QUEUE_WAIT_TIMEOUT=120s/REFRESH_TIMEOUT=120s
- refresh_account(79)/refresh_account_background(89)/refresh_account_with_priority(115);oneshot+Notify+Semaphore(16)——单飞+等待者合并
- 内部函数体未逐行读 [源码未确认]

## 运行时切号 codex_account_runtime_switch.rs
- reactivate_if_imported_matches_current(821-848) docstring(818-820):「若导入结果包含当前激活账号,则重新切号落盘,避免库内 token 已更新但运行中仍用旧凭证。…重新激活失败只记日志,不打断导入成功结果」→ switch_account_managed(832 调用点);PreparedCodexAccountSwitch(850)
- GUI 命令层后处理(03 篇): apply_codex_switch_auth_projections+write_official_app_speed

## 关联
- eligible 门禁(21 篇):官方 OAuth 才可代理;agent identity/web session 为独立账号种类(判定函数,非 auth_mode 变体)
- 22 篇:唤醒调度(wakeup scheduler)与自动切换(pick_auto_switch_target_if_needed/CodexAutoSwitchSelection 属 mutations_quota)

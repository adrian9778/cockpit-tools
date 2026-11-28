# 证据索引 — 31/32/33 Provider 实例篇(重写)
基准 adrian@b5024ba9;核实 2026-11-28。

## OAuth 件统一命令面(31/32 共有,30 篇模式的实例)
- windsurf_oauth.rs(2445 行): start_login(1062)/complete_login(1117)/cancel_login(1150)/submit_callback_url(1171)/restore_pending_oauth_listener(1258)/build_payload_from_token(1269);独有: build_payload_from_password(2116)/build_payload_from_local_auth_status(2171)
- kiro_oauth.rs(GUI 3333+core 2657): 同五件(start_login 2570/complete_login 2816/cancel_login 2894/submit_callback_url 2898/restore_pending_oauth_listener 2994/build_payload_from_token 3005/build_payload_from_local_files 1617);独有: enrich_payload_with_runtime_usage(2039)/refresh_payload_for_account(2338)
- IDC 设备授权类型: KiroIdcClientRegistrationResponse(76)/KiroIdcDeviceAuthorizationResponse(91);kiro_oauth_device_tests.rs
- Windsurf payload: github_login/email/name+windsurf_api_key+windsurf_auth_status_raw+github_access_token(sk-ws-);normalize_login github_login 优先(30 篇 216)
- claude_account_oauth_provider.rs(1037): ClaudeApiKeyProviderConfig(14);update_desktop_gateway/save_desktop_gateway/import_desktop_gateway/import_api_key(import_api_key 调 normalize_claude_api_key/normalize_model_catalog/build_api_key_account_id/normalize_api_provider_base_url/normalize_api_extra_env/is_official_anthropic_api_base_url)

## 实例件差异
- Windsurf: Chromium 凭据存储三平台(30 篇);windsurf_state_db_candidates(state.vscdb)
- Kiro: core 2657 行凭证逻辑在 core(CLI 也可用)
- Claude: claude_account.rs 9 分片门面(00 篇表);GUI secure_account_storage 轮换(11 篇);桌面网关(26 篇 claude_desktop_gateway handle_request/authorize is_authorized/local_api_key)
- 命令族计数(14 篇): windsurf::18/kiro::16/claude::30
- 前端: WindsurfAccountsPage/KiroAccountsPage/ChatGptPlanAccounts(claude 无独立页?以 34 篇矩阵核实——[源码未确认] 页面归属)

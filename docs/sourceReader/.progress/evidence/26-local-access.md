# 证据索引 — 26 local_access 本地访问网关(新增深潜篇)
基准 adrian@b5024ba9;核实 2026-11-28。子系统规模:src-tauri/src/modules 内 174 个 local_access 文件(当日 ls 计数)。

## 核心契约 codex_native_api/contract.rs
- Caller{id,label}(19-22);RouteRequest(25-47): model/session_id/thread_id/parent_thread_id/preferred_account_id/soft_preferred_account_id/target_account_id(注释「Host-only target; public callers must not acquire broader scope through this header」)/force_refresh/image_generation_requested/image_input(「Actual image content in this turn, independent of image-generation tools」)/excluded_account_ids(「Accounts already attempted for this request, never the whole session」)/requires_permit/auxiliary(「Named non-Responses operation; preserves model ACLs」)/required_capabilities/capability_fallback_from(「Select only explicitly configured backups; never relax caller/model scope」)
- Route(144-181): account_id/continuity_account_id(「Credential namespace for continuation state; business membership remains account_id」)/owner_id(「Stable owner identity (including workspace), independent of token refreshes」)/installation_profile/transport_identity(「Opaque digest…Never sent upstream」)/official_authorization_revision(SIWC epoch)/official_fallback_registration_id(「same-source local fallback」)/authorization_scope_fingerprint(「Opaque snapshot of the caller ACL and official route authorization」)/base_url(chatgpt.com/backend-api/codex|api.openai.com/v1)/headers/client/proxy_url/proxy_route(「Sanitized diagnostics; never forwarded upstream」)/chatgpt/chatgpt_plan(「Independent SIWC plan grant; never a Codex backend route」)/wire_api(Responses|Chat|Anthropic 203-208)/compact_endpoint/websocket_endpoint/default_service_tier/permit(「Held until the request or stream actually ends」)
- ServiceError(238-255): status/code/message/response_error(「sanitized at the output boundary」)/retry_after/credential_scope/transient_rate_limit/transport_failure(「Local, typed transport evidence; never inferred from an upstream message」)/upstream_not_sent(「Proven local build/connect failure before an HTTP request reached upstream. Timeouts…do not establish this」)/local_rejected_account_id(「rejected by local quota gate…never exposed in public error response」)

## 组成件
- foundation.rs: ProviderGatewayRuntime(704)——网关运行时
- gateway_runtime.rs(1342 行): SshApiService(1122)/remote_account(1130)/running_api_service_for_ssh(1142)/api_service_ssh_catalog_path(1166)
- native_transport.rs: NativeTransportContext(139)/NativeTransportRecovery(33)/native_transport_fingerprint(176)/native_http_client(233)/native_codex_responses_alpn(563)/测试 cached_clients_keep_recordable_proxy_snapshots_without_network_requests(688)
- models/codex_local_access.rs: CodexLocalAccessScope(56)/default_access_scope_for_existing_config(149)/CodexLocalAccessModelRoute(473)/CodexLocalAccessProxyRoute(1025)
- 测试: access_scope_rebinds_a_running_native_gateway_and_persists(tests_service_transitions 51)/disable_times_out_while_another_lifecycle_operation_holds_lock(182)
- 代理联动(21 篇): notify_local_access_gateway_after_proxy_change(codex_proxy_runtime 137-139)→codex_local_access::trigger_gateway_reload_in_background("账号代理通道已重建");注释 136:「Binding changes still refresh sidecar policy/auth metadata; its dial port stays stable」
- ssh_server_api_service.rs: sync_server(199)/tunnels(29)/verify(96)/reconcile(260);ssh_server.rs sync_account_to_server(579)
- 前端: CodexApiServiceView.tsx/CodexPoolQuotaFloor.tsx/codexQuotaPool.ts/codexLocalAccessService.ts(streamCodexLocalAccessChatTest:574 等)/codex_local_access_state(CodexLocalAccessState)
- lib.rs 592-596: auto_refresh_loop/restore_on_startup 常驻(21 篇)
- tests.rs(RouteRequest→Route mock): permit 信号量 account_busy 429(130-138);route_by_model;default_service_tier priority

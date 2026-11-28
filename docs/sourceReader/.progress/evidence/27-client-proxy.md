# 证据索引 — 27 client_proxy 客户端代理(新增深潜篇)
基准 adrian@b5024ba9;核实 2026-11-28。

## codex_client_proxy.rs(752 行)
- 常量(15-20): ROUTE_PREFIX="__client_proxy__:";STORE="codex-client-proxies.json";WRITES Mutex;IO Semaphore(4)
- Mode enum(24-31) snake_case: Inherit(跟随)/ClientDefaults(客户端默认)/BoundOauth(绑定 OAuth)/Independent(独立)/Direct(直连)——账号代理卡片五档
- Store(43): 加密存储 kind="codex-client-proxies",≤1024 targets,≤4MB(77-89/92-105);Independent 必须有 snapshot 否则 ERROR;SETTINGS_CACHE
- normalize_target(125)/route_id(139)/route_target(142): 前缀配对;target 可为 provider gateway bind account id(126)
- target_account(145-159): **必须 is_api_key_auth** 否则 CLIENT_PROXY_TARGET_UNSUPPORTED;api service bind id→None(146)
- bound_account_id(208-221): bound_oauth_account_id 或 local_access client_proxy_bound_oauth(7s 超时 212-217);缺→CLIENT_PROXY_BOUND_OAUTH_MISSING
- bound_snapshot(223-240): load→eligible(21 篇)→configured_url;缺代理→CLIENT_PROXY_BOUND_PROXY_MISSING
- load_proxy_route(428-445): mode→raw→**synthetic 账号**(402-415: email=client-proxy@local.invalid);stale→CLIENT_PROXY_STALE
- synthetic 注释(416):「Synthetic identities exist only in the desktop router, never in account files or upstream pools.」;upstream_route(424-426) 注释(422-423):「Only the transport consumes this synthetic identity. Credentials, model routing, usage and account ownership must continue using the original account.」
- resolve(446-466): 五态分派→CodexLaunchProxy{Inherit|Direct|ClientDefaults|Managed(port)};resolve_prepared_route(468-486): configured_url→preflight for_url(Desktop)→desktop_target→desktop_router::ensure→Managed(port)
- validate_reference(265-278): 注释「A deleted source must fail closed even if marking its stored snapshot stale failed」→CLIENT_PROXY_STALE
- target_view(547-588): 展示视图,egress_proxy_legacy_bound=BoundOauth(586);email 清空(567)/auth_mode=Apikey(568)
- summary(241): synthetic+脱敏摘要

## codex_proxy_desktop_router.rs
- PORTS_FILE registry(170);注释(173-174):「Recovery scans retain read-only best-effort. Allocation uses the checked read below: unknown ownership must never be treated as an empty registry.」
- ensure docstring(305-307):「Returns the same loopback port for an account throughout this host process, and the recorded port after a host restart.」;中文注释(313-314):「已存在的监听仍供运行中的客户端使用,但不能证明这次启动还应注入代理」
- fail-closed 注释(326-327):「A configured route must either be injected or fail explicitly. Returning None on listener failure silently launches through inherited/system proxies.」
- ensure_for_account(333-350): eligible+未禁用+has_effective_proxy→ensure_route;注释(331-332):「资格与生效出口检查、入口安装拆开…unified_active 由调用方传入」
- ensure_account_entry(353-359): 注释「Bound account requests must fail closed if their stable entry cannot be installed」;25s 超时→PROXY_ENGINE_TIMEOUT
- prepared_url(361): 同步只读 manifest 查询,不建监听

## codex_proxy_desktop_routes.rs
- PATH="/_cockpit/proxy-route"(9);MAX_ROUTES=8192(10);SECRET=uuid(11);enum Route{Engine,…}(13)

## 关联
- 21 篇: ClientBindingCandidate/prepare_client_binding/publish_client_binding(先起新再换旧);load_stored 先 route_target
- 前端: codexProxyTargetService.ts(acceptCodexProxyTarget:20/applyCodexProxyAccountSnapshot:47/updateCodexProxyAccount:51);CodexProxyAccountsPage/AssignDialog
- labels: attach_if_enabled "desktop"/"account"(21 篇 B12)

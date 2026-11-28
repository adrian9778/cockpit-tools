# 证据索引 — 21 Codex 代理引擎与 Sidecar(重写)

基准 adrian@b5024ba9(代码 a243d941);核实 2026-11-28;全部「已确认」除非另标。

## 引擎生命周期 codex_proxy_engine.rs
- 常量: ENGINE_VERSION="1.19.33"(29) START_TIMEOUT=8s(30);inspection 模式启动放宽 35s(start_with_binary_options +9~+18,行895)
- CHILDREN(31-32)=LazyLock<Mutex<HashMap<Uuid,Weak<Mutex<Child>>>>>;SHUTTING_DOWN(33) AtomicBool
- RuntimeDirectory(37): docstring「Isolate Mihomo's non-configuration working files…Proxy secrets are sent only through stdin」;create(42-63): 3s 超时,spawn_blocking,temp_dir/cockpit-mihomo-{uuid},unix 0700,失败 PROXY_ENGINE_START_FAILED,超时 PROXY_ENGINE_TIMEOUT
- impl Drop RuntimeDirectory(65-83): 后台线程 mihomo-cleanup,20 次×100ms,NotFound 即停,否则 log「cleanup deferred」;注释:Windows 句柄延迟
- NodeTunnel(87-101): provider_progress/_dependencies:Vec<NodeTunnel>(依赖隧道随父死)/error:Arc<AtomicU8>/error_readers/child:Arc<Mutex<Child>>/_process_lifetime/id/proxy_url/controller/selection/_engine_lease:Option<File>(共享释放锁,防清理)/_runtime_dir:Arc
  - docstring(85-86):「Dropping a lease also kills the child, including cancellation during a probe. Long-lived account tunnels will keep a lease in the per-account runtime store.」
- EngineController(104-110): entry/proxy_url/endpoint/secret/tunnel_id,Clone;112-113 注释:「Never expose controller credentials via runtime status, request logs or frontend commands」
- RequestRouteObserver(116-124): proxy_url(脱敏)/mapping_url/controller_url/controller_secret/node_names/proxy_name;测试 request_route_observer_without_selection_does_not_invent_a_leaf(1299): user:password@ 与 token/query 全剥掉
- SelectionReader(164-172): entry/native/endpoint/secret/names/groups/measured
- start_with_binary_options(886-941): network.validate→[PROXY_NETWORK_INVALID/PROXY_DNS_INVALID];native_profile::resolve;native::dependencies 8s→(outbound,dependencies);SHUTTING_DOWN→PROXY_ENGINE_STOPPED;lease_managed 3s;verify_managed;verify_version;start_inner 限时;tunnel._dependencies=dependencies
- start_inner(943-1220):
  - entry 判定(958-969): GLOBAL/rules→""/p.entry()/默认 account-node
  - 端口: TcpListener 127.0.0.1:0(982);username/password=两个 uuid simple(989-990)
  - config=configuration(outbound,port,user,pass);network.apply(doh: redir-host,respect-rules false,无 fake-IP/路由劫持/系统DNS,注释 42);unified_delay→unified-delay true;desktop→authentication=[]
  - 控制器(999-1010): 第二个 127.0.0.1:0 监听,secret=uuid;external-controller/secret/external-controller-cors allow-origins=["http://cockpit.invalid"] allow-private-network=false
  - SelectionReader 由 proxy-groups 构建(1011-1047)
  - config 序列化→drop(listener) 让端口→RuntimeDirectory::create→native restore
  - runtime_command(1057): 注释「Do not send configuration until the child is owned by its Windows job」→process::spawn(Windows job object)失败 PROXY_ENGINE_START_FAILED
  - stdin.take;error=AtomicU8;stdout/stderr→read_with_providers(error_readers,Weak child,provider_progress)
  - CHILDREN.insert(Weak)前再查 SHUTTING_DOWN(1130-1136)
  - stdin.write_all(config)+shutdown+drop(1137-1145) — 配置只走 stdin
  - 探活循环(1146-1219): 子进程退出→100ms 内等 error_readers 结束→Err(failure);TCP 连 127.0.0.1:port 200ms;SOCKS5 握手 [5,1,0|2];desktop 应答 [5,0],否则 [5,2]+用户名密码 auth→[1,0];成功且 is_running→native: wait_providers+恢复保存 selections(native_request PUT);30ms 间隔
- NodeTunnel::stop(454-481): start_kill+2s 内 20ms 轮询等退出;失败 PROXY_ENGINE_STOP_FAILED
- impl Drop NodeTunnel(484-498): abort error_readers→request_child_stop→CHILDREN.remove
- shutdown_all(502-516): 「Called synchronously at host exit: signal only, never wait or spawn a shell. Covers children still starting」SHUTTING_DOWN=true;Weak upgrade 后逐个 request_child_stop
- engine_ready(532-537)/engine_path_async(539-547, 3s+spawn_blocking)/engine_path(549-…): managed_path()→exe 同目录/proxy-engine/resources→macOS Contents/Resources→Linux lib/<exe>→debug: sidecars/mihomo/bin;注释「Do not search PATH or download executables implicitly at runtime」;缺→PROXY_ENGINE_MISSING
- codex_proxy_network.rs NetworkOptions(10-19): doh/dns_servers/ipv6/interface(read-only 遗留,不持久化);validate(21-38): interface≤128 无控制字符斜杠引号;apply(39-62)

## 运行时 codex_proxy_runtime.rs
- 文件头注释(1): 「Per-account single-flight tunnel state. The registry lock never spans I/O.」
- RUNTIMES(52) HashMap<String,Slot>;STARTS=Semaphore(4)(54) 并发启动上限;READS 信号量+READ_QUEUE_TIMEOUT/READ_TOTAL_TIMEOUT
- Runtime{signature,tunnel,account_starting,account_start_generation}(16-21);DesktopTunnel(NodeTunnel, Arc<RequestRouteObserver>)(23);Drop→activity::detach(45-49)
- signature(296-298)=sha256 hex(url)
- status(243-294) 只读: 「checking status never starts a core or probes a remote endpoint」;未配置→unbound;try_lock 拿不到→starting;selection_reader→selected_info
- load_stored(528-541): 先 codex_client_proxy::route_target(路由目标)再 load_account;无→PROXY_ACCOUNT_UNSUPPORTED
- ensure_account_proxy_state(547-559): eligible && !disabled && !client_defaults && 无自有 url→ensure_loaded(懒加载统一代理)
- ensure_target(646-724): loop{load→configured_url None→Ok(None);is_direct→direct 无隧道;slot+stamp;签名相同且 tunnel.is_running→复用;account_starting→25ms 等内存态不重读文件;generation++/starting=true→StartGuard;STARTS.acquire 12s→PROXY_ENGINE_TIMEOUT;start(value)→DesktopTunnel;codex_token_lock_for→重 load→签名变→PROXY_BINDING_CHANGED;generation 变→PROXY_BINDING_CHANGED;替换 old,clear_starting,guard.complete;drop(old);attach_if_enabled("desktop"/"account");注释「stable entry…survive engine replacement」}
- publish_client_binding(741-757): 新隧道先起成功才换绑定;失败 drop(candidate) 杀新进程旧绑定完好(759-760 注释)
- invalidate_changed_bindings(954-1007): 「只失效、不预启动…避免一次性拉起 N 个内核进程」;每 slot: 读旧签名→释放锁→读账号(错误→continue,不能把可用路由当 unbound)→desired 签名→二次 try_lock→签名没变过才清 signature/take tunnel
- spawn_reload_after_unified_change(1010-1015): 「统一代理变更后的后台收敛:先失效旧隧道,再让 API 服务网关重新读取配置」→invalidate+notify_local_access_gateway_after_proxy_change(137)

## 账号出口解析 codex_account_proxy.rs
- serialize_summary(11-34): 前端只见 summary(protocol/server/port 或 binding summary),不含原始 URL 凭据;测试名 account_responses_are_redacted_but_encrypted_storage_roundtrips
- storage_value(37-45): 「The only raw serialization path is the encrypted account-file writer.」
- eligible(47-65): !is_api_key_auth && !is_agent_identity_auth && !is_web_session_auth && !is_pending_oauth_account && api_provider_mode!=Custom && api_provider_id 空 && upstream_grok_account_id 空 → 即只有官方 OAuth 账号;测试 only_oauth_accounts_consume_proxy_settings(211)
- configured_url(71-73)/resolve_checked(75-82): !eligible||disabled||client_defaults→None;自有绑定优先(独立绑定不读共享态,测试 250 panic);否则 unified;共享读失败原样上抛(246-252)
- resolve_effective(84-97): 注释「解析优先级:账号自身绑定 > 统一代理 > 默认出口」;Cow 避免账号级分配
- has_effective_proxy(100-109);client_defaults 测试(158-170): 跳过统一代理读取(panic 证明)

## 安装 codex_proxy_engine_install.rs
- 23-25 注释:「Publication is one atomic directory rename. Windows keeps a handle…security software scans it…retried briefly」;PUBLISH_RENAME_ATTEMPTS=12(26) INITIAL 50ms(27) MAX 500ms(28)
- MANIFEST=include_str!(sidecars/mihomo/upstream-assets.json)(29) 编译期嵌入;DOWNLOAD_BASE=github MetaCubeX mihomo releases(30);JOB=Mutex<Option<Job>>(31) 全局单槽
- Manifest{version,assets:Map<target,Asset{file,sha256,size}>}(33-43);asset()(134-140): manifest.version!=ENGINE_VERSION→None
- EngineInstallStatus(46-57) camelCase: supported/version/installedVersion/assetName/archiveBytes/jobId/phase/receivedBytes/totalBytes/error
- is_busy phases(168-173): downloading|importing|verifying|extracting|checking|installing
- check_not_installing(183-186): 只读内存 phase,不扫盘
- Installed{directory,version,target,archive_sha256,files}(188-195);load_record(202-253): pointer 必须普通文件≤32768B;directory=release-{uuid};version/target/sha256 与当前平台+ENGINE_VERSION 匹配否则 Ok(None);目录/文件非符号链接;basename 白名单(无 / \ : . ..;hash 64 hex)
- verify_managed_in(263-301): 12s,逐文件 sha256 vs installed.json
- status(303-342): 3s spawn_blocking 读 active.json;「A slow atomic publication can finish after the supervisor's deadline」→对账 completed(321-332)
- begin(344-400): archive Some→importing,None→downloading;busy→ENGINE_INSTALL_BUSY;「The installer owns its lifetime; leaving a page does not abandon a half-written install」(371)tokio::spawn 任务+supervise;完成 log 中文「用户请求的内核安装完成」
- install_at(574-665): create_staging→transfer→archive::prepare(files sha256)→check_first_launch(staged binary 真执行一次,CPU/OS 兼容,610 注释)→Installed→publish(spawn_blocking): CAS state 0→2(取消不再可入,636);phase installing;installed.json 写进 release 内(每版本自带记录,并发安装安全,639-640);创建 .lease;retry_transient_publish(rename output→release);active.json 原子写;committed=true;prune;cleanup
- transfer(700-787): 本地导入拒 FIFO/设备/符号链接,>MAX_ARCHIVE→ENGINE_INSTALL_TOO_LARGE,64KB 块,select! interrupted;下载: https_only,connect 10s read 20s timeout INSTALL_TIMEOUT,重定向≤5 且 approved_redirect 否则 error「unapproved engine download redirect」;url=DOWNLOAD_BASE+v{ENGINE_VERSION}/{file}
- transient_publish_error(470-482): PermissionDenied;Windows raw 5|32;retry_transient_publish(486-509): 非临时错误立即失败保 staging
- lease_managed(797-812): 二进制旁 .lease 共享锁;「A running child keeps a shared lease. Cleanup can only retire unused releases.」
- prune_releases(813-854): 保 active+1 旧(skip(1));try_lock_exclusive 失败→不退役;持锁期间 rename 成 staging-{uuid} 垃圾再删(848 注释「new launches cannot acquire the old path」)

## 前置检查 codex_proxy_engine_preflight.rs
- 文件头(1): 「Explicit operation prerequisite. Reads never download an engine or open an upstream connection.」
- Checks(14-55): watch channel 单飞;「Completed results are not cached: removal, damage, or a completed repair is observed on the next operation」(12-13);并发点击共享一次磁盘/版本检查(测试 171-194 runs=1)
- require(58-83): check_not_installing→单飞{engine_path_async→lease_managed 3s→「Never execute a managed binary before verifying its recorded digest」verify_managed→verify_version} 15s;收尾再 check_not_installing(82,防检查期间开始修复)
- is_prerequisite_error(86-103): 13 个前置类错误码不得误分类为账号授权错误
- requires_engine(111-116)+测试 direct_proxies_share_the_native_entry_without_an_engine(144-169): http/https/socks5/socks5h(含凭据)→无需引擎;cockpit-proxy://snapshot、trojan://→需要引擎
- for_account(125-134): 不 eligible→直接 Ok(不检查引擎)

## 统一代理 codex_unified_proxy.rs + commands/codex_unified_proxy.rs
- 常量(20-28): MODE_OFF="off" MODE_ALL_ACCOUNTS="all_accounts" STALE_SOURCE_REMOVED=CATALOG_NOT_FOUND STALE_SOURCE_CHANGED=CATALOG_CHANGED;STORE_FILE=codex-unified-proxy.json VERSION=1 MAX=2MB RESYNC_COMMIT_TIMEOUT=10s
- Reference(30-42): 「代理资源引用:只含资源标识,不含任何节点凭据」source_id/source_name/item_id/group_id/name/selections
- ensure_loaded(184-201): 「Cold reads/retries run outside the async worker…a failed read never becomes a cached "off"」;READ_LOCK 4s;spawn_blocking 读盘 3s;失败 log「统一代理状态读取失败,保留错误并等待重试」
- snapshot_summary(280-283): 「Summary only: never send the credential-bearing binding snapshot to the frontend」
- enable(285-297): snapshot 必须 binding::PREFIX 开头否则 UNIFIED_PROXY_INVALID;publish mode=all_accounts
- commands 文件 docstring(1-4): 「统一代理只保存「引用 + 快照」,账号文件不改写:没有独立绑定的可用账号使用统一出口;账号自己的绑定始终优先。」
- UnifiedProxyView(15-22)/Preview(26-31): mode/binding/eligible_account_ids/independent_account_ids/disabled_account_ids(/stale_error)
- codex_unified_proxy_apply(78-111): preflight::require→APPLY_LOCK try_lock(UNIFIED_PROXY_BUSY)→SourceGuard→snapshot_with_group→decode 本地校验(UNIFIED_PROXY_STALE;注释「Egress probes remain an explicit action and cannot veto an otherwise valid shared-exit configuration」)→enable→spawn_reload_after_unified_change
- codex_unified_proxy_disable(114-121): APPLY_LOCK+disable+spawn_reload
- 命令注册: lib.rs 1340-1342(preview/apply/disable)、1329-1330(engine_status/preflight)、1343(install)、catalog 1309-1329、country 1298-1303

## 命令层 commands/codex_proxy_engine.rs
- 7+2 命令: activity_snapshot/summary(「只返回计数与字节数,读取失败按账号降级」11)/set_enabled/clear(!eligible→PROXY_ACCOUNT_UNSUPPORTED 31-33)/engine_status/engine_preflight(43 注释「does not install or contact a proxy server」)/instance_preflight(49 注释「Check the actual saved route before a UI restart stops its current client」,15s)/engine_install/engine_cancel

## 前端
- CodexProxyEngineProvider.tsx(8-31): 「One controller for settings, first-use guidance and action prerequisites」;main.tsx 全局包裹;监听 CODEX_PROXY_ENGINE_REQUIRED_EVENT→reportPreflightFailure+refresh+弹 CodexProxyEngineRequiredDialog
- useCodexProxyEngineController.ts(12-104): status 轮询 800ms(46);run install/import/cancel;import=open 对话框 zip/gz(66-67);generation 防 stale(35,60);readiness missing/failed(89-91)
- 组件群(src/components/codex/ 80+): CodexProxyEngineCard/CodexProxySetupGuide/CodexUnifiedProxyPanel/CodexProxyAssignDialog/CodexProxyWorkspace/CodexProxyActivityPanel/CodexProxyAccountsPage/CodexEgressProxyPage/CodexProxyQuickSwitch/CodexProxyBatchBindDialog…
- zh-CN 文案: 统一代理出口/启用统一代理/关闭统一代理/更换统一代理出口;rules.intro「账号独立代理优先于统一代理;两者都不生效时,请求沿用客户端原有默认出口。明确选择"不使用代理"的账号除外。」;unified.accountsNotice「账号独立代理优先;未绑定账号跟随统一代理。」;removedWarning「统一代理引用的来源已被删除,功能已自动关闭。」;staleWarning「…已失效,请重新选择出口。」;disabledHint「跳过独立与统一代理,新连接尝试直连。」;modeUnifiedHint「该账号未独立绑定,新连接使用统一代理出口。」

## 测试证据
- real_engine_resource_groups_expose_authenticated_selection(1478-1561): URLTest 选快节点;未带凭据访问 controller→401
- direct_proxy_auth_is_in_outbound_config_only(1564)
- native_delay_rejects_credential_and_non_http_urls_before_controller_io;native_delay_has_a_bounded_controller_deadline
- publish_rename_does_not_retry_permanent_errors/publish_rename_retries_transient_handle_races/publish_rename_reports_the_last_error_after_the_budget_is_spent
- cancelled_or_timed_out_preflight_never_reaches_dependent_mutation(197-220)

## 仍缺/不展开(转新增篇目)
- local_access 网关 100+ 模块 → 26 篇;client_proxy 752 行 → 27 篇;catalog 21 命令+订阅解析+native profile 细节 → 28 篇(目录与绑定深潜);activity 内部(codex_proxy_activity.rs)→登记 26/28 篇关联
- [待运行验证] 引擎启停/安装/统一代理切换的实际运行表现

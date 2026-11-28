# 证据索引 — 30 Provider 三件套模式(重写)
基准 adrian@b5024ba9;核实 2026-11-28。

## 共享泛型基建(模式的地基,非复制粘贴)
- provider_account_index.rs: store::<Index>(path)/checked(path, schedule_fn, repair_fn, is_empty_fn)——各 provider 传入自己的调度/修复闭包
- account_index_repair.rs: load_accounts_from_details(dir, load_fn)/sort_accounts_by_recency(last_used, created_at, id)
- provider_index_maintenance.rs(GUI 调度)/core account::schedule_index_store(core 调度)——同一契约两实现
- antigravity_account_index_store.rs: IndexStore<T> 泛型(lock_writes/replace/migrate_batch/active_current)
- deferred_account_rewrite.rs: schedule_account_rewrite_if_unchanged(kind,id,path,content,写闭包)——轮换惰性重写
- 前端: createProviderAccountStore.ts · createProviderAccountStore +0(77)——zustand 泛型工厂(AGENTS 记载)

## Windsurf 三件套实样(core+GUI 平行)
- windsurf_account.rs: ACCOUNTS_DIR/INDEX_FILE 常量;load_account({id}.json 经 secure storage);save kind="windsurf";WINDSURF_ACCOUNT_INDEX_LOCK;upsert_account_record(锁序: index 锁→storage lock→indexed save→refresh_summary→save index)
  - query_identity 语义(66-76/144-155): summary.query_identity 变化→identity_revision+1/identity_maintenance_version=0——查询字段身份失效驱动维护
  - GUI 版独有: write_account_preserving_switch_time(84)/needs_rotation→deferred rewrite(60-71)/remove_file_locked(115)
  - core 版: write_account_file(62)/fs::remove_file(82)
- windsurf_instance.rs: 目标 App 自身凭据存储读写——**Chromium 式三平台加密**: macOS Safe Storage(security find-generic-password→pbkdf2 SHA1 1003 轮→CBC v10,378-383)/Windows DPAPI+AES-GCM v10(220-244)/Linux secret-tool→pbkdf2(v10/v11 385-397);resolve_account_api_key 三源兜底(98-110: windsurf_api_key→auth_status_raw→sk-ws- 前缀 github token);api_server_url 默认常量(112-116);label 四级兜底(118-125)
- windsurf_oauth.rs: GitHub OAuth 流(payload: github_login/email/name + windsurf_api_key/auth_status_raw);normalize_login(216)/resolve_payload_api_key(259)

## 模式要点(AGENTS「复制完整三件套」+共享基建的混合)
- 变化轴: 认证流(oauth/device/API key)/实例启动路径/目标 App 凭据存储格式/配额接口
- 不变轴: 存储管线(10/11 篇)/索引基建/身份修复/前端工厂/IPC 注册面(14 篇 16-32 命令每 provider)
- lib.rs 命令族计数(14 篇): windsurf::18/kiro::16/claude::30/workbuddy::31/grok::21/zed::21/qoder::17/qoder_cn::20/trae::25/minimax_code::24/cursor::16
- Kiro: kiro_oauth.rs start_login(2570)+KiroIdcClientRegistrationResponse(76)/KiroIdcDeviceAuthorizationResponse(91)——IDC 设备授权流;kiro_oauth_device_tests.rs
- Claude: claude_account_oauth_provider.rs ClaudeApiKeyProviderConfig(14)——API key provider 配置(update/save/import_desktop_gateway 4 调用);claude_account 9 分片门面(00 篇表)

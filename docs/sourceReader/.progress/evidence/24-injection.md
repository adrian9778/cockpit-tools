# 证据索引 — 24 App 注入与运行时增强(重写)
基准 adrian@b5024ba9;核实 2026-11-28。

## auth.json/config.toml/keychain 注入 core codex_account_core_authority.rs
- write_auth_file_to_dir(627-676): log「[Codex切号] 准备写入登录信息」→build_merged_auth_file_value→原子写 auth.json→**provider 写 config.toml**:apikey→infer_api_provider_config+write_api_key_provider_to_config_toml;OAuth→OpenaiBuiltin 无 base_url→write_api_provider_to_config_toml;log「已写入登录信息…has_base_url=」
- build_auth_file_value(405-439): apikey→{auth_mode:API_KEY_AUTH_MODE, OPENAI_API_KEY};OAuth→CodexAuthFile{tokens{id,access,refresh,account_id},last_refresh=token_updated_at 格式化}+mark_codex_auth_type;缺 access_token→「OAuth 账号缺少 access_token,无法写入 auth.json」
- merge_existing_auth_file_value(373-392): **保留未知键**(外部工具写的字段不丢),只清 stale 元数据键(should_drop_existing_auth_metadata_key 358-361:token payload/identity 键)
- write_account_bundle_to_dir(678-688): auth.json+keychain(macOS,失败 warn「目标目录可能缺少完整登录快照」)+**受管投影** CodexManagedAuthProjection(CODEX_AUTH_PROJECTION_FILE_NAME 578,write/read_managed_projection_to_dir 581/589)
- 磁盘满识别(508-531): DISK_FULL_ERROR_CODE+「磁盘空间不足,请清理磁盘后重试」
- write_string_atomic(553-564) core 版无 0600(与 11 篇 secret 档区分)
- GUI 平行: codex_account_projection.rs write_auth_file_to_dir:774/with_after_commit:778/with_after_commit_and_bridge:790/write_prepared_account_bundle:950;测试语义: runtime_authority_sync_writes_only_the_newest_running_profile(278)/switch_presync_persists_current_rotated_refresh_token_before_overwrite(449)/reauth_consumer_sync_keeps_running_official_profile_unchanged(337)

## App speed 注入 codex_speed.rs
- write_official_app_speed(405-407)→write_app_speed_for_base_dir(get_codex_home());write_app_speed_for_dir(409)/for_launch(416-423: launch 以 config.toml 为权威,legacy atom 被占用 defer——「An occupied legacy atom file can be synced the next time the profile starts」)
- write_app_speed_for_config_toml_path(307-380): [desktop] default-service-tier(旧客户端键,标准档删键 323-330);顶层 service_tier(注释 332-333「官方桌面端通过 config/batchWrite 写顶层 service_tier(无 profile 时),标准档写 default;与官方落盘规则保持一致」);**profile 内 tier 优先**(335-359 注释「Official batchWrite targets the selected profile」);非 Standard→features.fast_mode=true(360-370 注释「explicit accelerated tier must work even after fast_mode was disabled. Standard changes only the tier」)
- codex_config_format::write_codex_config_toml_atomic(372-377) 格式保留写
- sync_legacy_service_tier_state(171-208): Electron global-state 的 persisted atom state 同步(ELECTRON_PERSISTED_ATOM_STATE_KEY/DESKTOP_DEFAULT_SERVICE_TIER_KEY/HAS_USER_CHANGED_SERVICE_TIER_KEY=true);非对象→warn「保留原文件和备份并跳过旧版速度同步」
- read_official_app_speed_config_from_config_toml(210-227): features.fast_mode==false→Standard;否则 read_effective_service_tier_from_doc
- apply_api_service_speed_to_official_state(462-465);CodexAppSpeed 模型(models/codex.rs 151,service_tier 166)
- 测试: windows_launch_keeps_locked_legacy_state_and_uses_saved_speed/missing_global_state_with_backup_is_not_recreated_by_speed_sync/disabled_fast_feature_is_not_reported_as_effective_fast

## CDP 注入 codex_app_injection.rs + t3code_app_injection.rs
- CodexAppInjectionLaunch(117)/build_launch_args(193)/reserve_cdp_port(181)/is_debug_arg(189)/should_enable_cdp(305)
- T3CodeAppInjectionLaunch(t3code 28)/build_launch_args(189)/start_for_launched_instance(257)/enabled_for_app(185)
- 内部未逐行读 [源码未确认]

## 切号投影三兄弟 commands/codex_account_commands.rs 2025-2058
- apply_codex_switch_auth_projections docstring(2025-2026):「Shared OpenCode / OpenClaw / Hermes projections after a successful Codex switch. Failures are best-effort (warn only)」
- opencode_auth::schedule_codex_account_sync()(2029,开关 opencode_auth_overwrite_on_switch)
- openclaw_auth::replace_openai_codex_entry_from_codex(2033)/hermes_auth 同(2044);失败 warn「OpenClaw auth 同步失败」;关闭时 log「已关闭切换 Codex 时覆盖 OpenClaw 登录信息」
- #1404 SSH host 投影注释(2054-2057): sync 函数是同步的,实际 auto-sync 由 switch_codex_account 在返回后触发

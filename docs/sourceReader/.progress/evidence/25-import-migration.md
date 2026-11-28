# 证据索引 — 25 账号导入与迁移(重写)
基准 adrian@b5024ba9;核实 2026-11-28。

## 本机导入 import_from_local_at_inner(src-tauri/src/modules/codex_account_import.rs 19-139)
- docstring(3):「从官方 Codex 本机凭据存储导入账号(默认实例的 auth.json / macOS Keychain)」;import_from_local(4)=默认实例 get_codex_home
- 读 auth.json 前先 read_configured_codex_auth_value(22)
- 优先级: ①agent identity(30-33)②apikey 模式→16 参 upsert(67-86)③personal_access_token(88-92)④**OAuth 必须走官方统一凭据存储**(94-108,注释 28-29:「OAuth 则必须走官方统一凭据存储,不能因为 auth.json 存在就绕过 Keychain」→load_local_oauth_snapshot_from_official_store→upsert_account_with_import_hints,log「Codex 本机导入已采用官方凭据存储」)⑤auth.json tokens 兜底(111-113)⑥fallback api_key(115-133)⑦Err「未找到可导入的官方 Codex 凭据: {path}」(135)
- provider 也可来自 config.toml: read_api_provider_from_config_toml(57)
- authority_sync docstring(384-385):「读取官方 app-server 登录完成后写入的 OAuth 凭据。官方存储(auth.json 或 Keychain)是认证权威源,账号库只保存管理索引」

## 批量导入会话(同文件 1927-2254)
- CodexBatchImportSession{status,check_quota,cancel,scan_lock,source_items,next_index,total,items}(1928-1937);SourceItem/CachedItem/Draft(1940-1970)
- Snapshot{version:1,...,updated_at}(1974-1983);session id=codex-import-{millis}-{counter}(1985-1992);目录=data_dir/CODEX_BATCH_IMPORT_SESSIONS_DIR(1994-1999);id 消毒(2001)
- **恢复语义**: session_from_snapshot: status=="scanning"→"cancelled"(2057-2061)——重启后扫描中会话标记取消,已保存进度保留
- checkpoint: save…_best_effort(2103,失败仅 warn);save_codex_batch_import_checkpoint(2115 注释「Serialize and write large checkpoints outside the async runtime and session lock」async)
- 预览: codex_batch_import_preview_from_session(2231)合并 quota_windows;emit "codex:batch-import-preview"(2228)
- 命令族: start_codex_batch_import_from_files/resume_codex_batch_import/confirm_codex_batch_import/get_codex_batch_import_preview(关系图)
- import_account_struct(141): agent_identity 分支

## 导出/回收站
- export_accounts(codex_account_import.rs 1821;commands/import.rs 38 也有 export_accounts——通用导出)
- 回收站: commands/codex.rs include codex_recycle_bin_commands.rs(命令面);账号回收站语义未深读 [源码未确认]
- T3 provider rollback(t3code_provider_rollback.rs): ProfileStore Files/Codex(keychain)/Claude;restore Absent/Regular/Symlink——T3 绑定回滚快照(34 篇关联,不展开)

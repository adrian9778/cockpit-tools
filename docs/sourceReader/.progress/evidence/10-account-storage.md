# 证据索引 — 10 账号存储与身份模型(重写)
基准 adrian@b5024ba9(代码 a243d941);核实 2026-11-28;全部已确认。

## 存储布局与缓存 core account.rs(crates/cockpit-core/src/modules/account.rs)
- get_data_dir(64-72) 创建缺目录;get_accounts_dir(75-84)=data_dir/ACCOUNTS_DIR
- LIST_ACCOUNTS_CACHE: invalidate(33-37)/read(39)/write(55);save_account+1(325) 与 save_account_index_locked(185) 都失效
- load_account(257-301): {id}.json 经 secure_account_storage::read_account_file;缺文件「账号不存在: {id}」
  - load 时自愈(266-299): 有 quota.models 且 quota_error=SUBSCRIPTION_REQUIRED/「valid license」→清 quota_error;disabled_reason=subscription_required→连 disabled 一起清;VALIDATION_REQUIRED/validation_url/「Verify your account」→disabled_reason=verification_required
- save_account(304-327): write_account_file_preserving_fields(path,"antigravity",account,[("",&[two_factor_secret,account_password,phone_number,mail_url,aux_email,pending_oauth])])+失效缓存
- 索引: load_account_index(142-154): IndexRead::Active 直返;Legacy 且非空→schedule_index_store(后台迁移)再返;save_account_index_locked(183-187)=replace+失效;index_store()=AccountIndexStore::new(data_dir)(134-136);lock_writes(138-140)
- schedule_index_store(195-201): migration_key+schedule_index_job(key, migrate_batch) —— 后台分批迁移(query-and-migration-rules 契约)
- repair_account_index_from_details(86-131): 从详情文件重建索引
- get_current_account_id(684-689): index_store.active_current() 优先,回落 index.current_account_id

## 身份匹配(core 与 GUI 双实现,GUI 多 pending_oauth/字段保留)
- build_account_storage_id(439-442 core/618-621 GUI): `antigravity_{md5(lowercase(email))}` 确定性 ID;docstring「与 Codex 等平台对齐」;codex 版为三参 build_account_storage_id(email,account_id,org)(core codex_account_core_runtime_import.rs 调用点 423)
- is_strict_account_identity_match(414-436/593-615): session_id 相等 ∨ refresh_token 相等 ∨ (email 大小写不敏感相等 ∧ project_id 相等)
- find_matching_account_id(444-504/623-686): ①generated_id 命中即返 ②逐 summary load_account(损坏→log_warn「账号匹配时跳过损坏账号文件」continue)+严格匹配 ③单邮箱命中→log「账号匹配走单邮箱覆盖路径」 ④多邮箱: GUI 先 pending_oauth(666-668)→project_id 匹配→sort(disabled 升序,last_used 降序)取最优;core 无 pending_oauth 优先
- upsert_account(516-580 core/775-864 GUI): lock_account_index 文件锁→load_account_index_locked→找已有(GUI: pending_oauth 且 email 匹配优先 783-789→find_matching→email 兜底)
  - 更新分支注释(532-533/798-799): 「Existing IDs are referenced by instances, wakeup tasks and groups. Reimport updates credentials in place; deterministic IDs apply only to new accounts.」
  - 更新时 token 字段保留: project_id/session_id 空则继承旧值;GUI 另有 is_gcp_tos(816-818)、id_token(819-822)
  - undisable: disabled→全清(545-548/828-831);disabled_reason=verification_required→清(549-551/832-834);quota_error=None;update_last_used
  - GUI 841: account.pending_oauth=false(upsert 即完成待授权)
  - GUI 801-810: load_account_if_present 缺文件→从 index summary 重建(name/created_at)
  - 新建: Account::new(build_account_storage_id(email),…)
  - 收尾: save_account→index.summary 更新/推送→current_account_id 为空时设为它(575-577)→save_account_index_locked
- delete_account(583/867, 函数体未逐行读)

## 加密写盘 secure_account_storage.rs(core)
- write_at(69-121): lock_account_file_for_write(每文件锁)→decode 旧值→**id 守卫**(84-85「账号 ID 与原详情不一致」)→**last_switched_at 取 max 规范化**(87-97,注释: 防时钟回拨;毫秒残留恒大于秒级写入,须先归一到秒再比)→desktop_fields 保留循环(98-111)→read_or_create_key_at(KEY_FILE)→seal=serialize_with_cipher(kind,bytes,cipher(key))→**先把旧值 seal 写 backup_path,再原子写新值**(117-120)
- write_account_file_preserving_fields(131-144)→write_at(data_dir,…);write_account_file(123-129)=空保留表
- GUI 反序列化备份恢复(GUI account.rs 102-140): decode 失败→读 .json.bak→decode 且 **decoded.id==文件 stem**(「A JSON envelope alone is not a valid backup…reject another account's data」)→atomic_write::restore_string_atomic_if_hash_matches(旧内容 sha256)→log「已从验证过的备份恢复账号」

## 平台边界 commands/account.rs
- AntigravityRuntimeTarget::Legacy→platform_id "antigravity";Ide→"antigravity_ide"(41-47): 同一家族双平台 ID,实例绑定/设置按 target 分流(49-55 bound_account_id 各读各的 settings)
- commands/list_accounts(193-197) spawn_blocking 包 core list_accounts

## 索引仓库 antigravity_account_index_store.rs(core)
- replace:528 / migrate_batch:735 / IndexRead Active|Legacy / lock_writes / active_current(函数体未逐行读,行为经 account.rs 调用面证实)

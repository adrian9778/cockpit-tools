# 证据索引 — 03 主链路逐环节拆解:Codex JSON 导入(重写)

基准 adrian@b5024ba9(代码 a243d941);核实 2026-11-28。

## 形态判定与主分支 codex_account_import.rs(GUI,经 include! 门面挂 codex_account)
- import_from_json(1665-1819) docstring(1663-1664):「Web Session 格式会按普通 Token 账号落盘并标记为仅查额(不可启动/切号/加入 API)」
- +1 ensure_storage_writable_for_import(调用点);+2 剥 BOM trim_start_matches('\u{feff}')
- 分支1(+4~+8): 非空且非 {/[ 开头 → import_accounts_from_token_lines(1425-1465):
  - 空 → Err「Token 不能为空」
  - 每行: try_parse_pending_oauth_delimited_line → create_pending_oauth_account,失败「第 N 行待授权账号导入失败: …」(1437-1443);快速待授权行格式 docstring(1375): `邮箱----账号密码----2FA秘钥----邮件地址`
  - 行内 JSON: Array→逐项/单值/纯字符串(1445-1449)
  - parse_agent_identity_from_value → upsert_agent_identity_account(1452-1454)
  - extract_codex_import_candidate_from_value 失败文案:「未找到有效的 Codex 凭据(需要 Agent Identity、session JSON、accessToken/access_token、id_token + access_token,或 refresh_token)」(1456-1459)→ import_codex_candidate
- 分支2 auth.json(1676-1767): fallback_api_key=extract_api_key_from_auth_file;fallback_provider=infer_api_provider_config(base_url, mode, provider_id, provider_name)(1679-1695)
  - 2a auth_mode=apikey(1696-1724): api_key 缺→Err「auth.json 缺少 OPENAI_API_KEY」;upsert_api_key_account(16 参,1698-1714)+apply_api_key_import_metadata+save_account+update_account_plan_type_in_index(1718-1722);仅 raw_value 解析成功才落元数据
  - 2b auth_file.tokens(1727-1736): upsert_account_from_auth_tokens(268-289: id_token 空且 access 可导入→upsert_account_from_access_token_with_hints;否则 upsert_account_with_hints)+save_account_note_update_if_present
  - 2c fallback_api_key(1738-1766): 同 16 参 upsert
- 分支3 通用 JSON(1770-1796): import_sub2api_export_from_value 优先(1771);Object→import_account_from_json_value(1536-1549: CodexPortableAccountMetadata+apply_portable_account_metadata+save_account+apply_imported_group_assignment);Array→逐项,**无效项静默跳过**,结果非空才返回(1784-1792)
- 分支4 行分隔 JSON(1798-1816): parse_line_delimited_json_values;某行无效→Err「第 N 行未找到有效的 Codex Token(需要 session JSON、accessToken/access_token、id_token + access_token,或 refresh_token)」
- 兜底: Err「无法解析 JSON 内容」(1818)
- import_codex_candidate(1345-1373): 三分型 CodexJsonImportCandidate(308-323): FullToken{tokens,account_id_hint,subscription_active_until_hint,note_update}/AccessToken{access_token,hints}/RefreshToken
  - FullToken→upsert_account_with_import_hints(lifecycle 340-350)→upsert_account_with_hints_and_reauth_target(472);note 落盘
  - AccessToken→upsert_account_from_access_token_with_hints(1198)
  - RefreshToken→upsert_account_from_refresh_token(1152-1160): codex_oauth::refresh_access_token **网络调用**→upsert_account→note
- CodexAccessTokenImportHints(292-306) 14 字段: email/user_id/plan_type/subscription_active_until/account_id/organization_id/account_name/account_structure/account_note/two_factor_secret/account_password/phone_number/mail_url
- import_access_token_account(1177-1196) 注释: community #1448「store as OAuth-shaped account with optional display name; projection uses personal_access_token when no refresh/id」
- extract_access_token_only_from_value(1069-1096): 纯字符串/对象(tokens.access_token|credentials.access_token|access_token|accessToken|token|personal_access_token 优先级)

## core 并行版(CLI 用) codex_account_core_runtime_import.rs
- import_from_json(625-773): 同形态判定但无 BOM 剥离、无 note/分组;upsert_api_key_account **5 参**(645-651) vs GUI 16 参
- upsert_account_from_access_token(403-509): JWT 身份提取(email/user_id/plan_type/account_id/organization_id);身份键 build_account_storage_id(email,account_id,org)+find_existing_account_id;存在→更新 tokens/auth_mode=OAuth/清 api 字段/mark_token_chain_updated/update_last_used;新建→push index;save_account+save_account_index(484-501);log「Codex accessToken 账号已保存」
- import_sub2api_export_from_value(591-622): looks_like_sub2api_export(platform+credentials 结构);只导 OpenAI OAuth;失败文案「Sub2API 第 N 个 OpenAI OAuth 账号缺少有效 access_token」/「Sub2API JSON 中未找到可导入的 OpenAI OAuth access_token」
- core upsert_account_from_auth_tokens(275-290): id_token 空且 **decode_jwt_payload_value 可解** → access token 路径(GUI 版用 is_importable_access_token)

## 前置检查 codex_account_core_authority.rs
- ensure_storage_writable_for_import(615-625): accounts 目录 + 索引目录各自 ensure_directory_writable_for_import

## 命令层 commands/codex_account_commands.rs
- import_codex_from_json(2169-2177): import_from_json → reactivate_imported_current_if_needed → schedule_imported_codex_quota_refresh → Ok(accounts);注册 lib.rs:1235
- reactivate_imported_current_if_needed(2061-2069) docstring「Re-activate current account after import when needed, then project auth side effects」: reactivate_if_imported_matches_current → apply_codex_switch_auth_projections + codex_speed::write_official_app_speed(失败 log「[Codex导入] 重新激活后写入 app speed 失败」)
- schedule_imported_codex_quota_refresh(2071-2085): 排除 is_api_key_auth + HashSet 去重 → spawn refresh_imported_codex_accounts(2087-2103): 逐账号 codex_quota::refresh_account_quota_background,失败 log「Codex 导入后刷新配额失败: account_id=…」不中断

## 文件直导链(独立命令) commands/import.rs
- import_from_json 命令(26)→modules/import.rs import_from_json_logic(596)(通用凭证导入,SimpleAccount)
- tray 联动(21): `let _ = crate::modules::tray::update_tray_menu(&app);` — 仅文件直导路径刷新托盘且忽略错误;codex_account_commands.rs 0 处 tray

## 前端
- controller 451 调用点: `const imported = await codexService.importCodexFromJson(content);`
- store 533: `const accounts = await codexService.importCodexFromJson(jsonContent);`
- service 477: `export async function importCodexFromJson(jsonContent: string): Promise<CodexAccount[]>`
- store 序号防护/权威快照: applyAccountSnapshot(288) fetchAccounts(+5) —— 建库时已回核,基线未变

## 待验证锚点(offset 复核)
save_account(core tokens 549)/list_accounts(377)/CodexAuthFile 解析结构/auth.json 三 fallback 字段名

# 证据索引 — 14 Tauri 命令层与 IPC 契约(重写)
基准 adrian@b5024ba9;核实 2026-11-28;已确认。

## 规模统计(lib.rs + commands/)
- generate_handler 位于 src-tauri/src/lib.rs:916(.invoke_handler(tauri::generate_handler![…])
- lib.rs 内 `commands::` 引用 1048 处;全库 #[tauri::command] 共 1046 个;commands/ 目录 109 个 .rs 文件
- spawn_blocking 使用 285 处(commands/ 内);`Result<_, String>` 签名 1266 处
- 命令族分布(generate_handler 计数): codex:: 193(门面 7 分片)、system:: 101、codex_instance:: 48、account:: 32、workbuddy:: 31、claude:: 30、trae:: 25、minimax_code:: 24、zed:: 21、grok:: 21、zcode:: 20、qoder_cn:: 20、codex_proxy_catalog:: 20、wakeup:: 19、windsurf:: 18、qoder:: 17、kiro:: 16、cursor:: 16
- modules::* 直注册: modules::process::codex_package_launcher、modules::codebuddy_cli::*(含 report_terminal_error)、modules::config::*、modules::codex_pelican_preview::codex_pelican_preview/codex_pelican_browser
- handler 列表有注释分段(如 "// Account Commands",lib.rs 933)

## 契约约定
- 命令名 snake_case;TS 侧 invoke('snake_case',{camelCase args});Rust 参数 snake_case(Tauri 转换)——实证: import_codex_from_json(json_content) ← codexService.ts:477 importCodexFromJson(03 篇已核)
- 错误统一 Err(String);前端按 code 映射 i18n key(21 篇 engineInstallErrorKey)
- IO 命令用 tauri::async_runtime::spawn_blocking 包同步实现(commands/account.rs list_accounts 193-197 实证)
- 事件(emit 清单,20+): oauth-url-generated/oauth-callback-received(12 篇)、codex-oauth-login-completed、ghcp-oauth-login-completed、chatgpt-plan-updated、codex-local-access-state-updated、codex-local-access-usage-committed、backup-directory-migration-progress、minimax-code-auto-checkin-{config-changed,logs-changed}、trae-auto-checkin-{accounts-changed,config-changed,logs-changed}、workbuddy-auto-checkin-{config-changed,logs-changed}、状态机类 initializing/switching/restarting/finished/completed
- 前端封装: src/services/*.ts 每命令一薄函数(AGENTS 记载 ~124 个 service 文件,写作时需抽验计数)

## 门面
- commands/codex.rs: include! 7 分片(codex_account_commands/reset_automation/path_recovery/model_provider/local_access/temp_login/recycle_bin),注释 33-45「按职责拆分…保持原有模块作用域和命令调用路径不变」;注册路径 commands::codex::*
- codex_account.rs(模块门面,23 分片)与命令门面是两层(03 篇)

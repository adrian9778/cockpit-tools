# coverage-inventory — 覆盖清单(全新库:清单=计划篇目 × 源码域,写作中逐项核销)

| 能力或机制 | 代码与测试证据(待核证) | 当前文档 | 处置 | 状态 |
|---|---|---|---|---|
| 仓库全景/三大crate/启动分支 | main.rs、lib.rs、Cargo.toml | 无 | 01 | 待办 |
| GUI 首次启动→账号就绪主流程 | main.rs run()、App.tsx、stores | 无 | 02/03 | 待办 |
| 账号存储/复合键/索引/回收站 | cockpit-core account.rs 等 | 无 | 10 | 待办 |
| 凭据加密 | account_file_crypto.rs | 无 | 11 | 待办 |
| OAuth 流程 | *_oauth.rs(多provider) | 无 | 12 | 待办 |
| SQLite 分组 | account_groups_store 等 | 无 | 13 | 待办 |
| Tauri 命令面/IPC | lib.rs generate_handler、commands/109 | 无 | 14 | 待办 |
| CLI | crates/cockpit-cli | 无 | 15 | 待办 |
| Codex 账号/配额 | codex_account*、codex_quota | 无 | 20 | 待办 |
| Codex 代理引擎/sidecar | codex_proxy_*、sidecars/ | 无 | 21 | 待办 |
| Codex 唤醒调度 | wakeup 相关模块(待定位) | 无 | 22 | 待办 |
| Codex 会话/CLI daemon | codex_cli_daemon*、session manager(待定位) | 无 | 23 | 待办 |
| Codex App 注入 | codex_app_injection_* | 无 | 24 | 待办 |
| Codex 导入/迁移 | codex_account_import、auto_local_import | 无 | 25 | 待办 |
| Provider 三件套模式 | windsurf/kiro/codebuddy 三件套样本 | 无 | 30 | 待办 |
| Windsurf 全链路 | windsurf_* | 无 | 31 | 待办 |
| Kiro 全链路 | kiro_* | 无 | 32 | 待办 |
| Claude 全链路 | claude_*(待定位) | 无 | 33 | 待办 |
| Provider 矩阵 | 各 provider 模块清单 | 无 | 34 | 待办 |
| 前端启动链 | main.tsx/App.tsx/Guard | 无 | 40 | 待办 |
| Store 体系 | createProviderAccountStore.ts:77 已定位 | 无 | 41 | 待办 |
| Service/invoke | src/services | 无 | 42 | 待办 |
| 组件/页面 | src/components、src/pages | 无 | 43 | 待办 |
| i18n | src/i18n、locales 18 个、check_locales.cjs | 无 | 44 | 待办 |
| 前端测试 | run_ts_tests.cjs、reactHookHarness | 无 | 45 | 待办 |
| 数据目录/Profile | COCKPIT_TOOLS_DATA_DIR、VITE_..PROFILE | 无 | 50 | 待办 |
| 构建/脚本 | vite.config、scripts/tauri*.cjs、react-singleton | 无 | 51 | 待办 |
| 发布/CI | release.yml、build-matrix.yml、preflight.cjs | 无 | 52 | 待办 |

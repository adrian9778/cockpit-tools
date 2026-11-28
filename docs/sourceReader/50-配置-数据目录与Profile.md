# 配置、数据目录与 Profile(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:数据目录解析优先级与迁移别名、用户配置加载与损坏隔离、dev/prod profile 双轨(Rust env + 前端缓存键)、关键文件名;各业务配置项内容不在本篇。

## 0. 结论速览

| # | 结论 | 证据 |
|---|---|---|
| 1 | 目录常量:prod `.cockpit_tools`、dev `.cockpit_tools_dev`;遗留别名 `.antigravity_cockpit(_dev)`,注释明令「升级只能加别名,不许搬 live profile——规范路径同时是 Codex 窗口存储的身份标识」 | `crates/cockpit-core/src/modules/data_paths.rs` · `DATA_DIR` `+0`(行 10)、`DEV_DATA_DIR` `+0`(行 11)、`LEGACY_*` `+0`(行 12-13)、模块头注释行 1-2 |
| 2 | 解析优先级:环境变量 `COCKPIT_TOOLS_DATA_DIR` → 用户主目录偏好文件(`.cockpit_tools[-_dev-]data-root.json`) → 默认根 | `data_paths.rs` · `environment_data_dir` `+0`(行 29)、`data_dir_preference_path` `+0`(行 37)、`resolve_data_dir` `+0~+7`(行 100) |
| 3 | dev/prod 由 `COCKPIT_TOOLS_PROFILE`(Rust,值 `dev` 大小写不敏感)分流 | 同文件 · `is_dev_profile` `+0~+4`(行 23) |
| 4 | 兜底不搬旧数据:解析失败回退时先查 legacy 目录是否真实存在(symlink 元数据),存在就继续用 legacy,注释「failed read must not redirect a legacy installation into an empty store」 | 同文件 · `fallback_data_dir` `+13~+20`(行 109 起) |
| 5 | 用户配置与服务状态两个运行期文件(`config.json`、`server.json`,非仓库源码)在数据目录下 | `crates/cockpit-core/src/modules/config.rs` · `USER_CONFIG_FILE` `+0`(行 26)、`SERVER_STATUS_FILE` `+0`(行 23)、`get_user_config_path` `+0`(行 1102) |
| 6 | 配置损坏自动隔离:JSON 解析失败经 `atomic_write::quarantine_file` 隔离并回默认配置,三条失败分支分别记日志 | `crates/cockpit-core/src/modules/config.rs` · `load_user_config` `+10~+31`(行 1108 起) |
| 7 | 前端缓存键带 profile:`` agtools.*${STORAGE_PROFILE_SUFFIX} ``,后缀来自 `VITE_COCKPIT_TOOLS_PROFILE`(非 `prod` 才加 `.后缀`) | `src/stores/useCodexAccountStore.ts` · 行 35-38 |
| 8 | dev 前端默认 profile 是 `dev`:`scripts/tauri-dev.cjs` 注入 `VITE_COCKPIT_TOOLS_PROFILE: 'dev'`(无环境变量时) | `scripts/tauri-dev.cjs:29` |
| 9 | CLI 自动化也读数据目录:状态文件即 `get_server_status_path` 的常量值 server.json(运行期数据文件) | `crates/cockpit-cli/src/automation.rs` · `run +1`(15 篇);`crates/cockpit-core/src/modules/config.rs:1096` |

## 1. 生产视角

- 正式用户数据在 `~/.cockpit_tools/`(账号文件、索引、加密密钥、SQLite 库,以及运行期生成的 config.json、server.json——均为数据文件,非仓库源码);开发构建用独立的 `~/.cockpit_tools_dev/`,两套数据互不污染。
- 老版本用户(`.antigravity_cockpit` 时代)升级后数据不丢:别名机制保证兼容,失败也不会被「搬进空目录」。
- 用户配置文件损坏时应用照常启动(回默认配置),坏文件被隔离留档;可运行验证 `[待运行验证]`。
- GUI 与 CLI 看到的是同一个数据目录:CLI 能发现 GUI 的 server.json 才能连自动化端口(15 篇)。

## 2. 开发视角

| 职责 | 锚点 |
|---|---|
| 目录解析总入口 | `crates/cockpit-core/src/modules/config.rs` · `get_data_dir` `+0`(行 1086)→ `crates/cockpit-core/src/modules/data_paths.rs` · `resolve_data_dir` `+0`(行 100) |
| 自定义目录 | `data_paths.rs` · `environment_data_dir` `+0`(行 29)、`active_custom_data_dir`(调用点 `+2`)、偏好文件行 37-43 |
| dev/prod 分流 | 同文件 · `is_dev_profile` `+0`(行 23;`COCKPIT_TOOLS_PROFILE`);根缓存 `DATA_ROOT`/`DEV_ROOT` OnceLock 行 14-17 |
| 兜底与别名 | 同文件 · `fallback_data_dir` `+0`(行 109)、`LEGACY_*` 行 12-13 |
| 配置加载/隔离 | `crates/cockpit-core/src/modules/config.rs` · `load_user_config` `+0`(行 1108)、`quarantine_file` 调用点(10 篇);`get_shared_dir` `+0`(行 1091) |
| 关键文件名 | `crates/cockpit-core/src/modules/config.rs` · 行 23/26(常量值 server.json/config.json,运行期数据文件) |
| 前端 profile | `src/stores/useCodexAccountStore.ts` · 行 35-38;`scripts/tauri-dev.cjs:29` |
| 续跑路径注入 | `src-tauri/src/lib.rs` · `try_run_codex_cli_resume +13~+14`(设 `COCKPIT_TOOLS_DATA_DIR`/`CODEX_HOME`) |

- 数据流(自然语言):任何模块要路径都走 `get_data_dir` → 先看环境变量(续跑分支在进程最早期注入)→ 再看主目录下的偏好文件(用户改过安装位置)→ 否则按 profile 选默认根,OnceLock 缓存避免重复解析;失败时 fallback 保守地留在 legacy 目录(如存在)。前端侧 profile 是另一个维度:同一份数据目录里,dev 构建的浏览器缓存键全部带 `.dev` 后缀,避免与正式 WebView 缓存串台。
- 修改联动:改目录常量=改安装身份(头注释红线);新增顶层文件名进 `crates/cockpit-core/src/modules/config.rs` 常量区;改缓存键前缀必须全局搜 `agtools.`。

## 3. 证据、缺口与源码索引

- 已回核:`crates/cockpit-core/src/modules/data_paths.rs` 行 1-45、95-124;`crates/cockpit-core/src/modules/config.rs` 行 1086-1140;前端 profile 三处;续跑注入(01 篇)。
- `[源码未确认]`:`resolve_cached_root`/`active_data_dir_preference` 函数体;`COMPATIBILITY_TASKS` 兼容任务机制;`WINDOWS_INSTANCE_ROOT` 用途。
- `[推断]`:「同一数据目录支撑 GUI+CLI」由 server.json 共享推断。
- `[待运行验证]`:隔离与别名迁移的实际行为。
- 源码索引:`crates/cockpit-core/src/modules/data_paths.rs:10:DATA_DIR;12:LEGACY_DATA_DIR;23:is_dev_profile;29:environment_data_dir;100:resolve_data_dir;109:fallback_data_dir`;`crates/cockpit-core/src/modules/config.rs:23:SERVER_STATUS_FILE;26:USER_CONFIG_FILE;1086:get_data_dir;1108:load_user_config`;`src/stores/useCodexAccountStore.ts:35:APP_PROFILE`;`scripts/tauri-dev.cjs:29:profile注入`。
- 关联:01(续跑注入)、10(账号目录)、13(SQLite)、41(缓存键)、15(CLI 发现)。

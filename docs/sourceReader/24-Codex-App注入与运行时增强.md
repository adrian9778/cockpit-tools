# Codex App 注入与运行时增强

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:向官方 Codex 生态「注入」的四条通道——①切号注入(auth.json/config.toml/keychain/受管投影)、②App 速度档注入(config.toml+Electron 状态同步)、③CDP 启动注入(调试通道,配额/状态栏等增强的入口)、④切号投影三兄弟(Hermes/OpenCode/OpenClaw 登录同步)。**不覆盖**:CDP 注入脚本内每个业务函数(版本化 JS,按需展开)、SSH 远程投影细节(#1404,见 23 篇)、代理注入(21 篇)。

## 0. 结论速览

### 0.1 这项能力现在能做什么

Cockpit 接管官方 Codex CLI/桌面 App 的方式是**写它的配置面**:切号时把当前账号凭据写进目标 CODEX_HOME 的 auth.json(合并而非覆盖,外部工具写的字段不丢)、把供应商配置写进 config.toml;用户选的速度档(标准/加速)按官方落盘规则写三层键;桌面 App 启动时可经 CDP 调试通道注入增强(配额/状态栏等);切换账号后还能把凭据投影到 Hermes/OpenCode/OpenClaw 三个生态 CLI。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | auth.json 是**合并写**:保留未知键(其他工具写入的字段),只清 Cockpit 自己的陈旧元数据键——外部生态不被破坏 | `crates/cockpit-core/src/modules/codex_account_core_authority.rs` · `merge_existing_auth_file_value` `+0`(373-392) |
| 2 | 两类账号两种 auth.json:API Key → `{auth_mode, OPENAI_API_KEY}`;OAuth → 完整 tokens+`last_refresh`,缺 access_token 直接拒绝写 | 同文件 · `build_auth_file_value` `+0`(405-439) |
| 3 | 切号落盘是**四件套**:auth.json+keychain(macOS,失败仅告警)+受管投影+config.toml 供应商段——keychain 失败不阻塞,提示「目标目录可能缺少完整登录快照」 | 同文件 · `write_account_bundle_to_dir` `+0`(678-688) |
| 4 | 速度档写 config.toml 三层:`[desktop] default-service-tier`(旧客户端键,标准档删键)+顶层 `service_tier`(标准档显式写 `default`)+**当前 profile 内 tier 优先**;注释声明「与官方落盘规则保持一致」 | `src-tauri/src/modules/codex_speed.rs` · `write_app_speed_for_config_toml_path` `+0`(307-380) |
| 5 | 加速档强制 `features.fast_mode=true`(「显式加速档必须在 fast_mode 被禁后仍生效;Standard 只动 tier,留官方选择器」) | 同文件 · `+54~+64`(360-370) |
| 6 | Electron 全局状态( persisted atom)同步失败不阻塞:文件非对象→「保留原文件和备份并跳过旧版速度同步」;启动时被占用→推迟到下次启动 | 同文件 · `sync_legacy_service_tier_state` `+0`(171-208)、`write_app_speed_for_launch` `+0`(416-423) |
| 7 | 切号投影三兄弟独立开关、尽力而为:失败仅 warn「OpenClaw auth 同步失败」;关闭时打「已关闭…覆盖登录信息」 | `src-tauri/src/commands/codex_account_commands.rs` · `apply_codex_switch_auth_projections` `+0`(2025-2058) |
| 8 | CDP 注入按需启用:预留调试端口、按 debug 参数与开关决定 | `src-tauri/src/modules/codex_app_injection.rs` · `reserve_cdp_port` `+0`(181)、`should_enable_cdp` `+0`(305) |

---

## 1. 生产视角

**小结**:用户视角四件事——切号后官方 CLI「就是」新账号、速度档在官方 App 里生效、桌面 App 里有 Cockpit 的增强 UI、三个生态 CLI 跟着换号。

### 1.1 参与者、真实入口与前置条件

| 能力 | 触发 | 前置条件 | 用户可见结果 |
|---|---|---|---|
| 切号注入 | Codex 切号(手动/自动/导入重激活) | 目标 `CODEX_HOME` 可写 | 官方 CLI/桌面 App 下次启动用新账号 |
| 速度档注入 | 设置里改速度档 | config.toml 可写 | 官方 App 内速度与选择一致 |
| CDP 增强 | 实例启动(按开关) | 调试端口可用 | 桌面 App 内配额/状态栏增强 |
| 三兄弟投影 | 切号后自动 | 各自开关开启+对应 CLI 已装 | Hermes/OpenCode/OpenClaw 登录信息同步 |

### 1.2 生产主流程图(切号注入四件套)

```mermaid
flowchart TD
    SW[切号成功] --> A[写 auth.json<br/>合并保留外部字段]
    A --> B{账号类型}
    B -->|API Key| B1[config.toml 写供应商段<br/>base_url/mode/provider]
    B -->|OAuth| B2[config.toml 写回 OpenaiBuiltin<br/>清 base_url]
    A --> C[macOS: 写 keychain<br/>失败仅告警]
    A --> D[写受管投影<br/>受管来源标记]
    B1 & B2 --> E[速度档按需重写<br/>apply_launch_speed_after_auth]
    E & C & D --> F{三兄弟开关}
    F -->|开| G[Hermes/OpenCode/OpenClaw<br/>替换 openai_codex 条目]
    F -->|关| H[日志: 已关闭覆盖]
    G & H --> DONE[官方生态全部对齐新账号]
```

- **前提**:目标目录可写;磁盘有空间(磁盘满有专属错误码)。
- **分支**:账号类型两路;投影三开关各自独立。
- **终点**:官方 CLI/桌面 App/生态 CLI 三方一致。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出与接收方 | 失败时 |
|---|---|---|---|---|
| auth.json | 账号凭据 | 读旧→清陈旧元数据→合并→原子写 | 官方 CLI 读取 | 磁盘满专属错误码 |
| config.toml | 供应商配置 | 保留 TOML 格式写 | 官方 CLI 供应商路由 | 写失败错误上抛 |
| 速度档 | 速度枚举 | 三层键+fast_mode+Electron 状态 | 官方 App 与旧客户端 | 状态文件损坏跳过不阻塞 |
| 投影 | 账号 | 替换各生态 openai_codex 条目 | 三个生态 CLI | warn 不阻塞切号 |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到/日志 | 底层 |
|---|---|---|
| 目标 auth.json 有其他工具的字段 | 这些字段保留 | 合并写只清自己的键 |
| OAuth 账号缺 access_token | 「OAuth 账号缺少 access_token,无法写入 auth.json」 | 前置校验拒绝 |
| 磁盘满 | 专属错误码+「请清理磁盘后重试」 | IO 错误分类 |
| keychain 写失败(macOS) | 告警「可能缺少完整登录快照」 | 四件套降级不阻塞 |
| fast_mode 被用户手动关过 | 选加速档时仍会被重新打开 | 显式 tier 优先语义 |
| 三兄弟 CLI 没装 | 对应投影失败仅日志 | 尽力而为 |

**边界与非目标**:不修改官方 App 二进制;CDP 注入只在调试通道可用时生效;投影只同步「openai_codex」条目,不动其他条目;受管投影是 Cockpit 自己的标记文件,官方不读它。

### 1.5 一次真实操作示例

**主例:OAuth 账号切换 + 三兄弟同步**

1. 用户切到 OAuth 账号 B → 切号链(23 篇)调用注入四件套。
2. auth.json:读出旧内容(A 的 tokens+外部工具加的注释字段)→ 清掉 Cockpit 陈旧元数据键 → 合并 B 的 tokens 与 `last_refresh` → 原子写——外部字段仍在。
3. config.toml:OAuth 语义写回 OpenaiBuiltin(无 base_url),供应商路由回到官方。
4. macOS keychain 写入;若失败仅告警,auth.json 已够官方 CLI 用。
5. 受管投影落盘;速度档按启动语义重写;Hermes/OpenCode/OpenClaw 开关若开启 → 各自的 `openai_codex` 条目替换为 B。
6. 用户在终端跑 `codex`:新账号生效;Hermes 里也是 B。

**失败对照**:目标盘满 → auth.json 写入返回专属错误码与「磁盘空间不足,请清理磁盘后重试」;切号主流程收到该错误,界面明确提示——不会出现「切号显示成功但官方 CLI 还是旧号」。

---

## 2. 开发视角

**小结**:core 侧权威实现在 `codex_account_core_authority.rs`,GUI 有带 after-commit/bridge 的增强版(`codex_account_projection.rs`);速度档在 `codex_speed.rs`;注入编排按 App 类型分文件。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 注入四件套(core) | `crates/cockpit-core/src/modules/codex_account_core_authority.rs` · `write_auth_file_to_dir` `+0`(627)、`build_auth_file_value` `+0`(405)、`merge_existing_auth_file_value` `+0`(373)、`write_account_bundle_to_dir` `+0`(678)、`write_managed_projection_to_dir` `+0`(581)、`format_io_error` `+0`(522) | 磁盘满识别在 508-531 |
| GUI 增强 | `src-tauri/src/modules/codex_account_projection.rs` · `write_auth_file_to_dir` `+0`(774)、`write_auth_file_to_dir_with_after_commit` `+0`(778)、`write_auth_file_to_dir_with_after_commit_and_bridge` `+0`(790)、`write_prepared_account_bundle` `+0`(950) | 运行时权威同步 |
| 速度档 | `src-tauri/src/modules/codex_speed.rs` · `write_official_app_speed` `+0`(405)、`write_app_speed_for_config_toml_path` `+0`(307)、`sync_legacy_service_tier_state` `+0`(171)、`write_app_speed_for_launch` `+0`(416)、`read_official_app_speed_config_from_config_toml` `+0`(210) | CodexAppSpeed 模型 `src-tauri/src/models/codex.rs` `+0`(151) |
| CDP 注入 | `src-tauri/src/modules/codex_app_injection.rs` · `CodexAppInjectionLaunch` `+0`(117)、`build_launch_args` `+0`(193)、`reserve_cdp_port` `+0`(181)、`should_enable_cdp` `+0`(305);T3 变体 `t3code_app_injection.rs` · `T3CodeAppInjectionLaunch` `+0`(28) | 内部未逐行读 |
| 切号投影 | `src-tauri/src/commands/codex_account_commands.rs` · `apply_codex_switch_auth_projections` `+0`(2027) | opencode/openclaw/hermes 三模块各自实现替换 |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 |
|---|---|---|---|---|
| I1 | 切号链(23 篇) | 同步 | `write_auth_file_to_dir` `+0` | 合并→原子写→config.toml 两路(648-666) |
| I2 | `write_account_bundle_to_dir` `+0` | 四件套 | keychain(失败 warn)+受管投影 | 678-688 |
| I3 | GUI 切号 | 增强 | `write_auth_file_to_dir_with_after_commit_and_bridge` `+0` | after-commit 钩子+桥接;「只写最新运行中的 profile」(测试 278) |
| I4 | 速度设置/启动 | 同步 | `write_official_app_speed` `+0` / `write_app_speed_for_launch` `+0` | 三层键+fast_mode;launch 版 defer legacy 同步 |
| I5 | 切号命令层 | 同步 | `apply_codex_switch_auth_projections` `+0` | 三开关分支(2028-2052);SSH 投影注释(2054-2057) |
| I6 | 实例启动 | 按需 | `build_launch_args`/`reserve_cdp_port`/`should_enable_cdp` `+0` | 调试端口预留+参数拼装 |

### 2.3 字段、转换、状态、持久化

| 数据 | 结构 | 锚点 | 落盘 |
|---|---|---|---|
| auth.json | API Key 两键 / OAuth `CodexAuthFile`+last_refresh+类型标记 | `build_auth_file_value` `+0` | 目标 CODEX_HOME,原子写 |
| 受管投影 | `CodexManagedAuthProjection` | `write_managed_projection_to_dir` `+0` | 独立 JSON 文件 |
| 速度档 | config.toml 三层键+features.fast_mode;Electron atom 状态 | `write_app_speed_for_config_toml_path` `+0` | config.toml(格式保留)+global-state |
| 投影开关 | `opencode/openclaw/hermes_auth_overwrite_on_switch` | `apply_codex_switch_auth_projections` `+0` | 用户配置 |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 auth.json 合并写是生态共存的关键** —— 只清 `should_drop_existing_auth_metadata_key` 命中的键(358-361),其余保留。**为什么**:auth.json 是官方 CLI 的文件,也可能被其他工具补字段;整文件覆盖会让别的工具失忆, Cockpit 就成了「独占者」。**不这样会怎样**:装了 Cockpit 后其他管理工具的字段消失。**失效条件**:若外部工具也写同名键(tokens),最后写者胜——这是文件语义的天然约束,不是 bug。**影响面**:任何新增 Cockpit 自有键都要登记进 stale 清理表,否则切号后残留旧值。

**M2 速度档「与官方落盘规则保持一致」三层键** —— 注释 332-336 直述:官方桌面端 batchWrite 写顶层 service_tier(无 profile 时)、targeted profile 优先。**为什么**:官方 CLI/桌面 App 读配置有优先级(profile>root);Cockpit 不按官方规则写,速度档会被官方自己的 batchWrite 冲掉。**不这样会怎样**:用户在官方 App 里改一次速度,Cockpit 设的档就丢。**影响面**:官方升级 batchWrite 语义时必须跟;`disabled_fast_feature_is_not_reported_as_effective_fast` 测试锁定 fast_mode 与 tier 的组合语义。

**M3 Electron 状态同步「可跳过不可阻塞」** —— 非对象文件 warn 保留;launch 时被占用 defer 到下次启动(416-423 注释:「Launch uses config.toml as the authority」)。**为什么**:config.toml 是权威,legacy atom 只是旧客户端兼容;为兼容层卡住主流程得不偿失。**影响面**:windows 测试锁定「locked legacy state 保留+用已存速度」。

**M4 四件套「主件必成、辅件尽力」** —— auth.json 失败即整体失败(带磁盘满专属码);keychain 失败仅告警。**为什么**:官方 CLI 只读 auth.json 就能工作;keychain 是 macOS 官方 App 的补充读取,缺了只是桌面端登录快照不完整。**不这样会怎样**:把 keychain 失败当硬失败,macOS 上一次钥匙串权限问题就阻断切号。**影响面**:新增「辅助落盘件」时按同一梯度分级。

**M5 投影三兄弟「独立开关+warn 不阻塞」** —— 三个配置键各自开关;失败 warn;关闭时也有明确日志。**为什么**:三个生态的 CLI 版本各异,同步是增值不是义务;阻塞切号会把外部工具的问题变成 Cockpit 的故障。**影响面**:新增生态投影沿用该模式;#1404 SSH 投影是异步触发(注释 2054-2057),不得改成同步阻塞。

**M6 CDP 注入按需启用** —— `should_enable_cdp`+调试端口预留;T3 Code 有独立变体。**为什么**:调试通道有安全面,默认不开、按需启用;不同 App(官方/T3)启动参数不同,分文件编排。**影响面**:注入脚本业务函数在版本化 JS 里(本篇未展开,改动走脚本版本机制)。

### 2.5 开发实现图

```mermaid
flowchart LR
    SW[切号成功] --> INJ[write_account_bundle_to_dir]
    INJ --> AUTH[(auth.json<br/>合并写)]
    INJ --> KC[(macOS keychain<br/>失败仅告警)]
    INJ --> PROJ[(受管投影 JSON)]
    INJ --> CFG[(config.toml<br/>供应商两路)]
    SW --> SPEED[速度档三层键<br/>+fast_mode+Electron 状态]
    SW --> PB[投影三兄弟<br/>Hermes/OpenCode/OpenClaw]
    LAUNCH[实例启动] --> CDP[CDP 端口预留+launch args]
    CDP --> APP[(官方桌面 App / T3 Code)]
    AUTH & CFG & SPEED --> APP
```

- **前提**:目标 CODEX_HOME 可写;磁盘有空间。
- **分支**:账号类型两路;辅助件失败降级;投影三开关。
- **终点**:官方生态三方对齐;受管投影供 Cockpit 回读。

### 2.6 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| auth.json 键集 | stale 清理表(M1);25 篇导入解析(同键名) |
| 速度档键位 | 官方 batchWrite 行为变化跟踪;fast_mode 测试语义 |
| 新辅助落盘件 | 「主件必成辅件尽力」梯度(M4) |
| 投影新生态 | 独立开关+warn 模式(M5) |
| CDP 启动参数 | `should_enable_cdp` 开关与安全评审 |

**本篇未覆盖**:CDP 注入版本化 JS 脚本内容(按需展开);`codex_account_projection.rs` after-commit/bridge 内部与 `codex_app_injection.rs` 函数体 `[源码未确认]`;SSH 远程投影(#1404)执行链(23 篇)。

---

## 3. 证据、缺口与源码索引

- **已回核**:`codex_account_core_authority.rs` 358-439、508-531、553-588、627-688;`codex_speed.rs` 161-208、210-227、289-303、307-380、392-465;`commands/codex_account_commands.rs` 2025-2058;测试名四处。
- **`[推断]`**:「受管投影供 Cockpit 回读」由 write/read_managed_projection 成对推断;「CDP 脚本版本化」由旧篇范围与 `codex_config_format` 版本化惯例推断。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`crates/cockpit-core/src/modules/codex_account_core_authority.rs:373:merge_existing_auth_file_value;405:build_auth_file_value;522:format_io_error;581:write_managed_projection_to_dir;627:write_auth_file_to_dir;678:write_account_bundle_to_dir`;`src-tauri/src/modules/codex_speed.rs:171:sync_legacy_service_tier_state;307:write_app_speed_for_config_toml_path;405:write_official_app_speed;416:write_app_speed_for_launch`;`src-tauri/src/commands/codex_account_commands.rs:2027:apply_codex_switch_auth_projections`;`src-tauri/src/modules/codex_app_injection.rs:117:CodexAppInjectionLaunch;193:build_launch_args`。
- **关联**:22(自动切号触发)、23(守护进程重启)、03(导入重激活)、21(代理注入)。

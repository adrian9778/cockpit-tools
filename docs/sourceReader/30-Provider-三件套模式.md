# Provider 三件套模式

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:provider 接入的统一模式——Rust 侧 `Xxx_account/_instance/_oauth` 三件、前端 store/页面四件、**共享泛型基建**(provider_account_index/索引修复/惰性轮换)、新增一个 provider 的完整步骤;以 Windsurf 为解剖实样。各 provider 差异在 31-34 篇。**不覆盖**:存储管线(10/11 篇)、IPC 契约(14 篇)、统一代理资格(21 篇 M8)。

## 0. 结论速览

### 0.1 这个模式现在是什么

每接入一个 AI 工具(约 18 家),代码库出现**同构的三件套**:Xxx_account.rs(账号存储+身份)、Xxx_instance.rs(实例启动+对目标 App 自身凭据存储的读写)、Xxx_oauth.rs(该家的认证流);前端对应 store 工厂与两个页面。关键认知:**三件套不是复制粘贴的孤岛**——账号索引、修复、调度、惰性轮换是共享泛型基建(`provider_account_index`),各 provider 只注入自己的闭包;真正逐家不同的只有三个变化轴:认证流、实例启动方式、目标 App 的凭据存储格式。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 索引基建是**泛型**的:`provider_account_index::checked(path, schedule_fn, repair_fn, is_empty_fn)`——各 provider 传入自己的调度与修复闭包,迁移/重建纪律一处实现 | `crates/cockpit-core/src/modules/provider_account_index.rs`(经 windsurf 调用面)· `checked` 调用点;13 篇 M7 同源 |
| 2 | 索引修复是共享的:`account_index_repair::load_accounts_from_details`+`sort_accounts_by_recency`——坏索引从详情重建按最近使用排序 | windsurf_account.rs · `repair_account_index_from_details` `+0`(145-176) |
| 3 | core 与 GUI 各有一份 windsurf_account.rs,**GUI 版多三件**:switch_time 保留写、轮换惰性重写(needs_rewrite→`schedule_account_rewrite_if_unchanged`)、加锁删除 | `src-tauri/src/modules/windsurf_account.rs` 60-71、84、115 对照 core 版 62/82 |
| 4 | 查询身份失效内建:`summary.query_identity` 变化 → `identity_revision+1`/`identity_maintenance_version=0`——后台维护按版本推进(迁移规则契约) | 同文件 · `save_account_file_indexed` `+0`(88-98)、`refresh_summary` `+0`(178-193) |
| 5 | Xxx_instance.rs 的重活是**读写目标 App 自己的凭据存储**——Windsurf 是 Electron/Chromium 形态:macOS Safe Storage(PBKDF2 1003 轮+CBC v10)/Windows DPAPI+AES-GCM/Linux secret-tool(v10/v11) | windsurf_instance.rs · `encrypt_secret_payload` `+0`(362,平台分支 372-409)、`get_windows_encryption_key` `+0`(220-244) |
| 6 | 认证流是最大的变化轴:Windsurf 走 GitHub OAuth(payload 带 windsurf_api_key/auth_status_raw);Kiro 走 IDC 设备授权;Claude 是 API Key 供应商配置+OAuth provider 双轨 | windsurf payload 字段(216-271);`src-tauri/src/modules/kiro_oauth.rs` · `KiroIdcDeviceAuthorizationResponse` `+0`(91);claude_account_oauth_provider.rs · `ClaudeApiKeyProviderConfig` `+0`(14) |
| 7 | API key 解析是**多源兜底链**:显式字段→auth_status_raw JSON→特征前缀 token(`sk-ws-`) | windsurf_instance.rs · `resolve_account_api_key` `+0`(98-110) |
| 8 | 前端以工厂消灭重复:`createProviderAccountStore` 泛型工厂 + 每页 16-32 个命令(14 篇命令族计数) | `src/stores/createProviderAccountStore.ts` · `createProviderAccountStore` `+0`(77) |

---

## 1. 生产视角

**小结**:用户视角是「每家工具一个账号页+一个实例页」;模式决定这些页面行为一致、坑位一致。

### 1.1 三件套各自对用户承诺什么

| 件 | 用户能力 | 一致性承诺(来自共享基建) |
|---|---|---|
| `Xxx_account` | 账号列表/导入/删除/配额查询 | 加密存储、索引自愈、查询身份失效、轮换升级——全部与 Codex/Antigravity 同一套纪律 |
| `Xxx_instance` | 启动/切换/读取实例状态 | 实例绑定账号;目标 App 凭据被正确加解密 |
| `Xxx_oauth` | 登录/授权 | 12 篇回环服务器/state 校验同源(设备流除外) |

### 1.2 模式结构图

```mermaid
flowchart TD
    subgraph SHARED[共享泛型基建]
        IDX[provider_account_index<br/>checked+store 泛型]
        REP[account_index_repair<br/>详情重建+排序]
        RW[deferred_account_rewrite<br/>轮换惰性重写]
        SEC[secure_account_storage<br/>11 篇管线]
    end
    subgraph WIND[Windsurf 三件套(实样)]
        A1[windsurf_account<br/>kind=windsurf+query_identity]
        I1[windsurf_instance<br/>Chromium 加密三平台]
        O1[windsurf_oauth<br/>GitHub OAuth]
    end
    subgraph OTHERS[其余 provider(31-34 篇)]
        K[Kiro: IDC 设备流]
        C[Claude: API key+OAuth 双轨]
        W3[workbuddy/grok/zed/…]
    end
    A1 & I1 & O1 --> IDX
    A1 --> REP
    A1 --> RW
    A1 --> SEC
    K & C & W3 --> IDX
```

- **前提**:每家三件+自己的 kind 字符串+命令族注册。
- **不变量**:存储/索引/修复/轮换全部复用。
- **变化点**:认证流/实例路径/目标凭据格式。

### 1.3 新增一个 provider 的完整步骤(模式即检查清单)

| 步骤 | 内容 | 复用什么 |
|---|---|---|
| 1 | 建 Xxx_account.rs:模型+ACCOUNTS_DIR/INDEX_FILE+upsert/load/delete+query_identity | 索引/修复/加密管线全复用,只写闭包 |
| 2 | 建 Xxx_instance.rs:启动路径+目标 App 凭据读写(平台三态) | atomic_write/secure storage |
| 3 | 建 Xxx_oauth.rs:该家认证流(浏览器流接 12 篇回环;设备流自实现) | 回环服务器/state 校验 |
| 4 | 命令文件+注册(`generate_handler`)+前端 service 薄封装 | 14 篇 N1-N6 契约 |
| 5 | 前端:工厂建 store+两页面+i18n 键 | createProviderAccountStore |
| 6 | 回答四个身份问题(10 篇 2.7):平台前缀/身份键/pending 语义/密文 kind | — |

### 1.4 业务分支、异常表现与边界

| 场景 | 用户看到 | 底层 |
|---|---|---|
| 索引损坏 | 账号列表照常(后台重建) | repair 闭包 |
| 加密格式升级 | 读时 needs_rewrite→后台重写 | deferred rewrite |
| 目标 App 未装 | 实例页提示未检测 | instance 探测 |
| 该家认证方式变更 | 只改 oauth 件 | 变化轴隔离 |

**边界**:模式覆盖「账号+实例+认证」;Codex/Antigravity 因复杂度各有专属篇(20-28/10-11),不套本模式叙述。

### 1.5 一次真实操作示例

**主例:Windsurf 账号登录到实例可用**

1. 用户点 Windsurf 登录 → `windsurf_oauth` 走 GitHub OAuth,回环回调(12 篇)拿到 payload(github_login/email + windsurf_api_key + auth_status_raw)。
2. `windsurf_account` upsert:api key 三源兜底解析(显式字段→raw JSON→`sk-ws-` 前缀),身份键入库,kind=`windsurf` 加密落盘;summary.query_identity 记录。
3. 用户切到该账号启动实例 → `windsurf_instance` 读目标 App 的本地存储:macOS 上经 Keychain 取 Safe Storage 密钥,PBKDF2(1003) 派生,CBC v10 加解密——把 Cockpit 账号的凭据写成 Windsurf 自己认识的样子。
4. 实例启动;切回其他账号时同管线反向写回。
5. 索引在每次写后刷新;若 query_identity 变化,后台维护版本+1。

**失败对照**:目标 App 从未启动过(无本地存储) → instance 读凭据失败按「未初始化」处理,不产生半截写入;用户先手动开一次 Windsurf 即可。

---

## 2. 开发视角

**小结**:改 provider 代码前先分清「共享层改一行 vs 三件套改一家」——前者要跑全 provider 回归。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 泛型索引 | `crates/cockpit-core/src/modules/provider_account_index.rs` · `checked`/`store`(经 windsurf 调用面证实);GUI 调度 provider_index_maintenance.rs · `schedule` | 迁移/重建纪律 |
| 索引修复 | account_index_repair.rs · `load_accounts_from_details`/`sort_accounts_by_recency`(调用点 windsurf 147/157) | 共享 |
| 惰性轮换 | deferred_account_rewrite.rs · `schedule_account_rewrite_if_unchanged`(调用点 GUI windsurf 63) | 内容不变才写 |
| Windsurf 账号 | `crates/cockpit-core/src/modules/windsurf_account.rs`+`src-tauri/src/modules/windsurf_account.rs`(平行) · `upsert_account_record` `+0`(157/195)、`repair_account_index_from_details` `+0`(111/145) | 双 crate 对照 |
| Windsurf 实例 | `crates/cockpit-core/src/modules/windsurf_instance.rs` · `encrypt_secret_payload` `+0`(372)、`get_windows_encryption_key` `+0`(220) | Chromium 式加密 |
| Windsurf OAuth | windsurf_oauth.rs(payload 规范) | 12 篇回环 |
| Kiro 认证 | `src-tauri/src/modules/kiro_oauth.rs` · `start_login` `+0`(2570)、`KiroIdcDeviceAuthorizationResponse` `+0`(91) | IDC 设备流 |
| Claude 认证 | claude_account_oauth_provider.rs · `ClaudeApiKeyProviderConfig` `+0`(14) | 桌面网关 4 调用 |
| 前端工厂 | `src/stores/createProviderAccountStore.ts` · `createProviderAccountStore` `+0`(77) | 41 篇展开 |

### 2.2 真实调用链(upsert 的模式形状)

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 |
|---|---|---|---|---|
| P1 | provider 命令 | 同步 | `upsert_account_record` `+0`(157/195) | provider 锁→storage 锁→indexed save→summary→index save |
| P2 | indexed save | 同步 | query_identity 比对 | 变化→identity_revision+1(88-98) |
| P3 | 落盘(GUI) | 同步 | `write_account_preserving_switch_time`(84) | 11 篇管线+switch_time 单调 |
| P4 | 读(GUI) | 同步 | `deserialize_account_file` needs_rotation | 是→`schedule_account_rewrite_if_unchanged`(60-71) |
| P5 | 索引坏 | 读 | `repair_account_index_from_details` `+0` | 详情重建+recency 排序(145-176) |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 「共享基建+闭包注入」优于「全量复制」** —— checked/store 泛型 + 闭包参数。**为什么**:AGENTS 说「复制完整三件套」,但存储/索引纪律若逐家复制,一次安全修复要改 18 家;泛型基建让纪律单点演进。**不这样会怎样**:某家漏掉索引修复,坏索引静默丢账号。**失效条件**:闭包签名变化=全部 provider 编译错误——反而是保护。**影响面**:改 `checked` 签名=全 provider 同步。

**M2 core/GUI 双文件的分工线** —— GUI 多「与运行态相关」的三件(switch_time/惰性轮换/加锁删除);core 保持纯存储。**为什么**:CLI 不跑实例,无需运行态语义;复制最小面进 CLI。**影响面**:新 provider 若 CLI 也要用,按 core 版裁剪。

**M3 query_identity 版本化是查询契约的执行器** —— `docs/query-and-migration-rules.md` 要求查询字段有身份与维护;identity_revision+maintenance_version 把「哪个账号的身份变了」变成可增量处理的状态。**不这样会怎样**:后台全量重扫(契约禁止)。**影响面**:新增查询字段必须进 query_identity 组成。

**M4 目标 App 凭据加密是「敌友识别」问题** —— instance 件要写 Windsurf 认识的格式(v10 CBC/GCM/DPAPI)。**为什么**:不改目标 App 二进制的唯一办法是按它的加密规则写它的存储;三平台密钥来源不同(Keychain/DPAPI/secret-tool)。**失效条件**:目标 App 升级加密格式(v11)——代码里已有 v10/v11 分支预判。**影响面**:目标 App 大版本升级是该件的高风险变更点。

**M5 多源兜底解析是「历史数据兼容带」** —— resolve_account_api_key 三级兜底。**为什么**:凭据可能来自旧版导出/auth_status 快照/特征 token;兜底链让新旧账号都能解析。**失效条件**:兜底顺序决定优先级——改顺序会改变同字段多源时的取值。**影响面**:31 篇实例链。

### 2.5 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| `checked`/`store` 签名 | 全部 provider 调用点 |
| kind 字符串 | 11 篇加密 kind 语义、备份说明 |
| 新 provider | 1.3 六步清单+四个身份问题(10 篇) |
| 目标 App 加密升级 | v10/v11 分支+31 篇 |
| 前端工厂 | 41 篇缓存键约定(agtools.*) |

**本篇未覆盖**:各 provider OAuth 细节(31-34 篇);provider_account_index.rs 内部(调用面已证 `[源码未确认]`);workbuddy/grok/zed 等其余 provider 逐家深潜(同模式,差异点用矩阵,34 篇)。

---

## 3. 证据、缺口与源码索引

- **已回核**:windsurf_account.rs 双版 24-176/24-205 全段;windsurf_instance.rs 95-125、219-244、294-409;kiro_oauth/claude provider 符号;前端工厂符号。
- **`[推断]`**:「AGENTS『复制三件套』与共享基建并存」由 windsurf 双版对照与泛型调用面推断。
- **`[源码未确认]`**:见 2.5 未覆盖清单。
- **源码索引**:`crates/cockpit-core/src/modules/windsurf_account.rs:48:load_account;62:save_account_file;87:index_store;111:repair_account_index_from_details;157:upsert_account_record`;`src-tauri/src/modules/windsurf_account.rs:63:schedule_account_rewrite_if_unchanged调用点;84:write_account_preserving_switch_time调用点;145:repair_account_index_from_details;195:upsert_account_record`;`crates/cockpit-core/src/modules/windsurf_instance.rs:98:resolve_account_api_key;220:get_windows_encryption_key;372:encrypt_secret_payload`;`src-tauri/src/modules/kiro_oauth.rs:91:KiroIdcDeviceAuthorizationResponse;2570:start_login`;`src-tauri/src/modules/claude_account_oauth_provider.rs:14:ClaudeApiKeyProviderConfig`;`src/stores/createProviderAccountStore.ts:77:createProviderAccountStore`。
- **关联**:10(存储纪律)、11(加密)、12(回环)、13(迁移)、14(命令契约)、31-34(实例篇)。

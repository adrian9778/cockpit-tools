# Provider 矩阵与差异一览

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:各账号 provider 的三件套**存在性矩阵**(当日文件枚举生成)、认证方式差异、逻辑所在 crate、命令族规模;本篇是索引篇——逐家深潜见 30-33(Codex/Antigravity 在 10-28)。

## 0. 结论速览

### 0.1 这张矩阵怎么读

每行一个 provider,三列回答「三件套在不在 GUI 侧、逻辑住在哪个 crate、命令族多大」。矩阵由 `ls src-tauri/src/modules/` 当日枚举生成,不是推断;core 侧平行件(CLI 共用)另行标注。

### 0.2 三件套存在性矩阵(GUI 侧,当日枚举)

| Provider | account | instance | oauth 件 | 逻辑所在 crate | 命令族(14 篇) | 深潜篇 |
|---|---|---|---|---|---|---|
| Windsurf | ✓ | ✓ | ✓(2445 行) | GUI 为主+core 平行 | 18 | 31 |
| Kiro | ✓ | ✓ | ✓(GUI 3333+core 2657) | **core 重逻辑**(CLI 共用) | 16 | 32 |
| Claude | ✓(9 分片门面) | ✓ | ✓(命名变体:`claude_account_oauth_provider.rs` 1037 行) | GUI 为主 | 30 | 33 |
| WorkBuddy | ✓ | ✓ | ✓ | GUI 为主 | 31 | 同模式 |
| Grok | ✓ | ✓ | ✓ | GUI 为主+native 网关头(26 篇) | 21 | 同模式 |
| Zed | ✓ | ✓ | ✓ | GUI 为主 | 21 | 同模式 |
| Trae | ✓ | ✓ | ✓ | GUI 为主 | 25 | 同模式 |
| Cursor | ✓ | ✓ | ✓ | GUI 为主 | 16 | 同模式 |
| Minimax Code | ✓ | ✓ | ✓ | GUI 为主 | 24 | 同模式 |
| GitHub Copilot | ✓ | ✓ | ✓ | GUI 为主 | —(见 14 篇) | 同模式 |
| CodeBuddy | ✓ | ✓ | ✓ | GUI 为主;另有 `codebuddy_cn_*` 双变体 | —(cn 另计) | 同模式 |
| Qoder | ✓ | ✓ | —(oauth 件在 **core**:core 有 `qoder_oauth.rs`) | core 重逻辑 | 17 | 同模式 |
| Qoder CN | 见 qoder 系(cn 变体,文件命名未单独匹配 `[待核]`) | | | | 20 | 同模式 |
| Codex | 23 分片门面 | —(实例经本地访问网关,26 篇) | codex_oauth.rs 2269 行(12 篇) | 双 crate 平行 | 193 | 20-28 |
| Antigravity | core account.rs(10 篇) | instance.rs | oauth.rs(12 篇 Google client) | 双 crate 平行 | 32(commands::account::) | 10/11 |

---

## 1. 差异轴总表

### 1.1 认证流类型(最大的变化轴,30 篇 M 节)

| 类型 | Provider | 特征 |
|---|---|---|
| 浏览器 OAuth(回环回调) | Windsurf(GitHub)、Antigravity(Google)、Codex(ChatGPT,12 篇) | 12 篇回环服务器五件流 |
| 设备授权流 | Kiro(AWS IDC) | 两步:注册客户端→设备码轮询 |
| API Key + 供应商配置 | Claude(双轨)、Cursor、Minimax Code 等 | 结构化配置对象随账号 |
| 多轨并存 | Claude(API Key+OAuth)、Windsurf(OAuth+密码+本地收编) | 31/33 篇 |

### 1.2 逻辑所在 crate 的三种分布

| 分布 | Provider | 原因(30 篇 M1/M2) |
|---|---|---|
| GUI 为主 | 多数 | 实例/回环是 GUI 设施 |
| core 重逻辑 | Kiro、Qoder(oauth) | CLI 需要同一凭据逻辑 |
| 双 crate 平行 | Windsurf/Codex/Antigravity | GUI 多运行态三件,core 保持纯存储 |

### 1.3 目标 App 凭据存储格式(instance 件的隐藏差异)

| 形态 | Provider | 说明 |
|---|---|---|
| Chromium 式加密(v10/v11) | Windsurf | 31 篇 M2;同类 Electron 工具同型 |
| VSCode 系 state.vscdb | Windsurf(候选扫描)/部分 | 31 篇 |
| 自有格式 | 逐家 `Xxx_instance` 内实现 | 深潜按需 |

---

## 2. 使用指南

### 2.1 按任务找篇目

| 任务 | 先读 |
|---|---|
| 新增 provider | 30 篇 1.3 六步+10 篇四问 |
| 排查某家登录失败 | 12 篇(回环)→对应实例篇差异节 |
| 排查某家切换后凭据不生效 | 30 篇 M4(目标 App 加密)→实例篇 |
| 改共享索引基建 | 30 篇 2.5 联动表(全部 provider) |

### 2.2 本篇未覆盖

- 各家命令逐个签名(按需用 `sr_tools.py outline <文件>` 生成);
- qoder_cn 文件命名核实 `[待核]`;github_copilot/codebuddy 命令计数见 14 篇 grep;
- WorkBuddy/Grok/Zed/Trae/Cursor/Minimax 逐家深潜——**模式同构,差异点建议按需增补实例篇**(当前用本矩阵+30 篇覆盖)。

---

## 3. 证据、缺口与源码索引

- **已回核**:三件套存在性为当日 `ls src-tauri/src/modules/` 枚举;命令族计数见 14 篇;深潜篇行号各自已核。
- **`[待核]`**:qoder_cn 命名;GitHub Copilot 命令数。
- **源码索引**:`src-tauri/src/modules/`(三件套命名法 `Xxx_account/_instance/_oauth`);core 平行件:`crates/cockpit-core/src/modules/` 同名文件(windsurf/kiro/cursor/qoder/codebuddy/trae/minimax_code/github_copilot/grok)。
- **关联**:30(模式)、31-33(实例)、14(命令族)、10-11(共享存储)。

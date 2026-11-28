# Cockpit CLI(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:`crates/cockpit-cli` 全部两个源文件(list/switch/quota 直连 core + account/api-service 走 WebSocket 自动化协议);GUI 侧自动化服务器实现只给指针不展开。

## 0. 结论速览

### 0.1 现在能做什么

`cockpit-cli` 提供两类能力:① 直读本地账号库的三个查询/切换命令(`list` / `switch` / `quota`,仅 Codex、Cursor、GitHub Copilot 三平台);② `account` 与 `api-service` 两组子命令,通过 WebSocket 连到**正在运行的 GUI**执行切号与 API 服务池管理。GUI 没开时第二类直接报「host unavailable」。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | CLI 只 398 行两个文件:`crates/cockpit-cli/src/main.rs`(211)+ `crates/cockpit-cli/src/automation.rs`(187),clap 派生子命令 | `crates/cockpit-cli/src/main.rs` · `enum Commands` `+0~+26`(行 39) |
| 2 | 直连命令仅支持三平台:`Platform` 枚举 = Codex/Cursor/Copilot,参数大小写不敏感 | `crates/cockpit-cli/src/main.rs` · `enum Platform` `+0`(行 21);`#[arg(value_enum, ignore_case = true)]` |
| 3 | `list` 输出表格(ID/Email/Plan/Tags),各平台走 core 专属函数:codex 用 `list_accounts_checked`,cursor/copilot 用 `list_accounts_for_cli`,可带 Warning 到 stderr | `crates/cockpit-cli/src/main.rs` · `list_accounts` `+0~+39`(行 90) |
| 4 | `switch` 的账号选择器:精确 ID 优先,否则唯一邮箱(大小写不敏感);邮箱重名报「Use an account ID」,找不到报「Account not found」 | `crates/cockpit-cli/src/main.rs` · `resolve_account_id` `+0~+17`(行 132) |
| 5 | 自动化子命令经**状态文件**发现 GUI:`config::get_server_status_path()` 读不到即「hostUnavailable」 | `crates/cockpit-cli/src/automation.rs` · `run` `+0~+10`(行 127) |
| 6 | 传输 = `ws://127.0.0.1:{ws_port}` + 信封 `{type, payload:{version, request_id, auth_token, command}}`;connect 5s 超时、操作 120s 超时、request_id 关联响应 | `crates/cockpit-cli/src/automation.rs` · `request` `+0~+30`(行 140) |
| 7 | 协议版本不一致报 `version_mismatch`;auth_token 为空报 `unauthorized` | `crates/cockpit-cli/src/automation.rs` · `request +1~+13` |
| 8 | 输出支持 `--json`(紧凑)/默认 pretty;Outcome::Error 以 `code: message` 形式进 anyhow | `crates/cockpit-cli/src/automation.rs` · `print_data` `+0`(行 117)、`run +11~+13` |
| 9 | 错误文案走 i18n `message("common.automation.*")`,CLI 内多语言 | `automation.rs` 多处调用点 |

## 1. 生产视角

### 1.1 使用方式与前提

```bash
cockpit-cli list codex            # 表格列出 Codex 账号
cockpit-cli switch cursor <ID或唯一邮箱>
cockpit-cli quota copilot         # 查该平台配额查询可用性
cockpit-cli account <子命令>       # 经 GUI 的自动化协议
cockpit-cli api-service <子命令>   # 经 GUI 的自动化协议(成员/加入/移出)
```

- 前提:直连命令只要账号库在;自动化命令要求 **GUI 正在运行**(有状态文件、端口活着)。
- 失败表现:GUI 未运行 → 「host unavailable」;版本不匹配 → `version_mismatch`;未授权 → `unauthorized`;邮箱歧义 → 明确要求用 ID。

### 1.2 生产流程图

```mermaid
flowchart TD
    A[终端执行 cockpit-cli] --> B{哪类命令?}
    B -->|list/switch/quota| C[直读 cockpit-core 账号库<br/>stdout 表格]
    B -->|account/api-service| D{状态文件存在?}
    D -->|否| E[报 host unavailable]
    D -->|是| F{版本一致? auth_token 在?}
    F -->|否| G[version_mismatch / unauthorized]
    F -->|是| H[ws 连 GUI → 发请求 → 等同 request_id 响应]
    H --> I[stdout: JSON 或 pretty]
```

- 分支:三类平台各自有 Warning 通道(stderr);JSON 开关只影响输出格式。
- 终点:切换结果落在账号库当前账号上(与 GUI 共享同一数据)。

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 命令定义 | `crates/cockpit-cli/src/main.rs` · `enum Commands` `+0`(行 39)、`enum Platform` `+0`(行 21) |
| 展示模型 | `crates/cockpit-cli/src/main.rs` · `struct AccountDisplay` `+0`(行 68,`#[derive(Serialize, Tabled)]`) |
| 直连列表 | `crates/cockpit-cli/src/main.rs` · `list_accounts` `+0`(行 90;core 调用点 `+3/+10/+19`) |
| 账号解析 | `crates/cockpit-cli/src/main.rs` · `resolve_account_id` `+0`(行 132) |
| 子命令协议 | `crates/cockpit-cli/src/automation.rs` · `enum AccountCommand` `+0`(行 17)、`enum ApiServiceCommand` `+0`(行 35)、`enum ServerStatus` `+0`(行 48) |
| 分发 | `crates/cockpit-cli/src/automation.rs` · `run_account` `+0`(行 75)、`run_api_service` `+0`(行 108) |
| 传输 | `crates/cockpit-cli/src/automation.rs` · `run` `+0`(行 127)、`request` `+0`(行 140;超时常量 `+14/+27`) |
| 服务端协议 | `crates/cockpit-core/src/modules/automation_protocol.rs`(协议类型共享 `[源码未确认]`:服务端 accept 循环在 GUI 侧,未读) |
| 入口 | `crates/cockpit-cli/src/main.rs` · `main` `+0`(行 152,`#[tokio::main]`) |

### 2.2 真实数据流(自然语言)

`switch codex some@mail.com`:clap 解析进 `Commands::Switch`,先 `list_accounts(Platform::Codex)` 从 core 拉全表(`codex_account::list_accounts_checked` 带健康检查语义),再 `resolve_account_id` 按精确 ID → 唯一邮箱两级解析,歧义与缺失都有专属错误文案;解析出的 ID 交给切换逻辑写当前账号。`account` 子命令则是另一条路:`run` 先读服务器状态文件,拿到端口与 token;`request` 校验 `automation_version == VERSION`(GUI 升级而 CLI 没跟上时报 version_mismatch)、token 非空,然后拨 `ws://127.0.0.1:{port}`,发 `{type: REQUEST_TYPE, payload:{version, request_id: uuid, auth_token, command}}`,循环收消息直到出现 `type == RESPONSE_TYPE` 且 `payload.requestId` 等于自己的请求——别的推送事件被跳过;整体套 120ms连接/120s 操作双超时,Outcome::Ok 打印、Outcome::Error 转 anyhow 错误。

### 2.3 开发实现图

```mermaid
sequenceDiagram
    participant CLI as cockpit-cli
    participant SF as 服务器状态文件
    participant GUI as GUI 自动化服务器
    CLI->>SF: 读 status(port/token/version)
    alt 缺失
        SF-->>CLI: hostUnavailable
    else 正常
        CLI->>GUI: ws connect (5s 超时)
        CLI->>GUI: {REQUEST_TYPE, request_id, auth_token, command}
        loop 收消息
            GUI-->>CLI: 事件(非本请求则跳过)
            GUI-->>CLI: {RESPONSE_TYPE, requestId 匹配}
        end
        CLI->>CLI: Outcome::Ok→stdout / Error→exit 非0
    end
```

### 2.4 与 GUI 命令层的分工

| 维度 | cockpit-cli | Tauri 命令层(14 篇) |
|---|---|---|
| 调用方 | 终端/脚本 | WebView 前端 |
| 覆盖平台 | 仅 codex/cursor/copilot(直连) | 全部 provider |
| 传输 | 进程内 core 调用 + WS 协议 | Tauri IPC |
| 错误 | anyhow + i18n 文案 | `Result<_, String>` |
| 前提 | 账号库在;自动化需 GUI 运行 | GUI 运行 |

## 3. 证据、缺口与源码索引

- 已回核:两文件全部符号 outline;`crates/cockpit-cli/src/main.rs` 行 39-153 与 `crates/cockpit-cli/src/automation.rs` 行 100-175 函数体。
- `[源码未确认]`:GUI 侧 WebSocket 服务器与 `Operation` 完整枚举(automation.rs 行 1-75 未读的 `Operation` 定义);`config::get_server_status_path` 的具体路径。
- `[推断]`:`list_accounts_checked` 的「健康检查」语义由命名推断。
- 源码索引:`crates/cockpit-cli/src/main.rs:21:Platform;39:Commands;68:AccountDisplay;90:list_accounts;132:resolve_account_id;153:main`;`crates/cockpit-cli/src/automation.rs:17:AccountCommand;35:ApiServiceCommand;48:ServerStatus;75:run_account;108:run_api_service;117:print_data;127:run;140:request`。
- 关联:10(账号库)、14(IPC 对比)、52(CI 中 CLI 相关测试)。

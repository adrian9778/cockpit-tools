# Cockpit CLI

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:`crates/cockpit-cli` 全部两个源文件(`crates/cockpit-cli/src/main.rs` 211 行、`crates/cockpit-cli/src/automation.rs` 187 行):list/switch/quota **直连 core**、account/api-service **走 WebSocket 自动化协议**;GUI 侧自动化服务器只给指针不展开。**不覆盖**:GUI 自动化服务器内部(23 篇)、core 存储语义(10 篇)。

## 0. 结论速览

### 0.1 这个 CLI 现在能做什么

`cockpit-cli` 有**两个面**:①直连面——`list`/`switch`/`quota` 直接读写本地账号存储,**不要求 GUI 在运行**;②自动化面——`account`/`api-service` 子命令经 WebSocket 连到正在运行的 GUI,让 GUI 执行完整操作(切号、API 服务成员管理)。输出跟随用户语言设置(和 GUI 同一份 i18n),`--json` 给脚本消费。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 五个子命令两组:直连(List/Switch/Quota)+自动化(Account/ApiService),平台参数大小写不敏感 | `crates/cockpit-cli/src/main.rs` · `Commands` `+0`(38-65) |
| 2 | 直连 Switch 语义 = 「为默认客户端档案选账号」,接受**精确账号 ID 或唯一邮箱** | `crates/cockpit-cli/src/main.rs` · `Commands::Switch` docstring(49-53) |
| 3 | 自动化面协议:状态文件给 `{ws_port, auth_token, automation_version}` → `ws://127.0.0.1:{port}` → 单请求单回复 | `crates/cockpit-cli/src/automation.rs` · `struct ServerStatus` `+0`、`request` `+0` |
| 4 | **双版本门**:连接前查 `automation_version`,回复校验 `Reply.version`,不符即断(`AUTOMATION_VERSION_MISMATCH`) | `crates/cockpit-cli/src/automation.rs` · `request` `+0~+7` |
| 5 | 回复按 **requestId 匹配**(`uuid v4`),其余消息全部忽略——并发/广播消息不串台 | 同文件 · `request` 循环体 |
| 6 | 超时三档:连接 5 秒、整请求 120 秒、流断开;错误码英文(`AUTOMATION_*`)+人话消息走 i18n | 同文件 · `request` `+14~+55` |
| 7 | CLI 文案随 GUI 语言配置(`config::get_user_config().language` → `i18n::translate`) | 同文件 · `message` `+0` |
| 8 | 输出两态:`--json` 紧凑 JSON / 默认 pretty;错误统一 `code: message` 走非零退出 | 同文件 · `print_data` `+0`、`run` `+0` |

---

## 1. 生产视角

**小结**:CLI 的两个使用者——人(交互终端)与脚本(CI/自动化);两面的可用前提完全不同,这是使用前唯一要弄清的事。

### 1.1 参与者、真实入口与前置条件

| 命令 | 前提 | 典型使用者 |
|---|---|---|
| `cockpit-cli list <platform>` / `switch <platform> <账号>` / `quota <platform>` | 无(GUI 可不在) | 人:快速查/切;脚本:读数据 |
| `cockpit-cli account platforms/list/quota/switch`、`api-service members/add/remove` | **GUI 正在运行**且自动化服务可用 | 脚本:让 GUI 执行带副作用的完整操作 |
| 全局 `--json` | 无 | 脚本解析 |

**前置条件(自动化面)**:GUI 写过服务器状态文件(含端口+令牌+版本);令牌非空;版本与 CLI 匹配。

### 1.2 生产主流程图

```mermaid
flowchart TD
    U[终端: cockpit-cli …] --> C{哪一组命令}
    C -->|list/switch/quota| CORE[直连 cockpit-core<br/>读写本地存储]
    CORE --> OUT[表格/JSON 输出]
    C -->|account/api-service| ST{读服务器状态文件}
    ST -->|失败| EH[hostUnavailable 人话错误<br/>非零退出]
    ST -->|成功| V{版本一致且令牌非空?}
    V -->|否| EV[version_mismatch / unauthorized]
    V -->|是| WS[ws://127.0.0.1:port 连接 5s 上限]
    WS --> REQ[发 Request{uuid, 令牌, 操作}<br/>等回复 120s 上限]
    REQ --> R{requestId 匹配的回复}
    R -->|Ok| OUT
    R -->|Error| OUT2[「code: message」非零退出]
    R -->|超时/断开| OUT3[AUTOMATION_TIMEOUT/DISCONNECTED]
```

- **前提**:直连面要存储可读;自动化面要 GUI 在跑。
- **分支**:两面的错误表现不同(直连=core 错误;自动化=协议错误码)。
- **终点**:成功=stdout 数据;失败=非零退出+stderr 语义错误。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出 | 失败时 |
|---|---|---|---|---|
| 直连查询 | 平台名(忽略大小写) | core 存储查询 | 表格(Tabled)或 JSON | core 错误消息 |
| 直连切换 | ID 或唯一邮箱 | core 切默认档案 | 更新后的账号 | 邮箱不唯一即失败 |
| 自动化请求 | 子命令+参数 | 状态文件→WS→Request | Outcome::Ok 数据 | 版本/令牌/超时/断开四类 |
| 输出 | Value | `--json`?紧凑:pretty | stdout | — |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到 | 底层 |
|---|---|---|
| GUI 没开却跑 `account list` | 「(本地化)host unavailable」非零退出 | 状态文件读不到 |
| GUI 升级后旧 CLI 连新 GUI | 「version_mismatch: …」 | automation_version 双向校验 |
| 状态文件存在但令牌为空 | 「unauthorized: …」 | 空令牌拒绝 |
| GUI 卡死不回 | 120 秒后「responseTimeout」 | 总超时 |
| 平台名拼错 | 「(本地化)invalid platform (xxx)」 | `AccountPlatform::ALL` 白名单 |
| 邮箱命中多个账号(直连 switch) | 报错(要求唯一) | docstring「a unique email address」 |

**边界与非目标**:直连面**不做**带 GUI 副作用的操作(托盘/缓存/实例联动);自动化面不做离线工作;CLI 不监听事件(单请求单回复)。

### 1.5 一次真实操作示例

**主例:脚本里让 GUI 切号**

1. 运行 `cockpit-cli account switch codex <account_id> --json`。
2. CLI 读 GUI 写的服务器状态文件 → 校验版本一致、令牌非空 → 连 `ws://127.0.0.1:{ws_port}`(5 秒上限)。
3. 发送 `{"type":REQUEST_TYPE,"payload":{version, request_id, auth_token, command: Switch{platform:"codex", account_id}}}`。
4. GUI 侧执行完整切号(其结果/联动在 23 篇),回 `{"type":RESPONSE_TYPE,"payload":{version, requestId, outcome}}`;CLI 只认 requestId 匹配的那条。
5. `Outcome::Ok` → stdout 打印紧凑 JSON;脚本拿到结构化结果。若 GUI 半途重启 → 连接断 → `AUTOMATION_DISCONNECTED` 非零退出。

**失败对照**:GUI 升级到新协议版本后,旧 CLI 仍发请求 → 连接建立但 `Reply.version` 不符 → 立即 `AUTOMATION_VERSION_MISMATCH`——不会把新协议回复误解析。

---

## 2. 开发视角

**小结**:398 行两文件;直连面靠 core 复用,自动化面靠 core 的 `automation_protocol` 常量保证协议对齐。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 命令定义与分派 | `crates/cockpit-cli/src/main.rs` · `Commands` `+0`、`Platform` `+0`、`main` `+0`(153) | clap;AccountDisplay(Tabled) |
| 直连面 | `crates/cockpit-cli/src/main.rs` 157-204(List/Switch/Quota 调 core) | 函数体未逐行读,语义来自命令 docstring |
| 自动化命令 | `crates/cockpit-cli/src/automation.rs` · `AccountCommand` `+0`、`ApiServiceCommand` `+0`、`run_account` `+0`、`run_api_service` `+0` | Operation 映射 |
| 协议客户端 | 同文件 · `run` `+0`(127)、`request` `+0`(140)、`struct ServerStatus` `+0`、`print_data` `+0`(117)、`message` `+0`(56)、`parse_platform` `+0`(61) | 全文已读 |
| 协议常量 | `crates/cockpit-core/src/modules/automation_protocol.rs` · `Const:VERSION` `+0`、`Const:REQUEST_TYPE` `+0`、`Const:RESPONSE_TYPE` `+0`、`enum Operation` `+0`、`enum Outcome` `+0`、`struct Request` `+0`、`struct Reply` `+0` | CLI/GUI 共用;内部结构未逐行读 |
| 状态文件路径 | core `crates/cockpit-core/src/modules/config.rs` · `get_server_status_path`(调用点 `crates/cockpit-cli/src/automation.rs` 118) | GUI 写、CLI 读 |
| GUI 侧服务器 | 仅指针:自动化服务器实现在 GUI(23 篇展开) | 本篇不展开 |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 | 失败 |
|---|---|---|---|---|---|
| C1 | shell | 同步 | `main` `+0` | clap 解析→子命令分派(157/167/199/205) | 参数错误 clap 自带提示 |
| C2 | `main` 直连分支 | 同步 | cockpit-core 存储函数 | List/Switch/Quota | core 错误 |
| C3 | `main` 自动化分支 | 异步 | `run_account` `+0`(75)/`run_api_service` `+0`(108) | 子命令→`Operation` | 平台白名单失败 |
| C4 | `run` `+0` | 读 | `get_server_status_path`(调用点 118) | 读文件+serde | 「hostUnavailable」 |
| C5 | `request` `+0~+7` | 门禁 | 版本+令牌检查 | 双版本门 | version_mismatch/unauthorized |
| C6 | `request` `+11` | 连接 | `connect_async(ws://127.0.0.1:port)` | 5s timeout | AUTOMATION_CONNECT_TIMEOUT |
| C7 | `request` `+20~+50` | 请求 | send+循环收 | requestId 匹配;Reply.version 校验 | VERSION_MISMATCH/DISCONNECTED/120s 超时 |
| C8 | `run` `+9~+11` | 输出 | `print_data` | Ok→JSON;Error→`{code}: {message}` | — |

### 2.3 字段、转换、状态、持久化

| 数据 | 结构 | 锚点 | 去向 |
|---|---|---|---|
| 状态文件 | `{ws_port, auth_token, automation_version}` | `ServerStatus` `+0` | GUI 写盘,CLI 读 |
| 请求 | `Request{version, request_id, auth_token, command}` 包在 `{"type":REQUEST_TYPE}` | `request` `+0` | WS 文本帧 |
| 回复 | `Reply{version, outcome}`;`Outcome::Ok{data}|Error{code,message}` | core `automation_protocol` | stdout/错误 |
| 输出 | pretty/compact JSON 或 Tabled 表格 | `print_data` `+0` | stdout |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 为什么有两面:直连读、自动化写** —— 直连面只做「读存储/切默认档案」,自动化面把带 GUI 副作用的操作(完整切号、API 服务成员变更)交给运行中的 GUI。**为什么**:GUI 内存里有一堆缓存/托盘/实例联动,CLI 直改存储会造成「文件改了、界面没跟」的漂移;让 GUI 执行则天然一致。**不这样会怎样**:CLI 切号后 GUI 列表还显示旧当前账号。**失效条件**:GUI 不在运行时自动化面完全不可用——这正是直连面存在的意义(离线可查)。**影响面**:新能力归属判断:「只读/改档案→直连;带副作用→自动化」。

**M2 本地回环也要令牌** —— 状态文件带 auth_token,空令牌拒绝。**为什么**:`ws://127.0.0.1` 上同机任何进程都能连;没有令牌,恶意/误操作的本地进程可以随意切号改配置。**不这样会怎样**:本机任意脚本可操控用户的账号切换。**失效条件**:状态文件被本机其他用户读取(它本身不受 11 篇加密管)——令牌只防「瞎连」,不防「能读文件的进程」。**影响面**:状态文件权限;GUI 侧令牌轮换(23 篇)。

**M3 requestId 匹配防串台** —— 回复只认 `payload.requestId == 发出的 uuid`,其余消息跳过。**为什么**:WS 上可能有广播事件与其他请求的回复;不匹配会拿到别人的结果。**不这样会怎样**:并发两个 CLI 进程时 A 拿到 B 的回复。**影响面**:GUI 侧回复必须原样回 requestId;协议演进不能删该字段。

**M4 双版本门:连接前+回复后** —— 先查状态文件里的 `automation_version`,再查每条 `Reply.version`。**为什么**:两次检查分别拦截「旧 CLI 对新 GUI」与「协议中途变更」;只查一处会漏掉静默不兼容。**不这样会怎样**:serde 解析新字段失败或语义错位,表现为诡异错误而非明确的版本不匹配。**影响面**:改协议常量必须同步 bump 两侧;错误文案靠 i18n 的 versionMismatch。

**M5 超时分级** —— 连接 5s/请求 120s/断开即报。**为什么**:连接失败和「接上了但卡住」是两种故障;120 秒给 GUI 侧长操作(切号含启动)留时间。**失效条件**:GUI 侧操作超 120 秒(极端网络)会误报超时——但操作其实可能已完成,CLI 重查即可。**影响面**:脚本重试逻辑要按幂等性区分。

**M6 CLI 说用户的话** —— `message()` 走 GUI 的语言配置。**为什么**:CLI 与 GUI 是同一用户的工具,语言不一致显得割裂;错误码仍是英文稳定键(脚本可判)。**影响面**:新增 CLI 文案要进 i18n 资源(44 篇键同步机制)。

### 2.5 开发实现图

```mermaid
flowchart LR
    subgraph CLI[cockpit-cli 两文件]
        MAIN[main.rs<br/>clap 分派] --> DIRECT[直连: core 存储<br/>list/switch/quota]
        MAIN --> AUTO[automation.rs<br/>account/api-service]
    end
    DIRECT --> CORE[(本地账号存储<br/>GUI 可不在)]
    AUTO --> SF[(服务器状态文件<br/>port+token+version)]
    SF --> V{版本/令牌双门}
    V --> WS[ws://127.0.0.1:port<br/>5s 连接/120s 请求]
    WS --> GUI[GUI 自动化服务器<br/>23 篇展开]
    GUI --> OUT[(Outcome Ok/Error)]
    OUT --> P[print_data / anyhow 错误]
    P --> T[(stdout/stderr)]
```

- **前提**:直连面只要存储;自动化面要 GUI+状态文件。
- **分支**:四类协议失败各自有码。
- **终点**:结构化输出或非零退出。

### 2.6 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| `automation_protocol` 常量/结构 | CLI 与 GUI 两侧同时 bump `VERSION`;23 篇服务器端 |
| 子命令新增 | `crates/cockpit-cli/src/main.rs` 分派 + `Operation` 变体 + GUI 侧 handler |
| 状态文件字段 | GUI 写入方(23 篇)与 CLI `ServerStatus` 同步 |
| 新 CLI 文案 | i18n 资源键(44 篇键同步检查) |
| 直连面新命令 | 坚持只读/改档案边界(M1) |

**本篇未覆盖**:GUI 自动化服务器端(23 篇);`crates/cockpit-cli/src/main.rs` 直连分支函数体 157-204(未逐行读 `[源码未确认]`);`automation_protocol.rs` 内部结构(常量与类型名已证,字段细节未逐行读 `[源码未确认]`)。

---

## 3. 证据、缺口与源码索引

- **已回核**:`crates/cockpit-cli/src/main.rs` 1-70、153-211;`crates/cockpit-cli/src/automation.rs` 全文 187 行。
- **`[推断]`**:「直连面离线可用」由直连分支不引用状态文件推断;「自动化面操作带 GUI 副作用」由 Operation::Switch 与直连 Switch 的语义差推断(服务端未读)。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`crates/cockpit-cli/src/main.rs:21:Platform;39:Commands;153:main;157:List分支;167:Switch分支;199:Quota分支;205:Account分支`;`crates/cockpit-cli/src/automation.rs:17:AccountCommand;35:ApiServiceCommand;48:ServerStatus;56:message;117:print_data;127:run;140:request`。
- **关联**:10(core 存储)、23(GUI 自动化服务器)、44(i18n)、50(状态文件所在数据目录)。

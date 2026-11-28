# Codex 会话管理与 CLI 守护进程

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:①会话管理器——跨实例的会话列表/回收站/同步/导出导入/token 统计(以 UI 面为纲,后端模块给指针);②**CLI 守护进程控制面**——官方 Codex CLI app-server 是跨 profile 共享的,账号/档案变更后 GUI 通知并可按需重启(Unix 控制 socket/Windows 分支);③**自动化服务器**(15 篇 CLI 的服务器端)——状态文件、端口、令牌、协议版本。**不覆盖**:会话后端模块内部(索引/投影/修复,`[源码未确认]`)、注入式恢复(24 篇)、CLI 客户端(15 篇)。

## 0. 结论速览

### 0.1 这项能力现在能做什么

会话管理器让用户在一个界面里管理**所有 Codex 实例**的会话:按工作目录分组浏览、查 token 消耗、删除进回收站、在实例间同步、导出为 ZIP 再导入。CLI 守护进程面解决一个隐蔽问题:**官方 CLI 的守护进程(app-server)是跨 profile 共享的**,Cockpit 换了账号/档案后,旧守护进程还拿着旧凭据——GUI 检测到变更就提示「需要重启守护进程」,确认后经控制 socket 重启并校验工作区。自动化服务器则是 15 篇 CLI 的另一半:GUI 在本地起 WebSocket,把状态(端口+令牌+协议版本)写进受保护的状态文件供 CLI 连接。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 状态文件字段比 CLI 读的多:GUI 写 `{ws_port, version(应用版本), pid, started_at, auth_token, automation_version}`,CLI serde 只取三字段——前后向兼容靠字段裁剪 | `src-tauri/src/modules/config.rs` · `init_server_status` `+0`(2858-2877);15 篇 `ServerStatus` |
| 2 | 状态文件用**0600 秘密档原子写**(内含 auth_token);写入有日志「服务状态已保存: ws_port=…, pid=…」 | 同文件 · `save_server_status` `+0`(2833-2855) |
| 3 | 端口两段式:配置里的偏好端口(`ws_port`)+运行时实际端口;WS 启动成功后经 `init_server_status` 落定 | 同文件 · `get_preferred_port` `+0`(2820)、`get_actual_port` `+0`(2826) |
| 4 | CLI 守护进程模块的定位一句话:「Notify users after profile changes and restart the shared CLI daemon on request」 | `src-tauri/src/modules/codex_cli_daemon.rs` 模块 docstring(1) |
| 5 | 重启结果三态:`Restarted`/`WorkspaceConfirmed`/`WorkspaceUnconfirmed`;配套错误码 `CODEX_CLI_DAEMON_RESTART_UNCONFIRMED`/`WORKSPACE_MISMATCH` | 同文件 · `enum RestartOutcome` `+0`(29-35) |
| 6 | Unix 控制 socket:`{codex_home}/app-server-control/app-server-control.sock`;**路径过长时回退短运行时 socket**(注释:「Long profile paths can point at a short runtime socket」) | 同文件 · `Const:CONTROL_SOCKET` `+0`、`connect_control_socket` `+0`(37) |
| 7 | 会话列表是**跨实例聚合**的:按工作目录(cwd)分组、token 统计按组懒加载、单飞防重复加载 | `src/components/codex/CodexSessionManager.tsx` · `loadSessions` `+0`(583-627)、`buildGroups` `+0`(84) |
| 8 | 会话同步要求**至少两个实例**并需用户确认;导出先预览再 ZIP 落盘 | 同文件 · `handleSyncSessions` `+0`(877-908)、`handleExportSessions` `+0`(1237) |

---

## 1. 生产视角

**小结**:三块能力的共同点是「官方 CLI 生态的接管面」——会话是 CLI 的历史、守护进程是 CLI 的常驻进程、自动化服务器是给 CLI 兄弟工具(cockpit-cli)的控制通道。

### 1.1 参与者、真实入口与前置条件

| 能力 | 入口 | 前置条件 | 用户可见结果 |
|---|---|---|---|
| 会话管理器 | Codex 账号页的会话管理入口 | 至少一个实例有会话 | 分组列表/token 统计/回收站/同步按钮 |
| 守护进程通知 | 档案变更后的通知条(CodexCliDaemonNotice) | 检测到守护进程与当前配置不一致 | 「重启守护进程」按钮+复制诊断 |
| 自动化服务器 | 随 GUI 启动 | 本地端口可绑 | cockpit-cli 可用(15 篇) |

### 1.2 生产主流程图(守护进程重启,本篇最有价值的流程)

```mermaid
flowchart TD
    C[用户改了账号/档案] --> D{CLI 守护进程是否受影响?}
    D -->|否| NONE[无通知]
    D -->|是| N[通知条: 建议重启共享守护进程]
    N --> U{用户点重启}
    U --> S[经控制 socket 连接守护进程]
    S --> W{工作区校验}
    W -->|一致| OK[WorkspaceConfirmed<br/>守护进程带新配置重启]
    W -->|无法确认| UNC[WorkspaceUnconfirmed<br/>错误码 RESTART_UNCONFIRMED]
    UNC --> DIAG[用户可复制诊断信息]
    OK --> DONE[后续 CLI 会话用新凭据]
```

- **前提**:守护进程在跑(否则无需重启);控制 socket 可连。
- **分支**:工作区确认与否两态;通知可忽略(旧凭据继续用,直到用户主动重启)。
- **终点**:守护进程与新 profile 一致;或用户知情地保持现状。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出 | 失败时 |
|---|---|---|---|---|
| 会话列表 | 实例集合+标题过滤 | 跨实例聚合→cwd 分组 | 会话组 | 单实例失败不拖垮整体 |
| token 统计 | 组内 sessionIds | 懒加载+版本号防旧 | 每会话 token 数 | 静默降级(不阻塞列表) |
| 同步 | 目标实例 | 跨实例复制会话 | 汇总消息 | 少于两实例直接拒绝 |
| 导出 | 选中会话 | 预览→ZIP 写盘 | .zip 文件 | 取消无副作用 |
| 守护进程重启 | 用户确认 | 控制socket→重启→工作区校验 | 三态结果 | 未确认→错误码+可复制诊断 |
| 自动化状态 | WS 端口+令牌 | 0600 原子写状态文件 | cockpit-cli 可连 | 写失败 CLI 报 host unavailable |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到 | 底层 |
|---|---|---|
| 会话列表重复点击加载 | 只发一次请求 | `loadSessionsPromiseRef` 单飞 |
| 旧统计响应晚到 | 不覆盖新数据 | tokenStatsVersionRef 版本号 |
| 只装了一个实例点「同步」 | 「至少需要两个实例才能同步会话」 | 实例数检查 |
| 守护进程拿旧凭据继续跑 | 用户已被告知(通知条可关) | 通知不强制 |
| GUI 重启后 CLI 连不上 | CLI 报「host unavailable」 | 状态文件随 GUI 生命周期 |
| 超长 CODEX_HOME 路径 | 仍能连守护进程 | socket 路径回退 |

**边界与非目标**:会话管理不修改会话内容(只搬移/增删);守护进程重启不改动 CODEX_HOME 数据;自动化服务器只服务 cockpit-cli 协议(不含 /oauth-callback,那是 12 篇的另一个服务器)。

### 1.5 一次真实操作示例

**主例:换号后重启共享 CLI 守护进程**

1. 用户在 Cockpit 里把 Codex 当前账号从 A 切到 B;GUI 检测到共享守护进程仍持有 A 的凭据,弹通知条。
2. 用户点「重启守护进程」→ GUI 经 `{CODEX_HOME}/app-server-control/app-server-control.sock` 连上守护进程下发重启。
3. 重启后做工作区校验:确认守护进程工作区与当前 profile 一致 → `WorkspaceConfirmed`,通知条消失。
4. 此后用户在终端跑 `codex` CLI,守护进程带 B 的凭据工作。

**失败对照**:socket 存在但工作区无法确认(如守护进程半死) → `WorkspaceUnconfirmed`,通知条转为错误态并提供「复制诊断」;用户复制信息反馈——**不会**出现「显示重启成功但 CLI 仍用旧号」的静默错位。

---

## 2. 开发视角

**小结**:三块分别住在 codex_cli_daemon.rs(827 行)、config.rs 状态段、CodexSessionManager.tsx(1600+ 行)+后端会话模块群;自动化 handlers 在 `src-tauri/src/modules/automation/`(全路径见下表)。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 守护进程控制 | `src-tauri/src/modules/codex_cli_daemon.rs` · `Const:CONTROL_SOCKET` `+0`(13)、`enum RestartOutcome` `+0`(32)、`connect_control_socket` `+0`(37)、`managed_daemon_is_idle`(activity 模块再导出) | 827 行;unix 主路径+windows 分支 |
| 守护进程活动 | 同目录 `codex_cli_daemon_activity.rs`(`#[path]` 挂嵌套模块) | idle 判定 |
| 状态文件 | `src-tauri/src/modules/config.rs` · `init_server_status` `+0`(2858)、`save_server_status` `+0`(2833)、`get_preferred_port` `+0`(2820)、`get_actual_port` `+0`(2826) | 0600 原子写 |
| 自动化 handlers | `src-tauri/src/modules/automation/`(mod.rs 385 行+accounts.rs+quotas.rs) | 内部未逐行读 `[源码未确认]` |
| 会话管理器 UI | `src/components/codex/CodexSessionManager.tsx` · `loadSessions` `+0`(583)、`buildGroups` `+0`(84)、`loadTokenStatsForGroups` `+0`(629)、`loadTrashedSessions` `+0`(673)、`handleSyncSessions` `+0`(877)、`handleExportSessions` `+0`(1237)、`openSessionAtInstance` `+0`(1555) | 1600+ 行 |
| 会话后端 | `codex_session_visibility_projects.rs`、`codex_session_history_sanitize.rs`(`create` `+0` 515)等 | 指针;内部未逐行读 |
| 通知 UI | `src/components/CodexCliDaemonNotice.tsx` · `CodexCliDaemonNotice` `+0`(27) | close/copy/restart |
| CLI resume | `src-tauri/src/main.rs` `cli_resume` 分支(01 篇三启动器之一) | 指针 |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 |
|---|---|---|---|---|
| D1 | WS 启动完成(调用点) | 落盘 | `init_server_status` `+0` | 实际端口+新令牌→ServerStatus→0600 原子写 |
| D2 | cockpit-cli(15 篇) | 读 | 同一状态文件 | serde 只取三字段 |
| D3 | 档案变更检测(调用点) | 通知 | `CodexCliDaemonNotice` `+0` | readNotice/close/copy/restart |
| D4 | 用户重启 | 异步 | `connect_control_socket` `+0` | unix socket;长路径回退 |
| D5 | 重启流程 | 校验 | 工作区确认 | RestartOutcome 三态 |
| S1 | 会话管理器挂载 | 异步 | `loadSessions` `+0` | 单飞 promise;跨实例聚合;cwd 分组 |
| S2 | 组展开 | 懒加载 | `loadTokenStatsForGroups` `+0` | 版本号防旧响应(642/647) |
| S3 | 同步按钮 | 确认 | `handleSyncSessions` `+0` | ≥2 实例+确认框→`syncThreadsAcrossInstances` |
| S4 | 导出 | 两段 | 预览→`saveFileDialog`→确认 | zip 过滤器 |

### 2.3 字段、转换、状态、持久化

| 数据 | 结构 | 锚点 | 存储 |
|---|---|---|---|
| 服务状态 | `{ws_port, version, pid, started_at, auth_token, automation_version}` | `init_server_status` `+0` | 0600 JSON,随 GUI 生命周期 |
| 重启结果 | `RestartOutcome`(camelCase) | `enum RestartOutcome` `+0` | 返回调用方/错误码 |
| 会话记录 | `CodexSessionRecord{sessionId, cwd, locations[], …}` | `buildGroups` 使用面 | 各实例 CODEX_HOME(后端读) |
| token 统计 | per-session map+版本号 | `loadTokenStatsForGroups` `+0` | 内存 |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 共享守护进程为什么要「通知+确认」而不是静默重启** —— 模块 docstring 一句话定位;三态结果+错误码。**为什么**:守护进程是**跨 profile 共享**的——静默重启会打断用户正在跑的 CLI 会话;工作区校验(WorkspaceUnconfirmed)防止「重启了但没对齐」的假成功。**不这样会怎样**:换号后 CLI 继续用旧凭据(静默错位),或强制重启打断工作。**失效条件**:windows 分支能力弱于 unix(socket 语义不同)——同一语义两平台实现深度不同。**影响面**:任何「改了 profile」的路径都要评估是否触发通知;24 篇注入恢复也要对齐。

**M2 状态文件是 GUI 生命周期的镜像** —— pid/started_at 进文件;GUI 死了文件内容即过期,CLI 连不上自然报错。**为什么**:让「GUI 在不在」由「能不能连上」判断,而不是 CLI 去猜;pid 供诊断。**不这样会怎样**:陈旧端口/令牌导致 CLI 连到别的进程。**影响面**:状态文件不做 GC——依赖「连接失败=GUI 不在」的判定;15 篇 M2 令牌门。

**M3 会话列表「聚合+懒统计」两层加载** —— 列表先出(快),token 统计按组懒加载(慢),版本号作废旧响应。**为什么**:token 统计要读会话体,慢;列表不能等它。**不这样会怎样**:快速切换分组时旧统计覆盖新分组。**影响面**:新增会话字段同样遵循「列表快、详情慢」两段。

**M4 socket 路径回退** —— 长路径不能建 unix socket(108 字节限制),回退短运行时 socket。**为什么**:CODEX_HOME 带 profile 后缀时路径超限,否则守护进程永远连不上。**影响面**:任何新增 socket 使用都要预防同坑(26 篇网关若有 socket 需复用该模式)。

**M5 会话导出走「预览→确认→落盘」** —— 先 `previewSessionExport` 给用户看清单(可去条目),再写 ZIP。**为什么**:会话可能含敏感上下文;预览让用户知情,去条目让导出可控。**影响面**:导入侧对应「预览/选择就绪项」(1447 起)。

### 2.5 开发实现图

```mermaid
flowchart LR
    subgraph CLI_daemon[CLI 守护进程面]
        CHANGE[档案变更检测] --> NOTICE[CodexCliDaemonNotice]
        NOTICE -->|用户重启| SOCK[控制 socket<br/>长路径回退]
        SOCK --> RES{工作区校验}
        RES -->|Confirmed| OKC[守护进程带新配置运行]
        RES -->|Unconfirmed| DIAG[错误码+复制诊断]
    end
    subgraph AUTO[自动化服务器]
        WS[WS 启动] --> INIT[init_server_status<br/>0600 原子写]
        INIT --> SF[(状态文件<br/>port/pid/token/version)]
        SF --> CLICLI[cockpit-cli(15 篇)]
        WS --> H[automation/ handlers<br/>accounts/quotas]
    end
    subgraph SESS[会话管理器]
        UI[CodexSessionManager] --> AGG[跨实例聚合<br/>单飞+cwd 分组]
        UI --> ST[token 统计懒加载+版本号]
        UI --> TR[回收站/同步/导出导入]
    end
```

- **前提**:守护进程/WS/实例各自在线。
- **分支**:确认/未确认;单实例/多实例。
- **终点**:三方各自与当前 profile 对齐。

### 2.6 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| `ServerStatus` 字段 | CLI `ServerStatus` serde 兼容(裁剪式解析);15 篇 M2 |
| `RestartOutcome`/错误码 | 前端通知条文案与 i18n |
| 控制 socket 路径 | 长路径回退必须保留(M4) |
| 会话聚合字段 | 后端会话模块与 UI 两段加载约定(M3) |
| automation handlers | 协议常量两侧 bump(15 篇 M4) |

**本篇未覆盖**:会话后端模块群内部(索引/投影/修复 `[源码未确认]`);`automation/` handlers 内部 `[源码未确认]`;`codex_cli_daemon.rs` 重启流程函数体(模块定位+类型已证,流程未逐行读 `[源码未确认]`)。

---

## 3. 证据、缺口与源码索引

- **已回核**:`codex_cli_daemon.rs` 1-50(头部+类型);`src-tauri/src/modules/config.rs` 2820-2877;`CodexSessionManager.tsx` 62-127、553-960、1197-1618(关键回调);`CodexCliDaemonNotice.tsx` 组件签名;automation 目录与规模。
- **`[推断]`**:「状态文件随 GUI 生命周期」由 pid 字段与 CLI 连接失败语义组合推断。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`src-tauri/src/modules/codex_cli_daemon.rs:13:CONTROL_SOCKET;29:RestartOutcome;37:connect_control_socket`;`src-tauri/src/modules/config.rs:2820:get_preferred_port;2833:save_server_status;2858:init_server_status`;`src/components/codex/CodexSessionManager.tsx:84:buildGroups;583:loadSessions;629:loadTokenStatsForGroups;877:handleSyncSessions;1237:handleExportSessions`;`src/components/CodexCliDaemonNotice.tsx:27:CodexCliDaemonNotice`。
- **关联**:15(CLI 客户端)、24(App 注入恢复)、01(启动器)、14(命令面)。

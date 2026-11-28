# Codex 会话管理与 CLI 守护进程(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:Codex CLI 守护进程的控制面(Unix/Windows 控制套接字、重启语义)、终端续跑路径(`cli_resume`)、会话/历史相关模块地图(会话索引、远程会话、历史投影修复、resume/history 库);注入式恢复在 24 篇展开。

## 0. 结论速览

### 0.1 现在做什么

Codex CLI 有自己的常驻 app-server 守护进程;Cockpit 在切换账号/配置后需要让守护进程用新身份重启,通过 `CODEX_HOME/app-server-control/app-server-control.sock` 控制套接字探测与重启,重启结果分「已重启/工作区已确认/未确认」三态。用户从终端续跑一个 Codex 会话时,GUI 可以把续跑转发给本应用(01 篇的三分支之一),由 `codex_instance_cli_resume` 组装命令拉起。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 控制套接字固定相对路径 `app-server-control/app-server-control.sock`(位于 CODEX_HOME 下) | `src-tauri/src/modules/codex_cli_daemon.rs` · `const CONTROL_SOCKET` `+0`(行 13) |
| 2 | 平台分支:Unix 直连 `UnixStream`;Windows 经 canonicalize + socket2 构造连接 | 同文件 · `connect_control_socket` `+0`(行 37)、`windows_control_socket_path` `+0`(行 59)、`connect_windows_control_socket` `+0`(行 71) |
| 3 | 存活探测 250ms 超时:`daemon_is_listening` | 同文件 · `daemon_is_listening` `+0~+7`(行 49) |
| 4 | 重启结果三态枚举 `RestartOutcome{Restarted, WorkspaceConfirmed, WorkspaceUnconfirmed}`(serde camelCase) | 同文件 · `enum RestartOutcome` `+0~+8`(行 29) |
| 5 | 哨兵错误:`CODEX_CLI_DAEMON_RESTART_UNCONFIRMED`、`CODEX_CLI_DAEMON_WORKSPACE_MISMATCH` | 同文件 · 行 22-24 |
| 6 | 长路径兜底:套接字路径超长时 `canonicalize` 到短运行时路径(代码注释直述) | 同文件 · `connect_control_socket +3~+6` |
| 7 | 守护进程活动检测:`managed_daemon_is_idle`(cfg(unix),来自 include! 的 activity 分片) | 同文件 · 行 17-19 |
| 8 | 续跑命令入口:`RUN_ARG` 匹配 → `run_from_terminal(instance, codex_home)`;01 篇启动分支即转到这里 | `src-tauri/src/commands/codex_instance_cli_resume.rs` · `RUN_ARG` `+0`(行 21)、`run_from_terminal` `+0`(行 23) |
| 9 | 续跑内部有 `ResumeAttempt`/`wait`/`cli_command`/`same_home`/`is_cli_executable`/`CliOwner` 一族,含可执行体校验 | 同文件 outline(行 157-226) |
| 10 | 会话侧模块群:`codex_local_access_session_index.rs`、`codex_local_access_remote_session.rs`、`codex_history_projection_repair*`、`codex_request_summary_session.rs`、`codex_app_injection_resume.rs`;库:`resume.sqlite`、`history.sqlite` | modules/ 文件清单 + 13 篇全景表 |

## 1. 生产视角

### 1.1 用户能看到什么

- 切换 Codex 账号或改配置后,应用会处理正在运行的 CLI 守护进程:能确认工作区时平滑重启确认;不能确认时提示重启未确认/工作区不匹配(哨兵对应可见错误)。
- 终端里用特定参数把续跑请求转给 Cockpit(01 篇三分支),由应用带正确环境变量(`COCKPIT_TOOLS_DATA_DIR`/`CODEX_HOME`)拉起 CLI 续跑;缺实例名时报「缺少要续跑的 Codex 实例或目录」。
- 会话历史页/请求摘要能看到按会话组织的数据;历史损坏时有修复机制兜底(投影修复模块)。

### 1.2 生产流程图

```mermaid
flowchart TD
    A[切换账号/配置变更] --> B{守护进程在监听?<br/>250ms 探测}
    B -->|否| C[无需处理]
    B -->|是| D[经控制套接字发起重启]
    D --> E{工作区可确认?}
    E -->|是| F[WorkspaceConfirmed]
    E -->|否| G[WorkspaceUnconfirmed<br/>RESTART_UNCONFIRMED 提示]
    H[终端续跑请求] --> I{首参 == RUN_ARG?}
    I -->|是| J[应用接管: 设环境变量<br/>校验 CLI 可执行 → 拉起续跑]
    I -->|否| K[普通 GUI 启动]
    L[会话/历史数据] --> M[session_index/remote_session<br/>投影修复兜底]
```

- 前提:CODEX_HOME 正确;套接字由 Codex CLI app-server 创建。
- 分支:平台两路;重启三态;续跑接管/直启两路。
- 终点:守护进程以新身份运行;续跑会话恢复。

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 控制套接字与探测 | `src-tauri/src/modules/codex_cli_daemon.rs` · `CONTROL_SOCKET` `+0`(行 13)、`connect_control_socket` `+0`(行 37)、`daemon_is_listening` `+0`(行 49) |
| Windows 分支 | 同文件 · `windows_control_socket_path` `+0`(行 59)、`connect_windows_control_socket` `+0`(行 71,socket2) |
| 重启语义 | 同文件 · `enum RestartOutcome` `+0`(行 29)、`RESTART_UNCONFIRMED`/`WORKSPACE_MISMATCH`(行 22-24)、`restart_notice` `+0`(行 140)、`RestartNotices` `+0`(行 173)、`begin_probe` `+0`(行 182) |
| 对端进程识别 | 同文件 · `daemon_peer_pid` `+0`(行 94) |
| 活动检测 | 同文件 · `managed_daemon_is_idle`(行 19,来自 `codex_cli_daemon_activity.rs` include! 分片,`#[path]` 挂载) |
| 续跑命令 | `src-tauri/src/commands/codex_instance_cli_resume.rs` · `RUN_ARG` `+0`(行 21)、`run_from_terminal` `+0`(行 23)、`run` `+0`(行 36)、`start_after_switch` `+0`(行 58)、`start` `+0`(行 90)、`ResumeAttempt` `+0`(行 157)、`cli_command` `+0`(行 181)、`is_cli_executable` `+0`(行 218)、`CliOwner` `+0`(行 226) |
| 终端入口(转发) | `src-tauri/src/lib.rs` · `try_run_codex_cli_resume` `+0`(行 33,设 env 后调 `run_from_terminal`) |
| 会话索引/远程会话 | `src-tauri/src/modules/codex_local_access_session_index.rs`、`codex_local_access_remote_session.rs`(未读 `[源码未确认]`) |
| 历史修复 | `src-tauri/src/modules/codex_history_projection_repair.rs`(+ 同名目录)、`codex_session_visibility_sqlite_repair.rs`(未读) |
| 请求摘要 | `src-tauri/src/modules/codex_request_summary_session.rs`(未读) |
| 库 | `resume.sqlite`、`history.sqlite`(13 篇全景) |
| 注入恢复 | `src-tauri/src/modules/codex_app_injection_resume.rs`(24 篇) |

### 2.2 真实数据流(自然语言)

账号切换完成后,重启协调器先花 250ms 探测 `CODEX_HOME` 下的控制套接字:连不上说明守护进程本来就没跑,无事可做;连得上就发起重启。这里有个工程细节:如果 profile 路径太长导致套接字地址解析失败,会先 `canonicalize` 成真实短路径再连(注释:「长 profile 路径可能指向短运行时套接字」)。重启是异步等待确认的:`daemon_peer_pid` 能识别对端进程,配合 `begin_probe` 的工作区探测把结果归入三态——`WorkspaceConfirmed`(确认是新身份新工作区)最理想;确认不了就 `WorkspaceUnconfirmed` 并以 `CODEX_CLI_DAEMON_RESTART_UNCONFIRMED` 让上层决定是否提示;工作区对不上则 `CODEX_CLI_DAEMON_WORKSPACE_MISMATCH`。终端续跑是另一条入口:`try_run_codex_cli_resume` 匹配 `RUN_ARG` 后**在任何配置/工作线程初始化之前**设置两个环境变量(01 篇),再交 `run_from_terminal` → `run` → `start`;`ResumeAttempt`/`wait` 负责等待,`cli_command` 组装命令行,`is_cli_executable`+`CliOwner` 确保用的 CLI 是预期的可执行体(防止 PATH 上的冒牌货)。

### 2.3 开发实现图

```mermaid
flowchart LR
    subgraph DAEMON[守护进程协调]
        SW[切号/配置变更] --> PR["daemon_is_listening<br/>(250ms)"]
        PR -->|监听中| RS[重启发起]
        PR -->|未监听| IDLE[跳过]
        RS --> OC{RestartOutcome}
        OC --> RC[WorkspaceConfirmed]
        OC --> RU[WorkspaceUnconfirmed<br/>RESTART_UNCONFIRMED]
        OC --> WM[WORKSPACE_MISMATCH]
        RS --- CS["控制套接字<br/>app-server-control.sock<br/>(unix: UnixStream / win: socket2)"]
    end
    subgraph RESUME[终端续跑]
        T[终端 args] --> L["lib.rs try_run_codex_cli_resume:33<br/>设 COCKPIT_TOOLS_DATA_DIR/CODEX_HOME"]
        L --> RFT["cli_resume.rs run_from_terminal:23"]
        RFT --> ST[start:90 → ResumeAttempt/wait]
        ST --> CC[cli_command + is_cli_executable]
    end
    subgraph SESSION[会话数据面]
        SI[codex_local_access_session_index]
        RSe[remote_session]
        HP[codex_history_projection_repair]
        DB[(resume.sqlite / history.sqlite)]
    end
    SESSION --> DB
```

### 2.4 异常对照表

| 异常 | 哨兵/行为 | 出处 |
|---|---|---|
| 探测超时 | 视为未监听 | `daemon_is_listening +1~+6` |
| 重启未确认 | `CODEX_CLI_DAEMON_RESTART_UNCONFIRMED` | 行 22 |
| 工作区不匹配 | `CODEX_CLI_DAEMON_WORKSPACE_MISMATCH` | 行 24 |
| 续跑缺参 | 中文错误「缺少要续跑的 Codex 实例或目录」退出码 1 | `lib.rs · try_run_codex_cli_resume +17` |
| 套接字路径超长 | canonicalize 兜底 | `connect_control_socket +3~+6` |
| CLI 不可执行/属主不符 | `is_cli_executable`/`CliOwner` 校验失败(内部未读 `[源码未确认]`) | `src-tauri/src/commands/codex_instance_cli_resume.rs:218/226` |

## 3. 证据、缺口与源码索引

- 已回核:`src-tauri/src/modules/codex_cli_daemon.rs` 行 13-74 函数体;`src-tauri/src/commands/codex_instance_cli_resume.rs` outline;`src-tauri/src/lib.rs` 转发分支(01 篇)。
- `[源码未确认]`:重启流程函数体(行 94 之后)、activity 分片内部、`src-tauri/src/commands/codex_instance_cli_resume.rs` 行 23-226 函数体、会话索引/远程会话/历史修复内部。
- `[推断]`:「守护进程由 Codex CLI app-server 创建」(套接字命名与用途推断);CliOwner 防冒牌语义。
- `[待运行验证]`:重启三态与续跑实际表现。
- 源码索引:`src-tauri/src/modules/codex_cli_daemon.rs:13:CONTROL_SOCKET;29:RestartOutcome;37:connect_control_socket;49:daemon_is_listening;59:windows_control_socket_path;94:daemon_peer_pid;140:restart_notice`;`src-tauri/src/commands/codex_instance_cli_resume.rs:21:RUN_ARG;23:run_from_terminal;90:start;157:ResumeAttempt;181:cli_command;218:is_cli_executable`;`src-tauri/src/lib.rs:33:try_run_codex_cli_resume`。
- 关联:01(启动分支)、20(账号切换)、24(注入恢复)、21(代理)。

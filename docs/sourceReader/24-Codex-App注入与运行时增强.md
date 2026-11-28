# Codex App 注入与运行时增强(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:向 Codex 桌面 App 注入配额/状态栏/用量等增强的机制(CDP 通道、版本化 JS 脚本、Rust 侧编排)、SSH 远程场景、相关命令面;注入脚本每个业务函数不逐行展开。

## 0. 结论速览

### 0.1 现在做什么

Cockpit 可以给 Codex 桌面客户端「加料」:在窗口里注入配额状态栏、用量弹层、输出速度显示等 UI,数据由 Rust 侧轮询/计算后经 CDP(Chrome DevTools 协议,浏览器调试通道)写进页面;支持远程 SSH 场景与会话恢复。注入脚本带版本号,升级时先整体拆卸旧 UI 再重建,不残留旧节点。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 注入主模块 3862 行,以 `pub mod` 挂 13 个子模块(recent_account/usage/output_speed/dialog_data/remote_view/ssh_reconnect/pool/live/binding/resume/activity 等) | `src-tauri/src/modules/codex_app_injection.rs` · 行 13-57 |
| 2 | 注入通道是 CDP:`CDP_CONNECT_TIMEOUT`、`INJECTION_INTERVAL`、`QUOTA_REFRESH_INTERVAL` 等常量;JS 头注释「Runs inside the serialized CDP wrapper」 | 同文件 · 行 95-107;`src-tauri/src/modules/codex_app_injection_statusline.js` 第 1 行 |
| 3 | 注入脚本版本化拆卸:`window.__cockpitCodexInjection` 命名空间,`statuslineVersion !== 14` 时断开全部观察器/定时器/事件并 `remove()` 所有 `data-cockpit-*` 节点后重建 | `codex_app_injection_statusline.js` 行 3-30(`ownSelector`、`statuslineVersion`) |
| 4 | JS 侧资源 6 个:`src-tauri/src/modules/codex_app_injection_dialog.js`(及 `.css`)、`src-tauri/src/modules/codex_app_injection_footer.css`、`src-tauri/src/modules/codex_app_injection_layout.js`、`src-tauri/src/modules/codex_app_injection_statusline.js`、`src-tauri/src/modules/codex_app_injection_usage.js`,另有 `src-tauri/src/modules/codex_app_ssh_reconnect.js` | modules/ 文件清单 |
| 5 | Rust 侧子模块群 24 个(非测试):`_activity/_binding/_dialog_poll/_dialog_data/_dialog_summary/_live/_output_speed/_pool/_quota/_remote/_resume/_ssh/_ssh_transport/_statusline/_usage/_usage_poll/...` | modules/ 清单计数 |
| 6 | DeepSeek 余额专项:刷新间隔/查询超时/账号缓存 TTL 三个常量 + 独立脚本类型 `DEEPSEEK_MODEL_SCRIPT_KIND` | `codex_app_injection.rs` · 行 99-103、107 |
| 7 | 模型重同步:`MODEL_RESYNC_INTERVAL` 周期性校正 | 同文件 · 行 104 |
| 8 | SSH 场景:`codex_app_ssh_transport.rs` + `refresh_ssh_connection` + `codex_app_ssh_reconnect.js` 构成远程链路 | 同文件 · 行 27-35;文件清单 |
| 9 | 配额注入走 `QUOTA_SCRIPT_KIND` 脚本类型分发 | 同文件 · 行 106 |
| 10 | 测试齐全:`*_tests.rs` 群 + `.test.cjs`(JS 脚本在 Rust 测试体系内跑,AGENTS.md 记载的混合测试形态) | modules/ 清单(`codex_app_injection_dialog_data_tests.rs`、`codex_app_injection_usage_tests.rs` 等) |

## 1. 生产视角

### 1.1 用户能看到什么

- 打开被托管的 Codex 桌面 App 后,窗口内出现 Cockpit 注入的配额状态栏/页脚(带 `data-cockpit-*` 标记的节点),可展开用量明细弹层;模型与输出速度有实时显示。
- 配额数据按 `QUOTA_REFRESH_INTERVAL` 自动刷新;DeepSeek 类供应商还有余额显示与独立刷新节奏。
- SSH 远程机器上的 Codex App 同样可注入与重连(`refresh_ssh_connection`);注入升级时不留旧 UI 残骸。
- 注入异常的最坏表现:注入 UI 消失(拆卸后重建失败),原 App 功能不受影响(注入全部带 cockpit 专属标记,卸载按标记移除)。

### 1.2 生产流程图

```mermaid
sequenceDiagram
    participant U as 用户
    participant CD as Codex 桌面 App(Chromium 内核)
    participant R as Rust 编排(codex_app_injection.rs)
    participant D as 数据源(配额/用量/余额)
    U->>CD: 打开 Codex App
    R->>CD: CDP 连接(超时受控)
    R->>CD: 注入 statusline/layout 脚本(版本 14)
    loop 每 INJECTION_INTERVAL
        R->>D: 轮询配额/用量/余额
        R->>CD: 经 CDP 更新注入 UI
    end
    R->>R: 版本升级→拆卸旧节点→重建
    U->>CD: 查看状态栏/用量弹层(注入 UI)
    Note over CD: 卸载只移除 data-cockpit-* 节点
```

- 前提:Codex App 以可被 CDP 调试的方式启动(由托管拉起);网络可达数据源。
- 分支:本地/SSH 两场景;配额/用量/余额三类数据节奏不同。
- 终点:注入 UI 与 App 原生 UI 共存,升级无残留。

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 主模块与子模块声明 | `src-tauri/src/modules/codex_app_injection.rs` · 行 13-57 |
| 注入常量 | 同文件 · `CDP_CONNECT_TIMEOUT` `+0`(行 95)、`INJECTION_INTERVAL` `+0`(行 96)、`QUOTA_REFRESH_INTERVAL` `+0`(行 97)、`MODEL_RESYNC_INTERVAL` `+0`(行 104)、`QUOTA_SCRIPT_KIND` `+0`(行 106) |
| DeepSeek 专项 | 同文件 · 行 99-103(`DEEPSEEK_BALANCE_REFRESH_INTERVAL`/`DEEPSEEK_BALANCE_QUERY_TIMEOUT`/`DEEPSEEK_ACCOUNT_CACHE_TTL`)、`DEEPSEEK_MODEL_SCRIPT_KIND` `+0`(行 107) |
| 状态栏脚本 | `src-tauri/src/modules/codex_app_injection_statusline.js` · IIFE 第 1 行、版本拆卸块行 3-30 |
| 布局/用量/弹层脚本 | 同目录 `src-tauri/src/modules/codex_app_injection_layout.js`、`src-tauri/src/modules/codex_app_injection_usage.js`、`src-tauri/src/modules/codex_app_injection_dialog.js` + `.css` ×2(完整路径见 0.2 #4) |
| SSH 链路 | `src-tauri/src/modules/codex_app_ssh_transport.rs`、`codex_app_ssh_reconnect.js`、`refresh_ssh_connection`(主模块行 29) |
| 数据子模块 | `codex_app_injection_{usage,usage_poll,output_speed,quota,pool,live,remote,activity,binding,resume,recent_account}.rs` |
| 弹层数据 | `codex_app_injection_dialog_{data,poll,summary}.rs` + `src-tauri/src/modules/codex_app_injection_dialog_data_tests.rs` |
| 测试 | `codex_app_injection_tests.rs`、`*_tests.rs` 群、`.test.cjs`(JS 脚本测试,Rust 侧 runner) |

### 2.2 真实数据流(自然语言)

Rust 侧按 `INJECTION_INTERVAL` 心跳维持对 Codex App 的 CDP 会话:连接有超时保护;建立后把打包好的 JS(statusline/layout/usage/dialog)注入页面,脚本把自己的状态挂在 `window.__cockpitCodexInjection` 命名空间并给所有 DOM 加 `data-cockpit-*` 标记。数据更新分节奏:配额按 `QUOTA_REFRESH_INTERVAL` 轮询,模型目录按 `MODEL_RESYNC_INTERVAL` 重同步,DeepSeek 余额有独立的刷新间隔/查询超时/账号缓存 TTL 三参数,输出速度由 `output_speed` 模块计算。脚本升级采用「版本号拆卸」:新脚本进来先比对 `statuslineVersion`,不一致就断掉旧观察器(MutationObserver/定时器/键盘/滚动/焦点/外部点击六类句柄)、移除全部带自家标记的节点,再以新版本重建——保证任何升级路径下 UI 状态机从零开始,不叠加旧监听。SSH 场景下 CDP 通道走 SSH 传输(`codex_app_ssh_transport.rs`),断线由 `refresh_ssh_connection` + `src-tauri/src/modules/codex_app_ssh_reconnect.js` 在两侧配合重连。

### 2.3 开发实现图

```mermaid
flowchart LR
    subgraph RUST[Rust 侧]
        MAIN[codex_app_injection.rs<br/>常量/编排] --> SUB[_usage/_usage_poll/_output_speed/<br/>_quota/_pool/_live/_remote/_binding/<br/>_resume/_activity/_recent_account]
        MAIN --> DLG[_dialog_data/_poll/_summary]
        MAIN --> SSHR[_ssh_transport + refresh_ssh_connection]
    end
    subgraph JS[注入脚本(序列化 CDP 包内)]
        SL[statusline.js v14<br/>拆卸重建] --> NS[window.__cockpitCodexInjection]
        LY[layout.js] --> NS
        UJ[usage.js + dialog.js] --> NS
    end
    MAIN -->|"CDP(超时/心跳)"| SL
    SUB -->|"数据更新"| MAIN
    SSHR -->|"远程通道"| SL
    NS --> MARK["DOM: data-cockpit-* 节点"]
```

- 前提:App 进程由托管启动并开放 CDP;脚本版本号随发布更新。
- 分支:本地/SSH;三类数据节奏;版本拆卸路径。
- 终点:注入 UI 展示、卸载干净。

### 2.5 常量表

| 常量 | 位置 | 含义 |
|---|---|---|
| `CDP_CONNECT_TIMEOUT` | `codex_app_injection.rs:95` | CDP 连接超时 |
| `INJECTION_INTERVAL` | `:96` | 注入心跳 |
| `QUOTA_REFRESH_INTERVAL` | `:97` | 配额刷新节奏 |
| `DEEPSEEK_BALANCE_REFRESH_INTERVAL` | `:99` | 余额刷新 |
| `DEEPSEEK_BALANCE_QUERY_TIMEOUT` | `:100` | 余额查询超时 |
| `DEEPSEEK_ACCOUNT_CACHE_TTL` | `:102` | 余额账号缓存 |
| `MODEL_RESYNC_INTERVAL` | `:104` | 模型目录重同步 |
| `QUOTA_SCRIPT_KIND`/`DEEPSEEK_MODEL_SCRIPT_KIND` | `:106-107` | 脚本类型分发 |
| `statuslineVersion` | `statusline.js:3` | 脚本版本(当前 14) |

## 3. 证据、缺口与源码索引

- 已回核:主模块行 13-107;statusline.js 行 1-30;文件清单与计数。
- `[源码未确认]`:CDP 连接与脚本注入的具体实现函数体;usage/output_speed/dialog_data 内部;SSH 传输实现;`.test.cjs` 的运行机制细节(只确认存在)。
- `[推断]`:「App 由托管启动以开放 CDP」(若无调试端口注入无从谈起,且模块属于实例生命周期族)。
- `[待运行验证]`:注入 UI 实际表现与升级拆卸时序。
- 源码索引:`src-tauri/src/modules/codex_app_injection.rs:13:子模块区;95:CDP_CONNECT_TIMEOUT;96:INJECTION_INTERVAL;97:QUOTA_REFRESH_INTERVAL;99:DEEPSEEK区;106:QUOTA_SCRIPT_KIND`;`src-tauri/src/modules/codex_app_injection_statusline.js:1:IIFE;3:版本拆卸`。
- 关联:20(配额数据)、23(会话恢复)、34(provider 矩阵中 DeepSeek 定位)、45(测试体系)。

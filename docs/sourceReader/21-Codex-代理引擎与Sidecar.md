# Codex 代理引擎与 Sidecar(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:代理引擎(mihomo)生命周期与安全设计、离线打包与在线安装两条供给路径、统一代理(unified proxy)模式、目录级全景(catalog/activity/binding/local_access 131 个模块);每个 local_access 子模块内部不在本篇展开。

## 0. 结论速览

### 0.1 现在做什么

Codex 实例启动时可以经由**本地代理引擎**(mihomo,内嵌 sidecar)转发流量:引擎按账号起独立隧道,密钥只经 stdin 传递,工作文件隔离在临时目录;引擎二进制要么离线打包(校验过 sha256 的压缩包),要么在应用内下载安装。用户在设置里选择「关/全部账号走代理」等模式,可选目录源(catalog)决定出口节点。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 引擎是 mihomo,常量锁定版本 `ENGINE_VERSION="1.19.33"`;启动超时 8s | `src-tauri/src/modules/codex_proxy_engine.rs` · `ENGINE_VERSION` `+0`(行 29)、`START_TIMEOUT` `+0`(行 30) |
| 2 | 密钥安全:注释明说「Proxy secrets are sent only through stdin」;运行时目录独立于配置 | 同文件 · `struct RuntimeDirectory` `+0` docstring(行 35-36) |
| 3 | 每实例临时目录 `cockpit-mihomo-{uuid}`,Unix 权限 0700,3s 超时创建;Drop 后台线程清理(20 次×100ms 重试,Windows 句柄延迟容忍) | 同文件 · `RuntimeDirectory::create` `+2~+23`(行 42)、`impl Drop` `+0~+17`(行 65) |
| 4 | 子进程登记 `CHILDREN`(Weak 引用 HashMap)+ `SHUTTING_DOWN` 原子标记 | 同文件 · `CHILDREN` `+0`(行 31)、`SHUTTING_DOWN` `+0`(行 33) |
| 5 | 隧道租约语义:`NodeTunnel` Drop 即杀子进程;长连账号隧道由 per-account runtime store 持租约;共享引擎有 `_engine_lease` 文件锁防提前清理 | 同文件 · `struct NodeTunnel` `+0~+14`(行 87)及 docstring |
| 6 | 离线打包脚本**拒绝下载**:「downloading proxy engines is intentionally disabled」;要求调用方提供 `COCKPIT_PROXY_ENGINE_TARGET`/`COCKPIT_PROXY_ENGINE_ARCHIVE`,经 sha256+archive 校验后解包到 `sidecars/mihomo/bin` | `scripts/prepare-proxy-engine.cjs` 头部 1-20 行;`scripts/verify-proxy-engine-archive.cjs` |
| 7 | 清单驱动:`sidecars/mihomo/upstream-assets.json`、`sidecars/sing-box/upstream-assets.json` 记录上游资产 | sidecars/ 文件;`prepare-proxy-engine.cjs` 第 7 行 require |
| 8 | 应用内安装路径存在(与离线打包互补):有 `MANIFEST`/`DOWNLOAD_BASE`/大小上限/超时/发布改名退避常量 | `src-tauri/src/modules/codex_proxy_engine_install.rs` · `MAX_ARCHIVE` `+0`(行 18)、`DOWNLOAD_BASE` `+0`(行 30)、`PUBLISH_RENAME_ATTEMPTS` `+0`(行 26)outline 全景 |
| 9 | 统一代理模式:`MODE_OFF`/`MODE_ALL_ACCOUNTS`;目录引用失效哨兵 `CATALOG_NOT_FOUND`/`CATALOG_CHANGED` | `src-tauri/src/modules/codex_unified_proxy.rs` · `MODE_OFF` `+0`(行 20)、`STALE_SOURCE_REMOVED` `+0`(行 22) |
| 10 | 代理面共 131 个非测试模块(codex_proxy_*、codex_local_access_*、codex_client_proxy 等) | modules/ 目录 grep 计数 |

## 1. 生产视角

### 1.1 用户能看到什么

- Codex 实例页/设置里有代理开关与统一代理模式(关/全部账号);启用后实例流量经本地引擎出网。
- 首次启用需要引擎二进制:应用内「安装代理引擎」(下载+校验+发布,带进度与取消);离线包场景由构建/分发方预先打包。
- 引擎异常时实例启动报 `PROXY_ENGINE_START_FAILED`/`PROXY_ENGINE_TIMEOUT` 一类错误;目录源被移除或变更时报 `CATALOG_NOT_FOUND`/`CATALOG_CHANGED` 提示重新选择。
- 代理活动页可看每账号的最近请求(`codex_proxy_activity_*` 命令族,12/02 篇枚举)。

### 1.2 生产流程图

```mermaid
flowchart TD
    U[用户启用代理] --> E{引擎二进制就绪?}
    E -->|否| I[应用内安装: 下载→sha256→发布<br/>或离线预打包]
    E -->|是| S[启动实例]
    I --> S
    S --> T[按账号建 NodeTunnel 隧道<br/>临时目录+stdin密钥]
    T --> R{统一代理模式}
    R -->|off| X[不走引擎]
    R -->|all_accounts| Y[全部账号经隧道出网]
    Y --> A[代理活动记录/最近请求可见]
    T -->|泄漏/退出| K[租约 Drop → 杀子进程+清理目录]
```

- 前提:引擎已安装或可安装;平台支持(Windows/Covered macOS/Linux 由 process 模块处理)。
- 分支:安装失败重试、目录源失效、隧道错误(error readers 监听)。
- 终点:账号流量经引擎;退出时资源全回收。

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 引擎生命周期 | `src-tauri/src/modules/codex_proxy_engine.rs` · `ENGINE_VERSION` `+0`(行 29)、`CHILDREN` `+0`、`SHUTTING_DOWN` `+0`、`struct NodeTunnel` `+0`(行 87)、`EngineController` `+0`(行 104)、`SelectionReader` `+0`(行 164) |
| 运行目录隔离 | 同文件 · `struct RuntimeDirectory` `+0`(行 37)、`create` `+2`(行 42)、`impl Drop` `+0`(行 65) |
| 分片模块 | 同目录 `codex_proxy_engine_{delay,native,process,errors,preflight,archive,install}.rs`(outline/命名证据) |
| 应用内安装 | `src-tauri/src/modules/codex_proxy_engine_install.rs` · `MANIFEST` `+0`(行 29)、`DOWNLOAD_BASE` `+0`(行 30)、`JOB` `+0`(行 31)、`EngineInstallStatus` `+0`(行 46) |
| 离线打包 | `scripts/prepare-proxy-engine.cjs`(`required()` 拒绝缺 env,第 10-13 行);`scripts/verify-proxy-engine-archive.cjs`(sha256/verifyArchive,被 require) |
| 资产清单 | `sidecars/mihomo/upstream-assets.json`、`sidecars/sing-box/upstream-assets.json` |
| 统一代理 | `src-tauri/src/modules/codex_unified_proxy.rs` · `MODE_OFF` `+0`(行 20)、`MODE_ALL_ACCOUNTS` `+0`(行 21)、`struct Reference` `+0`(行 33)、`codex_unified_proxy_{preview,get,apply,disable}` 命令(14 篇枚举) |
| 目录/活动/绑定 | `src-tauri/src/modules/codex_proxy_catalog.rs`、`src-tauri/src/modules/codex_proxy_catalog_binding.rs`、`src-tauri/src/modules/codex_proxy_activity.rs`(命令族 `codex_proxy_activity_{snapshot,set_enabled,clear,summary}`) |
| 本地网关 | `src-tauri/src/modules/codex_local_access_gateway_runtime.rs`(1342 行)、`src-tauri/src/modules/codex_local_access.rs` 等 100+ 模块 —— 独立子系统,本篇只登记 `[源码未确认]` |
| 客户端代理 | `src-tauri/src/modules/codex_client_proxy.rs`(752 行,未读) |

### 2.2 真实数据流(自然语言)

用户点「安装引擎」:命令 `codex_proxy_engine_install` 进入 install 模块的 JOB 状态机,按 `MANIFEST` 从 `DOWNLOAD_BASE` 取资产,大小不超 `MAX_ARCHIVE`,装完按 `PUBLISH_RENAME_ATTEMPTS` 的指数退避改名发布(避免发布瞬间被占用)。实例启动要隧道时,引擎模块先建 0700 临时目录(3s 超时,失败报 `PROXY_ENGINE_START_FAILED`),按 `ENGINE_VERSION` 找二进制,8 秒内拉起 mihomo 子进程并登记进 `CHILDREN`(Weak 引用,不阻止回收);代理密钥不走命令行不走文件,只从 stdin 喂给子进程;`NodeTunnel` 持有子进程、错误读取任务、可选的节点选择 reader 和一把文件锁租约——隧道活着租约就在,谁 Drop 了租约子进程就被杀,临时目录由后台清理线程负责删(Windows 句柄延迟时最多重试 2 秒)。账号侧若配置了长连隧道,租约交给 per-account runtime store,避免探测取消时误杀。

### 2.3 开发实现图

```mermaid
flowchart LR
    subgraph SUPPLY[引擎供给]
        OFF[prepare-proxy-engine.cjs<br/>离线: env+sha256 校验] --> BIN[(sidecars/mihomo/bin)]
        ON[codex_proxy_engine_install.rs<br/>MANIFEST/DOWNLOAD_BASE/JOB] --> BIN
    end
    subgraph RUNTIME[运行时]
        CTRL[EngineController] --> RD[RuntimeDirectory<br/>0700 临时目录]
        CTRL --> CHILD[mihomo 子进程<br/>stdin 密钥]
        CHILD --- REG[CHILDREN Weak 登记]
        NT[NodeTunnel 租约] --> CHILD
        NT --> LOCK[_engine_lease 文件锁]
        NT --> ERR[error readers]
    end
    BIN --> CTRL
    UP[codex_unified_proxy<br/>off/all_accounts + Reference] --> CTRL
    ACT[codex_proxy_activity_*] --> OBS[RequestRouteObserver 行126]
```

- 前提:`ENGINE_VERSION` 与二进制匹配;目录源可用。
- 分支:供给两路径;模式两态;租约两条持有路径(隧道内/账号 store)。
- 终点:密钥不落盘不进命令行;退出资源回收完整。

### 2.4 常量与开关表

| 名称 | 值 | 位置 | 含义 |
|---|---|---|---|
| `ENGINE_VERSION` | `1.19.33` | `codex_proxy_engine.rs:29` | 引擎版本锁定 |
| `START_TIMEOUT` | 8s | `:30` | 引擎拉起上限 |
| 目录创建超时 | 3s | `RuntimeDirectory::create +2` | 临时目录 |
| 清理重试 | 20 次 × 100ms | `impl Drop +10~+14` | Windows 句柄延迟 |
| `MAX_ARCHIVE`/`INSTALL_TIMEOUT`/`FIRST_LAUNCH_TIMEOUT` | outline 可查 | `codex_proxy_engine_install.rs:18-24` | 安装保护 |
| `PUBLISH_RENAME_ATTEMPTS/INITIAL_DELAY/MAX_DELAY` | `src-tauri/src/modules/codex_proxy_engine_install.rs` | 行 26-28 | 发布改名退避 |
| 统一代理模式 | `off`/`all_accounts` | `codex_unified_proxy.rs:20-21` | 模式字符串常量 |

## 3. 证据、缺口与源码索引

- 已回核:`src-tauri/src/modules/codex_proxy_engine.rs` 行 28-102 函数体全文;`prepare-proxy-engine.cjs` 头部;install/unified 的 outline 与常量;131 模块计数。
- `[源码未确认]`:local_access 100+ 模块内部(网关监听端口、路由决策);`src-tauri/src/modules/codex_client_proxy.rs`、`src-tauri/src/modules/codex_proxy_catalog*`、`src-tauri/src/modules/codex_proxy_activity.rs` 内部;install 状态机函数体;sing-box 的实际使用方(仅见其清单资产)。
- `[推断]`:「租约 Drop 杀子进程」来自 `NodeTunnel` docstring 直述(非推断,代码注释);「sing-box 为备选引擎」为推断。
- `[待运行验证]`:引擎启停、安装流程实际表现。
- 源码索引:`src-tauri/src/modules/codex_proxy_engine.rs:29:ENGINE_VERSION;31:CHILDREN;37:RuntimeDirectory;87:NodeTunnel;104:EngineController`;`src-tauri/src/modules/codex_proxy_engine_install.rs:18:MAX_ARCHIVE;30:DOWNLOAD_BASE`;`src-tauri/src/modules/codex_unified_proxy.rs:20:MODE_OFF`;`scripts/prepare-proxy-engine.cjs:1:头部`。
- 关联:20(Codex 账号)、22(唤醒)、23(CLI daemon)、50(数据目录)、51(打包脚本)。

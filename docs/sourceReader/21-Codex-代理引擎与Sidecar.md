# Codex 代理引擎与 Sidecar

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:代理内核(mihomo)生命周期与安全设计、两条内核供给路径(应用内安装/离线包导入)、按账号隧道租约与运行时收敛、账号出口解析与资格门禁、统一代理模式、前端代理入口与命令面。**不覆盖**:本地访问网关(26 篇)、客户端代理(27 篇)、资源目录与绑定内部(计划新增 28 篇)、代理活动记录内部实现。

## 0. 结论速览

### 0.1 这项能力现在能做什么

Codex 账号的出网流量可以交给一个**跑在本机的代理内核**(mihomo,随应用分发或安装)。它不是系统级 VPN:只对 Cockpit 管理的 Codex 相关进程生效。出口有三级优先级——**账号自己绑定的出口 > 统一代理出口 > 客户端原有默认出口**;明确选了「不使用代理」的账号跳过一切代理直连。代理内核的二进制要么在应用内下载安装(带校验、可取消、可导入离线包),要么由发行包预置;运行期**绝不搜 PATH、绝不隐式下载**。

### 0.2 关键结论、适用范围与边界

| # | 结论 | 边界与例外 |
|---|---|---|
| 1 | 只有**官方 OAuth 账号**能配置代理;API Key、agent identity、web session、待完成 OAuth、自定义供应商、Grok 上游绑定账号一律不参与 | 第三方供应商账号走供应商自己的出口语义,见 20/30 篇 |
| 2 | 出口解析三级优先:账号独立绑定 > 统一代理 > 默认出口;统一代理**不改写账号文件**,关闭后各账号立即回到原设置 | 「不使用代理」(直连)与「跟随客户端默认」是两个不同语义,均优先于统一代理 |
| 3 | 内核二进制锁定版本 `1.19.33`,三条供给:应用内下载(GitHub 发布页,HTTPS+白名单重定向)、离线包导入(zip/gz)、发行包预置(sidebar 目录) | 损坏或版本不符按「未安装」处理,不会带病启动 |
| 4 | 每个账号一条独立隧道:随机本地端口 + 每隧道随机 SOCKS5 用户名/密码;配置(含密钥)**只经 stdin** 进入内核,不落盘、不进命令行 | desktop 模式(桌面进程注入)用无认证 HTTP 代理 |
| 5 | 并发启动上限 4(信号量);统一代理变更后**只失效不预启动**,下次真正用到出口时按新配置重建 | 切号、启动实例、sidecar 组装各自按需重建 |
| 6 | 引擎进程受 Windows job object 保护,宿主退出时只发终止信号不等待;临时目录 0700,Drop 后后台线程清理 | 清理最多重试 2 秒容忍 Windows 句柄延迟 |
| 7 | 前端统一由一个引擎控制器 Provider 供给:设置页、首次使用引导、操作前置弹窗共用同一状态 | 预检结果**不缓存**,每次操作都重查(修复/删除后立即反映) |

---

## 1. 生产视角

**小结**:本章回答三个问题——谁在什么界面操作、满足什么条件才能用、操作后用户看到什么。入口全部在应用内:设置与代理工作台页面,没有命令行或配置文件入口。

### 1.1 参与者、真实入口与前置条件

**参与者**:普通用户(在界面上操作);应用自身(启动实例时自动注入出口);上游订阅目录(提供出口资源)。

**真实入口**(界面元素名取自简体中文文案):

| 入口 | 用户做什么 | 对应前端载体 |
|---|---|---|
| 代理工作台页 | 管理出口资源、账号绑定、统一代理、活动记录 | Codex 代理工作台(多分区单页) |
| 引擎卡片 | 查看内核状态;「安装」(应用内下载)或「导入」离线包;安装中可取消 | 设置区引擎卡片 + 首次使用引导 |
| 「统一代理出口」面板 | 选资源与节点 → 预览 → 「启用统一代理」/「关闭统一代理」/「更换统一代理出口」 | 统一代理面板 |
| 账号代理卡片 | 给单个账号绑定独立出口、批量绑定、切直连/跟随 | 账号代理卡片与批量绑定对话框 |
| 全局前置弹窗 | 任何需要引擎的操作在引擎缺失时弹出「需要代理引擎」引导 | 全局引擎 Provider(应用启动即挂载) |
| 活动面板 | 看每个账号经代理的最近请求(只计数与字节数,不看内容) | 代理活动面板 |

**前置条件**(不满足时的表现):

| 条件 | 不满足时用户看到 |
|---|---|
| 引擎二进制就绪(已安装/预置/已导入) | 弹「需要代理引擎」对话框引导安装;已损坏或版本不符同样按缺失处理 |
| 账号是官方 OAuth 账号 | 非官方 OAuth 账号的代理设置入口不生效(不报错,直接不参与代理) |
| 统一代理引用的目录源存在且未变更 | 「统一代理引用的来源已被删除,功能已自动关闭」/「…已失效,请重新选择出口」 |
| 安装过程无并发任务 | 安装进行中再次点安装/导入/预检 → 提示忙(不会重复安装) |

### 1.2 生产主流程图

```mermaid
flowchart TD
    U[用户打开 Codex 代理工作台] --> R{出口资源目录已导入?}
    R -->|否| IMP[先导入订阅目录源]
    R -->|是| ENG{代理引擎已就绪?}
    IMP --> ENG
    ENG -->|否| INST[引擎卡片: 应用内下载安装<br/>或导入离线 zip/gz 包]
    INST --> MODE
    ENG -->|是| MODE{给账号配哪种出口}
    MODE -->|账号独立绑定| OWN[选账号 → 选节点 → 保存绑定]
    MODE -->|统一代理| UNI[统一代理面板: 选资源/节点<br/>→ 预览三类账号 → 启用统一代理]
    MODE -->|不使用代理| OFF[该账号新连接尝试直连]
    UNI --> FOLLOW[未独立绑定且未选直连的账号<br/>新连接自动走统一出口隧道]
    OWN --> RUN
    FOLLOW --> RUN[活动面板出现该账号的最近请求]
    UNI --> CLOSE[关闭统一代理 → 未绑定账号立即回原设置]
```

- **前提**:引擎就绪、目录源可用、账号为官方 OAuth 账号。
- **分支**:三种出口模式互不覆盖——账号绑定永远压过统一代理;「不使用代理」高于一切。
- **终点**:账号连接经本地隧道出网(活动面板可见);关闭统一代理时回到原设置,不产生残留。

### 1.3 输入、处理环节、输出与接收方

| 生产环节 | 触发者 → 接收者 | 前置条件 | 输入资料 | 实际处理(代码可证实) | 可见输出 |
|---|---|---|---|---|---|
| 安装引擎 | 用户 → 引擎卡片 | 无进行中安装 | 网络下载或本地 zip/gz 文件 | 下载/复制 → 完整性校验 → 解包 → 试运行确认可执行 → 原子发布 | 卡片显示进度(已收字节/总量)→ 完成;安装被离开页面也不会半途而废 |
| 预览统一代理 | 用户 → 面板 | 目录源有效 | 选中的资源+节点+分组 | 生成本次出口的绑定摘要 + 统计三类账号 | 显示「可用/独立绑定/不使用」三组账号名单 |
| 启用统一代理 | 用户 → 后端 | 预检通过、无并发变更 | 资源引用+节点选择 | 保存「引用+快照」→ 后台失效旧隧道 → 网关重新读配置 | 面板显示已启用;跟随账号的下一条连接走隧道 |
| 账号发起连接 | 应用内部 | 账号出口已解析 | 账号 ID | 若绑定的是普通 http/socks 代理则直接用;若是订阅快照类出口则按需拉起该账号专属隧道 | 进程获得注入的出口地址 |
| 关闭统一代理 | 用户 → 后端 | 无并发变更 | — | 清空统一代理状态 → 后台失效旧隧道 | 跟随账号立即回原设置;账号文件从未被改写 |
| 查看活动 | 用户 → 活动面板 | 已开启记录 | — | 汇总每账号请求计数与字节数 | 最近请求列表;读取失败按账号降级不影响他账号 |

### 1.4 业务分支、异常表现、重复操作与边界

| 分支/异常 | 触发条件 | 用户可见表现 | 结果状态 |
|---|---|---|---|
| 引擎缺失 | 未安装/发行包未预置/二进制损坏 | 「需要代理引擎」弹窗,引导去安装;操作不会半途生效 | 无残留状态 |
| 引擎版本不符 | 二进制存在但版本与内置清单不符 | 同缺失处理,提示修复 | 不会带病启动 |
| 安装中重复操作 | 安装进行中再点安装/导入/启用统一代理 | 提示忙;安装取消返回「已取消」状态 | staging 目录不保留半成品;旧引擎继续可用 |
| 下载重定向异常 | 下载被重定向到白名单外地址 | 安装失败,提示下载错误 | staging 保留待重试 |
| 统一代理来源被删/被改 | 目录源移除或内容变更 | 「功能已自动关闭」/「已失效,请重新选择出口」 | 统一代理自动关闭,账号回原设置 |
| 统一代理设置读盘失败 | 存储文件损坏/占用 | 「无法读取统一代理设置,请重试。独立代理不受影响。」 | 错误保留重试,**不会**被当成「未启用」 |
| 账号绑定变更竞态 | 隧道启动过程中账号绑定又被改 | 该次启动作废,返回绑定已变更 | 旧隧道/旧绑定保持完好 |
| 重复启用/关闭 | 短时间多次点击 | 第二次请求提示忙(同刻只允许一次变更) | 状态机单调,不产生中间态 |

**边界与非目标**:本能力不提供系统代理/VPN;不接管非官方 OAuth 账号;活动记录只有计数与字节数,不含请求内容;直连型出口(http/https/socks5/socks5h,含带凭据)不经引擎;统一代理只覆盖「解析结果」,从不修改账号文件(关闭即回滚,天然幂等)。

### 1.5 一次真实操作示例

**场景**:三个账号——账号 A(官方 OAuth,未绑定)、账号 B(官方 OAuth,已绑独立节点)、账号 C(选了「不使用代理」);用户想让「没有自己出口的账号」统一走某个订阅节点。

1. 打开代理工作台;引擎卡片显示内核已就绪(若未装,弹「需要代理引擎」引导,装完再继续——**该操作在引擎缺失时不会产生任何半启用状态**)。
2. 在「统一代理出口」面板选一个已导入目录源里的节点,点「启用统一代理」前先看到预览:可用账号(跟随统一代理)含 A;独立绑定名单含 B;「不使用代理」名单含 C。
3. 点「启用统一代理」。界面立即显示已启用;后台开始收敛旧隧道。
4. 账号 A 发起新连接 → 该连接经一条**新建的、A 专属**的本地隧道出网;活动面板出现 A 的最近请求(计数+字节数)。B 依旧走自己的独立节点;C 依旧直连。
5. 用户点「关闭统一代理」。A 的下一个连接回到客户端原有默认出口;B、C 从未受影响;账号文件全程未被改写。

**失败对照**:

- **对照 1(启用后来源被删)**:目录源被移除 → 面板显示「统一代理引用的来源已被删除,功能已自动关闭」,统一代理状态自动关闭,A 的后续连接回原设置——不需要用户手动清理。
- **对照 2(安装中途取消)**:下载中点取消 → 安装任务收到取消,进入「已取消」状态;已下载内容留在暂存目录等待下次,正式目录与旧内核完全不动,现有隧道不受影响。
- **对照 3(启用时并发冲突)**:另一处正在启用/关闭 → 第二次操作提示忙,状态不会被两个并发变更写成中间态。

上述每一步在开发层的对应位置见 2.3 的调用链表(步骤编号一一对应)。

---

## 2. 开发视角

**小结**:本章沿两条主线走代码——(a)统一代理从点击到生效的命令链,(b)一条按账号隧道从按需创建到销毁的生命周期链。所有锚点使用「符号+偏移」记法。

### 2.1 实现地图:入口、注册点、核心源码与测试

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 引擎生命周期 | `src-tauri/src/modules/codex_proxy_engine.rs` · `Const:ENGINE_VERSION` `+0`、`Const:START_TIMEOUT` `+0`、`struct RuntimeDirectory` `+0`、`struct NodeTunnel` `+0`、`struct EngineController` `+0`、`fn start_with_binary_options` `+0`、`fn start_inner` `+0`、`fn shutdown_all` `+0` | 单文件含 spawn/探活/租约/退出 |
| 网络选项 | `src-tauri/src/modules/codex_proxy_network.rs` · `struct NetworkOptions` `+0` | DoH/IPv6/接口名校验与应用 |
| 错误读取与进度 | `src-tauri/src/modules/codex_proxy_engine_errors.rs` · `read_with_providers` `+0` | stdout/stderr → 错误码/供应商进度 |
| 进程保护 | `src-tauri/src/modules/codex_proxy_engine_process.rs`(经 `process::spawn` 调用点) | Windows job object 持有 |
| 安装器 | `src-tauri/src/modules/codex_proxy_engine_install.rs` · `Const:JOB` `+0`、`fn begin` `+0`、`fn install_at` `+0`、`fn status` `+0`、`fn lease_managed` `+0`、`fn prune_releases` `+0` | 全局单安装任务+发布管线 |
| 前置检查 | `src-tauri/src/modules/codex_proxy_engine_preflight.rs` · `fn require` `+0`、`struct Checks` `+0` | 单飞磁盘/版本检查 |
| 账号出口解析 | `src-tauri/src/modules/codex_account_proxy.rs` · `fn eligible` `+0`、`fn configured_url` `+0`、`fn resolve_effective` `+0` | 资格门禁+三级优先 |
| 按账号运行时 | `src-tauri/src/modules/codex_proxy_runtime.rs` · `static RUNTIMES` `+0`、`static STARTS` `+0`、`fn ensure_target` `+0`、`fn invalidate_changed_bindings` `+0`、`fn spawn_reload_after_unified_change` `+0` | 单飞隧道状态机 |
| 统一代理状态 | `src-tauri/src/modules/codex_unified_proxy.rs` · `Const:MODE_OFF` `+0`、`struct Reference` `+0`、`fn ensure_loaded` `+0`、`fn enable` `+0` | 引用+快照持久化 |
| 统一代理命令 | `src-tauri/src/commands/codex_unified_proxy.rs` · `fn codex_unified_proxy_apply` `+0`、`fn codex_unified_proxy_disable` `+0`、`struct UnifiedProxyView` `+0` | 命令层(注册于 `src-tauri/src/lib.rs` 1340-1342) |
| 引擎命令 | `src-tauri/src/commands/codex_proxy_engine.rs` · `fn codex_proxy_engine_status` `+0`、`fn codex_proxy_engine_preflight` `+0`、`fn codex_proxy_engine_install` `+0`、`fn codex_proxy_engine_cancel` `+0` | 注册于 `src-tauri/src/lib.rs` 1329-1343 |
| 前端全局 | `src/components/codex/CodexProxyEngineProvider.tsx` · `CodexProxyEngineProvider` `+0` | main.tsx 全局包裹+前置弹窗 |
| 前端控制器 | `src/components/codex/useCodexProxyEngineController.ts` · `useCodexProxyEngineController` `+0`、`run` 调用点 | 安装/导入/取消+800ms 轮询 |
| 测试 | `src-tauri/src/modules/codex_proxy_engine.rs` 内 `real_engine_resource_groups_expose_authenticated_selection` `+0`(真内核选节点+401 鉴权)、`src-tauri/src/modules/codex_proxy_engine_preflight.rs` 内 `direct_proxies_share_the_native_entry_without_an_engine` `+0`、install 测试(`publish_rename_retries_transient_handle_races` `+0`) | 行为约束的活证据 |

### 2.2 技术前置条件

- **引擎二进制解析顺序**(`engine_path` `+0`):托管安装目录(`数据目录/proxy-engine/release-*`)→ 可执行文件同目录/`proxy-engine/`/`resources/proxy-engine/` → macOS `Contents/Resources/proxy-engine` → Linux `lib/<exe>/proxy-engine` → **仅 debug 构建**追加仓库 `sidecars/mihomo/bin`。找不到报 `PROXY_ENGINE_MISSING`。注释明确:「Do not search PATH or download executables implicitly at runtime」。
- **账号资格**(`eligible` `+0`):排除 API Key / agent identity / web session / 待完成 OAuth / `CodexApiProviderMode::Custom` / 有 `api_provider_id` / 有 `upstream_grok_account_id`——七项全过才算「可代理账号」。
- **出口解析**(`resolve_checked` `+0`):不资格或选了「不使用代理」/「跟随客户端默认」→ 无出口;否则自有绑定优先(有独立绑定时**不读统一代理状态**,测试以 panic 断言);最后取统一代理快照;统一代理读失败**原样上抛**,绝不静默降级为「未绑定」。
- **预检**(`require` `+0`):安装任务进行中直接拒;然后单飞执行「找二进制 → 共享租约 → 逐文件 sha256 → 版本校验」,15 秒上限;结果不缓存。
- **并发**:全局启动信号量 4(`STARTS` `+0`);统一代理变更互斥锁(`APPLY_LOCK`,try_lock,忙返 `UNIFIED_PROXY_BUSY`)。

### 2.3 真实调用链与关键源码锚点

**链 A:启用统一代理(对应 1.5 步骤 3、5)**

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 | 失败 |
|---|---|---|---|---|---|
| A1 | 前端 `useCodexProxyEngineController` 同族服务层(调用点) | invoke | `codex_unified_proxy_apply` `+0` | 先 `preflight::require`(调用点 `+0`) | `PROXY_ENGINE_MISSING` 等 → 前置弹窗 |
| A2 | `codex_unified_proxy_apply` `+1` | 互斥 | `APPLY_LOCK` try_lock | 同刻一次变更 | `UNIFIED_PROXY_BUSY` |
| A3 | `codex_unified_proxy_apply` `+6` | 目录 | `catalog::snapshot_with_group`(调用点) | 由资源引用生成出口快照 | `UNIFIED_PROXY_STALE` |
| A4 | `codex_unified_proxy_apply` `+19` | 校验 | `codex_proxy_catalog_binding::decode`(调用点) | 本地校验快照结构 | `UNIFIED_PROXY_STALE` |
| A5 | `codex_unified_proxy_apply` `+29` | 发布 | `src-tauri/src/modules/codex_unified_proxy.rs` · `enable` `+0` | 快照必须以绑定前缀开头;状态写入 codex-unified-proxy.json(运行期数据文件,≤2MB,版本 1) | `UNIFIED_PROXY_INVALID` |
| A6 | `codex_unified_proxy_apply` `+31` | 收敛 | `codex_proxy_runtime.rs` · `spawn_reload_after_unified_change` `+0` | 先 `invalidate_changed_bindings` `+0`(签名不符才 take 旧隧道,Drop 即杀),再通知本地访问网关 | 后台异步,不阻塞返回 |
| A7 | 返回 `UnifiedProxyView` `+0` | 前端 | 三类账号清单 + 绑定摘要 | 绑定摘要经 `snapshot_summary` `+0` 脱敏 | — |

**链 B:一条按账号隧道的一生(对应 1.5 步骤 4)**

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 | 失败 |
|---|---|---|---|---|---|
| B1 | 需要出口的入口(切号/启动实例/sidecar 组装,调用点) | 前置 | `codex_proxy_engine_preflight.rs` · `for_account` `+0` | 不资格账号直接放行不检查 | 前置错误码 |
| B2 | `codex_proxy_runtime.rs` · `ensure_target` `+0` | 解析 | `configured_url` `+0` | 三级优先出 URL;`is_direct` `+0` 判直连 | `PROXY_ACCOUNT_UNSUPPORTED` |
| B3 | `ensure_target` `+17` | 复用 | slot 内签名比对(`signature` `+0`=sha256) | 签名同且隧道活着→直接复用 | — |
| B4 | `ensure_target` `+25` | 单飞 | `account_starting` + generation | 25ms 轮询内存态,不重读文件 | — |
| B5 | `ensure_target` `+41` | 限流 | `STARTS.acquire`(12s) | 全局并发 ≤4 | `PROXY_ENGINE_TIMEOUT` |
| B6 | `ensure_target` `+45` | 启动 | `src-tauri/src/modules/codex_proxy_engine.rs` · `start_with_binary_options` `+0` | 校验网络选项→解析依赖隧道→`SHUTTING_DOWN` 检查→共享租约→sha256+版本→`start_inner` | `PROXY_ENGINE_STOPPED/TIMEOUT/START_FAILED` |
| B7 | `start_inner` `+39` | 准备 | 随机端口+双 UUID 凭据(989 调用点) | 两个 `127.0.0.1:0` 监听分别占数据口与控制口 | `PROXY_ENGINE_START_FAILED` |
| B8 | `start_inner` `+114` | 保护 | `process::spawn`(调用点) | Windows job object 持有后才继续 | spawn 失败即停 |
| B9 | `start_inner` `+194` | 注入 | `stdin.write_all(config)` + `shutdown`(1137-1145) | 配置含密钥只走 stdin | 写失败→启动失败 |
| B10 | `start_inner` `+203` | 探活 | SOCKS5 握手循环(1162-1188) | desktop 应答 `[5,0]`,否则 `[5,2]`+用户名密码;成功后恢复保存的节点选择 | 退出→排空错误读取→带错误码失败 |
| B11 | `ensure_target` `+52` | 防漂移 | `codex_token_lock_for`(调用点)+重读账号 | 绑定签名或 generation 变→`PROXY_BINDING_CHANGED`,新隧道作废 | 旧绑定完好 |
| B12 | `ensure_target` `+64` | 上线 | swap 进 slot + `attach_if_enabled`(调用点) | 活动面板开始记录该隧道 | — |
| B13 | `impl Drop for NodeTunnel` `+0` | 退役 | abort 错误读取→`request_child_stop`→移出 `CHILDREN` | Drop 即杀(显式 `stop` `+0` 则杀完轮询 2s) | — |
| B14 | `fn shutdown_all` `+0` | 退出 | Weak upgrade 后逐个发信号 | 宿主退出只发信号不等待,覆盖尚在启动的子进程 | — |

### 2.4 字段、转换、状态、持久化与响应

| 数据 | 字段/结构 | 位置锚点 | 持久化 | 谁消费 | 失败行为 |
|---|---|---|---|---|---|
| 安装状态 | `struct EngineInstallStatus` `+0`(supported/installedVersion/assetName/archiveBytes/jobId/phase/receivedBytes/totalBytes/error,camelCase) | install 模块 46 | **不落盘**(内存 `JOB` 全局单槽);持久记录是 active.json(`Installed` 结构,普通文件≤32KB,目录名必须是 `release-<uuid>`) | 前端轮询 | 读盘失败按 `ENGINE_INSTALL_IO` 上抛;慢发布由 status 对账回 completed |
| 安装记录 | `Installed{directory,version,target,archive_sha256,files:Map<名,sha256>}` | `load_record` `+0` | release-*/installed.json(每版本自带)+ active.json(指针) | 启动前 `verify_managed_in` `+0` 逐文件重验 | 任何字段不符→按未安装处理(`Ok(None)`)或 `ENGINE_INSTALL_VERIFY` |
| 统一代理状态 | mode/`struct Reference` `+0`(source_id/item_id/selections…只含标识不含凭据)/snapshot/stale_error | `src-tauri/src/modules/codex_unified_proxy.rs` 25-42 | codex-unified-proxy.json(运行期数据文件),≤2MB,版本 1 | `ensure_loaded` `+0` 冷读;出口解析 | 读失败保留错误重试,不缓存成 off |
| 账号出口字段 | `egress_proxy_url` / `egress_proxy_disabled` / `egress_proxy_client_defaults` | `CodexAccount` 模型(`src-tauri/src/models/codex.rs` · `struct CodexAccount` `+0`) | 加密账号文件;`storage_value` `+0` 是唯一写原始 URL 的路径 | 出口解析 | 前端只见脱敏摘要(`serialize_summary` `+0`:协议/主机/端口) |
| 隧道运行态 | `Runtime{signature,tunnel,account_starting,account_start_generation}` | `codex_proxy_runtime.rs` 16-21 | 内存(`RUNTIMES`) | `status` `+0` 只读观察 | 锁被占→显示 starting,不阻塞 |
| 安装器阶段 | phase:downloading/importing/verifying/extracting/checking/installing(`fn is_busy` `+0`) | install 模块 168 | 内存 | 前端 800ms 轮询 | 忙时一切新安装/预检拒绝 |

### 2.5 核心机制、分支、失败处理与必须保持的规则(每条含 why)

**M1 配置只经 stdin 进入内核** —— `start_inner` 在子进程被 Windows job object 接管后(`+114` 调用点)才把整份 JSON 配置写进 stdin 并立即关闭写端(`+194`)。**为什么**:命令行参数对同机所有进程可见(`ps` 即可读),配置文件会落盘残留;stdin 只存在于父子进程之间的管道内存里,写完即销毁。**不这样会怎样**:代理服务器凭据(随机 SOCKS5 用户名/密码)与上游订阅地址会泄漏给本机任意用户进程。**失效条件**:若未来改为「配置文件+环境变量」模式,此保证失效;改动 spawn 时序(job object 之前写 stdin)会让子进程可能脱离保护。**影响面**:`process::spawn` 时序、`NodeTunnel` 构造、以及任何「把配置写到临时文件」的重构提案。测试 `direct_proxy_auth_is_in_outbound_config_only` `+0` 锁定该约束。

**M2 每隧道随机端口+随机凭据+0700 运行目录** —— 数据口与控制口都用 `127.0.0.1:0` 抢随机空闲端口(`+39`),SOCKS5 凭据是两个每次生成的 UUID(`+46`),工作目录 `cockpit-mihomo-{uuid}` 以 0700 创建(`impl RuntimeDirectory` · `create` `+10`)。**为什么**:多账号多隧道互不可见、互不冲突;即使本机其他用户进程探测到端口,没有凭据也用不了(desktop 模式除外,它显式关闭认证因为目标是被管进程注入)。**失效条件**:把端口/凭据固定化即失效;unix 之外平台无 0700 语义,依赖目录随机名兜底。**影响面**:任何隧道复用优化都不能跨账号共享凭据。

**M3 控制面凭据绝不外露** —— 控制器 API 用随机 secret,并且 CORS 只允许 `http://cockpit.invalid`、禁私网(`+65`);`RequestRouteObserver` `+0` 序列化给前端的是脱敏 proxy_url(测试断言 `user:password@`、query token 全剥掉);账号响应层 `serialize_summary` `+0` 只给协议/主机/端口。**为什么**:控制器能切换出口节点,等于代理凭据同级别的权限;前端只需要「展示」不需要「凭据」。**不这样会怎样**:任意网页(浏览器在用户机上)可打控制器接口换节点/读节点列表。**影响面**:新增任何返回 controller 信息的命令都必须过这道脱敏;`is_busy` 阶段名、活动面板字段同样只出计数。

**M4 租约即生命:NodeTunnel 的 Drop 语义** —— `struct NodeTunnel` 的 docstring 直述「Drop 即杀子进程,包括探测途中被取消」;`_dependencies` 持有依赖隧道(父死子死),`_engine_lease` 是托管二进制旁 `.lease` 的共享文件锁,`_runtime_dir` 用 `Arc` 允许多租户共享目录。**为什么**:代理内核是无 UI 的后台进程,唯一可靠的回收钩子就是 Rust 的 Drop;显式 stop 只用于「想确认退出」的场景(杀完 2 秒轮询)。**失效条件**:把隧道塞进没有 Drop 的缓存、或把租约分离出隧道结构,就会出现孤儿 mihomo 进程。**影响面**:长连账号隧道的租约转交 per-account runtime store(`NodeTunnel` docstring 明说),探测路径取消时才不会误杀长连隧道。

**M5 先起新、再换旧(替换协议)** —— `ensure_target` 启动成功后,在账号 token 锁+generation 双重校验下才替换 slot 里的旧隧道(`+52~+62`);`publish_client_binding` `+0` 同型(先起新候选,失败 drop 候选杀新进程,旧绑定完好)。**为什么**:替换失败时必须保证「旧路由还活着」,否则账号会瞬间断网。**不这样会怎样**:先杀旧再起新,一旦新进程起不来(端口占用/二进制损坏),账号停留在无出口状态。**失效条件**:校验窗口内账号绑定被并发修改 → `PROXY_BINDING_CHANGED` 作废本次;这是设计而非缺陷——旧绑定仍然有效。**影响面**:任何「重启隧道」类命令都必须沿用该协议。

**M6 只失效、不预启动的收敛** —— 统一代理变更后 `invalidate_changed_bindings` `+0` 只把签名不符的 slot 清空(take 隧道→Drop 杀),注释明说「避免一次性拉起 N 个内核进程」;真正需要出口的入口各自在自己的 `ensure*` 里按新配置重建。读账号失败时**跳过**该账号(注释:「失败的共享配置读取不能把已知可用路由当作未绑定」)。**为什么**:N 个账号 × 立即重建 = 资源尖峰;按需重建把成本摊到真实流量。**失效条件**:若某入口永远不经过 `ensure_target` 而直接读旧 URL,会拿到已失效配置——新增出口消费方必须走 `ensure_target`/`load`。**影响面**:`spawn_reload_after_unified_change` `+0` 的两个下游(失效+网关通知)是统一代理语义的完整性所在。

**M7 统一代理只存「引用+快照」,不改账号文件** —— commands 文件头 docstring 直述;`enable` `+0` 校验快照前缀,状态落 codex-unified-proxy.json;`ensure_loaded` `+0` 保证「读失败不缓存成 off」。**为什么**:改写账号文件会让「关闭统一代理」变成一场需要逐账号回滚的迁移;只存引用则关闭=清空一个文件,天然幂等、可随时退出。**失效条件**:目录源删除/变更时快照失配 → `CATALOG_NOT_FOUND`/`CATALOG_CHANGED` → 前端「功能已自动关闭」。**影响面**:任何想「启用统一代理时顺手写账号字段」的改动都会破坏幂等承诺。

**M8 资格门禁:为什么只有官方 OAuth 账号** —— `eligible` `+0` 排除 API Key(用户自管出口)、agent identity / web session(认证形态不走 ChatGPT 通道)、待完成 OAuth(没有可用上游)、自定义供应商与 Grok 上游绑定(已有自己的出口语义)。测试名 `only_oauth_accounts_consume_proxy_settings` `+0` 固化。**为什么**:代理注入改写的是「Cockpit 帮你出网」的链路;第三方供应商账号的出口由供应商配置决定,两套语义叠加会产生「谁包谁」的歧义。**影响面**:新增账号认证形态时必须回答「它该不该吃代理」并更新 `eligible` 与 1.1 前置表。

**M9 安装管线:staging → 校验 → 试运行 → CAS 提交 → 原子发布 → 修剪** —— `install_at` `+0` 全程可取消(每步间 `control.check`);发布段用 CAS(state 0→2)保证取消不能闯入;每版本目录自带 installed.json,并发安装互不破坏(注释:`+67`);发布 rename 遇 Windows 安全扫描句柄时按 50ms→500ms 退避重试至多 12 次(`transient_publish_error` `+0` 只认 PermissionDenied/raw 5/32,其余错误立即失败保留 staging);`prune_releases` `+0` 保留当前+1 个旧版本,持排他锁期间改名再删,「新启动拿不到旧路径」。**为什么**:mihomo 是要执行的本机二进制——先试运行(CPU/OS 兼容)再发布,坏包根本进不了正式目录;版本目录化让回滚与并发安装都变成普通文件操作。**失效条件**:12 次重试耗尽仍被占用 → `ENGINE_INSTALL_IO`,但 staging 保留可重试。**影响面**:改发布逻辑必须保住「active.json 与 release 目录可能短暂不一致」时的 status 对账逻辑(`status` `+0` 的慢发布对账)。

**M10 预检单飞但结果不缓存** —— `struct Checks` `+0` 用 watch channel 合并并发点击为一次磁盘/版本检查(测试断言只跑一次),但检查完成即清槽:注释「删除、损坏、修复完成在下一次操作立即可见」。**为什么**:预检是对「显式操作」的门禁,不是状态展示——缓存会让「刚删掉的引擎仍被放行」。**失效条件**:把它改成带 TTL 的缓存即失效。**影响面**:`require` `+0` 的收尾二次 `check_not_installing`(检查期间可能开始了修复)必须保留。

### 2.6 开发实现图、常量与开关表、异常对照表

```mermaid
flowchart LR
    subgraph FE[前端]
        P[CodexProxyEngineProvider<br/>全局挂载+前置弹窗] --- C[useCodexProxyEngineController<br/>安装/导入/取消+800ms轮询]
        C --> SVC[services 层 invoke]
    end
    SVC --> CMDU[commands/codex_unified_proxy<br/>get/preview/apply/disable]
    SVC --> CMDE[commands/codex_proxy_engine<br/>status/preflight/install/cancel/activity]
    CMDU --> UP[codex_unified_proxy<br/>Reference+快照 → codex-unified-proxy.json]
    CMDU --> PRE[codex_proxy_engine_preflight<br/>Checks 单飞 15s]
    CMDE --> INST[codex_proxy_engine_install<br/>JOB 单槽 → staging → CAS 发布 → prune]
    UP --> RT[codex_proxy_runtime<br/>RUNTIMES+STARTS(4)<br/>invalidate→ensure_target]
    PRE --> RT
    RT --> ENG[codex_proxy_engine<br/>start_inner: 随机端口/凭据<br/>0700 目录 → stdin 配置 → SOCKS5 探活]
    ENG --> MH[(mihomo 子进程<br/>Windows job object)]
    ENG --> OBS[RequestRouteObserver 脱敏]
    OBS --> ACT[codex_proxy_activity<br/>attach_if_enabled/detach]
    RT --> AP[codex_account_proxy<br/>eligible+三级优先解析]
```

- **前提**:`src-tauri/src/lib.rs` 注册(1329-1343 与 catalog/country 命令族);`CodexProxyEngineProvider` 在 main.tsx 全局挂载。
- **分支**:直连出口不经 ENG;资格外账号在 AP 处短路。
- **终点**:账号连接走隧道或原出口;所有子进程由租约 Drop/`shutdown_all` 回收。

**常量与开关表**

| 名称 | 值 | 锚点 | 改了会怎样 |
|---|---|---|---|
| `ENGINE_VERSION` | `"1.19.33"` | `src-tauri/src/modules/codex_proxy_engine.rs` · `Const:ENGINE_VERSION` `+0` | 与已装二进制/清单不符→全部按未安装处理 |
| `START_TIMEOUT` | 8s(inspection 模式 35s) | `Const:START_TIMEOUT` `+0`、`start_with_binary_options` `+9` | 缩短→慢网络下启动误报超时 |
| 启动并发 | 信号量 4 | `codex_proxy_runtime.rs` · `static STARTS` `+0` | 调大→同时拉起更多内核,内存尖峰 |
| 发布重试 | 12 次,50ms→500ms | `src-tauri/src/modules/codex_proxy_engine_install.rs` · `Const:PUBLISH_RENAME_ATTEMPTS` `+0` 等 | 调小→Windows 安全扫描期发布误报失败 |
| 统一代理存储 | ≤2MB,版本 1 | `src-tauri/src/modules/codex_unified_proxy.rs` · `Const:STORE_FILE` `+0` | 超限→读写拒绝 |
| 资源清单 | 编译期嵌入 | `src-tauri/src/modules/codex_proxy_engine_install.rs` · `Const:MANIFEST` `+0`(include_str! 指向 `sidecars/mihomo/upstream-assets.json`) | 清单版本≠`ENGINE_VERSION`→安装入口报「不支持」 |

**异常码对照表(生产可见 ↔ 代码)**

| 错误码 | 用户看到 | 代码锚点 |
|---|---|---|
| `PROXY_ENGINE_MISSING` | 「需要代理引擎」弹窗 | `is_prerequisite_error` `+0` 列入前置类;`engine_path` `+0` |
| `PROXY_ENGINE_TIMEOUT` | 操作超时提示 | `start_inner` 外层超时、预检 15s |
| `PROXY_ENGINE_START_FAILED` | 启动失败提示 | 目录创建/端口/凭据/spawn 各失败点 |
| `PROXY_BINDING_CHANGED` | 启动作废(旧路由不变) | `ensure_target` `+52~+62` |
| `PROXY_ACCOUNT_UNSUPPORTED` | 非官方 OAuth 账号不支持 | `eligible` `+0` 与命令层检查 |
| `ENGINE_INSTALL_BUSY` / `UNIFIED_PROXY_BUSY` | 忙提示 | `begin` `+0` / `APPLY_LOCK` try_lock |
| `UNIFIED_PROXY_INVALID` / `UNIFIED_PROXY_STALE` | 快照无效/来源失效提示 | `enable` `+0` / decode 失败 |
| `CATALOG_NOT_FOUND` / `CATALOG_CHANGED` | 「来源已被删除/已失效」 | `src-tauri/src/modules/codex_unified_proxy.rs` · `Const:STALE_SOURCE_REMOVED` `+0` 等 |

### 2.7 验证方式与可观察结果

- **代码已回核**:2.3 两条链的每一步均有当前工作区锚点;测试断言见 2.1 测试行(URLTest 选快节点、控制器 401、重试只认临时错误、单飞只跑一次、取消不落依赖变更)。
- **可复跑验证**:`cargo test --package cockpit-tools -- --test-threads=1`(涉及共享存储的模块需单线程);前端 `npm test -- src/components/codex/useCodexProxyEngineController.test.ts`。
- **生产实测**:引擎实际启停、安装耗时、统一代理切换的实际表现未在本机运行验证 `[待运行验证]`。

### 2.8 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| `EngineInstallStatus` 字段 | 前端 `EngineInstallStatus` 类型与 800ms 轮询逻辑、`codexProxySetup.ts` readiness |
| `eligible` 判定 | 1.1 前置表、`for_account` 短路语义、活动面板 clear 命令的资格检查 |
| `start_inner` 时序 | M1/M2 两条红线(stdin 时序、随机凭据)与全部 `PROXY_ENGINE_*` 错误码消费方 |
| `Reference`/快照结构 | 目录绑定深潜篇(计划 28)、`CATALOG_*` 哨兵语义、前端统一代理面板 |
| 引擎路径解析 | 打包脚本(51 篇)与发行包资源布局(macOS/Linux 分支) |
| 新增出口消费方 | 必须经 `ensure_target`/`load`,不得绕过 M6 的按需重建 |

**本篇未覆盖**(转独立篇目):本地访问网关 100+ 模块 → 26 篇;客户端代理 → 27 篇;资源目录(21 个 `codex_proxy_catalog_*` 命令)、订阅解析、native profile、绑定校验内部 → 计划新增 28 篇;活动记录内部 → 26/28 篇关联段落。

---

## 3. 证据、缺口与源码索引

- **已回核**:`src-tauri/src/modules/codex_proxy_engine.rs` 28-122、394-519、532-600、883-1220 区间函数体;`src-tauri/src/modules/codex_proxy_runtime.rs` 1-60、240-300、494-560、640-760、950-1016;`src-tauri/src/modules/codex_account_proxy.rs` 11-135 与测试;`src-tauri/src/modules/codex_proxy_engine_install.rs` 23-46、134-253、303-414、467-512、564-665、700-855;`src-tauri/src/modules/codex_proxy_engine_preflight.rs` 全文;`src-tauri/src/modules/codex_unified_proxy.rs` 17-60、182-204、280-300 与 commands 全文;前端 Provider/Controller 全文;zh-CN 文案键。
- **证据索引**:`.progress/evidence/21-proxy-engine.md`(约 120 条,含行号与调用关系)。
- **`[推断]`**:「安装完成日志「用户请求的内核安装完成」为中文直出」来自源码字符串;「URLTest 自动选快节点」由真实内核测试断言支撑,非注释直述。
- **`[待运行验证]`**:引擎启停/安装/统一代理切换的实机表现;`ENGINE_INSTALL_TIMEOUT` 具体秒数(常量定义未逐行读,仅知存在)。
- **源码索引**:`src-tauri/src/modules/codex_proxy_engine.rs:29:ENGINE_VERSION;87:NodeTunnel;943:start_inner;502:shutdown_all;551:engine_path`;`src-tauri/src/modules/codex_proxy_runtime.rs:52:RUNTIMES;646:ensure_target;954:invalidate_changed_bindings;1010:spawn_reload_after_unified_change`;`src-tauri/src/modules/codex_account_proxy.rs:47:eligible;71:configured_url`;`src-tauri/src/modules/codex_proxy_engine_install.rs:31:JOB;574:install_at;797:lease_managed;813:prune_releases`;`src-tauri/src/modules/codex_proxy_engine_preflight.rs:58:require`;`src-tauri/src/modules/codex_unified_proxy.rs:33:Reference;285:enable`;`src-tauri/src/commands/codex_unified_proxy.rs:78:codex_unified_proxy_apply`;`src-tauri/src/commands/codex_proxy_engine.rs:39:codex_proxy_engine_status`;`src/components/codex/CodexProxyEngineProvider.tsx:8:CodexProxyEngineProvider`。
- **关联**:20(Codex 账号体系)、22(唤醒调度)、23(CLI daemon)、10(账号存储)、11(加密)、50(数据目录)、51(打包脚本)、26/27/28(计划深潜篇)。

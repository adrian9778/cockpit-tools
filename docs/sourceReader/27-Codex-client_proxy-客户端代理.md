# Codex client_proxy 客户端代理

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:**客户端代理**——给「第三方客户端账号」(API Key 账号,如官方 CLI 绑定的 key 账号)单独决定出口的子系统:五档模式、合成身份注入桌面路由器、稳定回环端口注册表、fail-closed 注入。与 21 篇(账号级代理/引擎)和 26 篇(本地访问网关)是三兄弟关系。**不覆盖**:网关路由(26 篇)、引擎租约(21 篇)、统一代理(21 篇 M7)。

## 0. 结论速览

### 0.1 这项能力现在能做什么

API Key 账号的「客户端」(比如绑定该 key 的某个 CLI 工具)可以单独选五档出口:**跟随统一代理 / 跟随客户端默认 / 绑定到某个 OAuth 账号的出口 / 独立出口(选订阅节点)/ 直连**。Cockpit 给每个配置了出口的客户端分配一个**稳定回环端口**(进程内不变、重启后按注册表恢复),启动该客户端时把端口注入——客户端以为自己在用普通代理,实际流量进了 Cockpit 的管理面。**没有配置出口的客户端绝不注入**(宁可直连也不静默代理)。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 五档模式枚举:`Inherit / ClientDefaults / BoundOauth / Independent / Direct`(snake_case)——即账号代理卡片五选项 | `src-tauri/src/modules/codex_client_proxy.rs` · `enum Mode` `+0`(24-31) |
| 2 | 客户端代理**只服务 API Key 账号**:`target_account` 强制 `is_api_key_auth`,否则 `CLIENT_PROXY_TARGET_UNSUPPORTED` | 同文件 · `target_account` `+0`(145-159) |
| 3 | 注入用的账号是**合成身份**:「Synthetic identities exist only in the desktop router, never in account files or upstream pools」;凭据/模型路由/用量/归属必须继续用原账号 | 同文件 · 注释(416)与 `upstream_route` 注释(422-423) |
| 4 | BoundOauth 缺绑定或绑定账号不可代理 → `CLIENT_PROXY_BOUND_OAUTH_MISSING`;独立模式的来源被删 → **fail closed**(`CLIENT_PROXY_STALE`),注释:「A deleted source must fail closed…」 | 同文件 · `bound_snapshot` `+0`(223-240)、`validate_reference` `+0`(265-278) |
| 5 | 稳定端口契约:「同一账号在本进程内拿到同一回环端口,重启后按注册表恢复」;注册表恢复扫描只读尽力而为,**分配走校验读——未知所有权绝不当作空注册表** | `codex_proxy_desktop_router.rs` · `ensure` docstring(305-307)、注释(173-174) |
| 6 | **fail-closed 注入**:「配置了路由的请求必须注入或显式失败;监听失败返回 None 会静默走系统代理」 | 同文件 · 注释(326-327) |
| 7 | 绑定账号请求在稳定入口装不上时**必须失败**(25 秒超时 → `PROXY_ENGINE_TIMEOUT`) | 同文件 · `ensure_account_entry` `+0`(353-359) |
| 8 | 桌面路由表上限 8192 条,`/_cockpit/proxy-route` 单路径,SECRET 每进程随机 | `codex_proxy_desktop_routes.rs` · `Const:PATH` `+0`(9)、`Const:MAX_ROUTES` `+0`(10)、`Const:SECRET` `+0`(11) |

---

## 1. 生产视角

**小结**:这层服务的是「给工具配代理」的用户——五档选择每档的可预期行为与失败形态都在下表。

### 1.1 参与者、真实入口与前置条件

| 上游能力 | 动作 | 用户可见承诺 |
|---|---|---|
| 账号代理卡片(五档选择) | 为 API Key 账号的客户端配出口 | 保存后重启该客户端即生效 |
| 启动绑定该账号的 CLI | 注入稳定端口 | 同一客户端每次启动端口一致;CLI 重启后仍恢复 |
| 绑定 OAuth 档 | 出口跟随被绑 OAuth 账号 | 被绑账号代理失效时报「绑定 OAuth 出口缺失」,不静默直连 |
| 独立出口档 | 选订阅节点 | 来源被删后标 stale,不静默回退 |

**前置条件**:目标账号是 API Key 型(21 篇 eligible 的补集场景);统一代理/引擎按所选档位参与。

### 1.2 生产主流程图(一次客户端启动的注入)

```mermaid
flowchart TD
    L[启动绑定某 API Key 账号的 CLI] --> T{该客户端配了出口档?}
    T -->|Inherit 跟随| H{账号级出口有值?}
    H -->|无| INH[直连启动,不注入]
    H -->|有| P
    T -->|Direct| D[明确直连]
    T -->|ClientDefaults| CD[客户端默认,不注入]
    T -->|BoundOauth/Independent| RAW[解析出口快照<br/>stale 则失败]
    RAW --> P{桌面路由端口就绪?}
    P -->|是| INJ[注入稳定回环端口启动]
    P -->|否| FAIL[显式失败,绝不静默走系统代理]
```

- **前提**:目标为 API Key 账号;出口快照有效。
- **分支**:五档;注入/显式失败两态。
- **终点**:客户端流量进管理面或明确直连。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出 | 失败时 |
|---|---|---|---|---|
| 保存五档 | target+mode+快照 | 加密存储(≤1024 项/4MB)+缓存失效 | 视图 | Independent 无快照拒绝 |
| 解析路由 | target | mode→出口快照→合成账号 | 合成身份 | stale/缺绑定错误码 |
| 端口安装 | route id | 注册表+监听 | 稳定端口 | 25s 超时显式失败 |
| 启动注入 | 启动参数 | 注入端口 | CLI 进程 | fail-closed |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到/CLI 表现 | 底层 |
|---|---|---|
| 未配档的客户端 | 正常启动,不注入 | ensure_for_account 早退 |
| 绑定账号被删 | 「绑定 OAuth 出口缺失」 | BOUND_OAUTH_MISSING |
| 独立来源被删 | stale 标记,不回退 | fail closed |
| 换端口重启应用 | 客户端仍按注册表恢复端口 | registry |
| 重复保存 | 幂等覆盖 | 加密 store |
| 非 API Key 账号进此页 | 「不支持的目标」 | target_account 拒绝 |

**边界与非目标**:不覆盖 OAuth 账号自身(那是 21 篇账号级代理);合成身份绝不入库/上游;端口注册表是单机语义。

### 1.5 一次真实操作示例

**主例:给 CLI 客户端配「绑定 OAuth 出口」**

1. 用户有一个 API Key 账号 K(第三方中转),把官方 CLI 绑定到 K;现在想让这个 CLI 的流量走 OAuth 账号 A 的隧道。
2. 在账号代理卡片给 K 选「绑定 OAuth」并指向 A → 保存(K 不动,A 也不动,只写了 K 的客户端代理设置)。
3. 重启该 CLI → 解析:bound_account_id=A → A 的 configured_url → 预检 → 桌面路由为 `__client_proxy__:K` 安装稳定端口 → 注入启动。
4. CLI 流量进端口,走 A 的隧道;用量/归属记在 K(合成身份只管传输)。
5. 用户删掉 A → 下次启动报「绑定 OAuth 出口缺失」——**不会**静默直连。

**失败对照**:端口监听意外失败 → 注入显式失败(错误上抛),CLI 不启动或提示错误;注释明言「静默回退系统代理」是被禁止的行为——用户以为走了隧道实际裸奔,比失败更糟。

---

## 2. 开发视角

**小结**:三个文件三分工——codex_client_proxy.rs(设置/解析/合成身份)、desktop_router(端口注册表/安装)、desktop_routes(请求路由表);全路径见下表。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 设置与解析 | `src-tauri/src/modules/codex_client_proxy.rs` · `enum Mode` `+0`(24)、`Const:ROUTE_PREFIX` `+0`(15)、`target_account` `+0`(145)、`bound_snapshot` `+0`(223)、`load_proxy_route` `+0`(428)、`resolve` `+0`(446)、`resolve_prepared_route` `+0`(468)、`target_view` `+0`(547)、`validate_reference` `+0`(265) | 752 行 |
| 合成身份 | 同文件 · `synthetic` `+0`(402)、`upstream_route` `+0`(424) | 注释即红线 |
| 端口注册表 | `src-tauri/src/modules/codex_proxy_desktop_router.rs` · `ensure` `+0`(308)、`ensure_for_account` `+0`(333)、`ensure_account_entry` `+0`(353)、`prepared_url` `+0`(362)、`registry_path` `+0`(169) | fail-closed 注释群 |
| 路由表 | `src-tauri/src/modules/codex_proxy_desktop_routes.rs` · `Const:PATH` `+0`(9)、`Const:MAX_ROUTES` `+0`(10)、`Const:SECRET` `+0`(11)、`enum Route` `+0`(13) | 8192 上限 |
| 启动装配 | `src-tauri/src/modules/process_close_lifecycle.rs` · `start_codex_with_args_and_env_and_egress` `+0`(2540) | 注入点 |
| 前端 | `src/services/codexProxyTargetService.ts`(`acceptCodexProxyTarget` `+0` 20 等);账号代理卡片组件群 | 视图映射 |
| 联动 | `codex_proxy_runtime.rs`(`load_stored` `+0` 528 先 route_target;`publish_client_binding` `+0` 741) | 21 篇链 B |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 |
|---|---|---|---|---|
| P1 | 保存命令 | 异步 | `save`/`save_account_binding`(300/590) | 加密写+缓存失效 |
| P2 | 启动 CLI | 异步 | `resolve` `+0` | 五态分派(450-465) |
| P3 | BoundOauth/Independent | 异步 | `load_proxy_route` `+0` → `bound_snapshot`/`validate_reference` | stale fail-closed |
| P4 | 有出口 | 异步 | `resolve_prepared_route` `+0` | preflight(Desktop)→desktop_target→router ensure |
| P5 | router `ensure` `+0` | 混合 | 注册表+监听 | 进程内稳定/跨重启恢复;fail-closed |
| P6 | 绑定账号入口 | 异步 | `ensure_account_entry` `+0` | 25s 超时;失败即错 |
| P7 | 传输层 | 读 | `upstream_route` `+0` | 合成身份只管传输 |

### 2.3 字段、转换、状态、持久化

| 数据 | 结构 | 锚点 | 持久化 |
|---|---|---|---|
| 客户端代理设置 | `Store{version, targets: Map<target, Setting>}`;Setting{mode, snapshot, reference, stale_error…} | `Store`/`Setting` `+0`(35-49) | 加密 JSON(kind=`codex-client-proxies`,≤4MB) |
| 合成账号 | `CodexAccount` 假体(email 清空/auth_mode=Apikey/egress 字段按 mode) | `synthetic` `+0`、`target_view` `+0`(566-570) | **不落盘** |
| 端口注册表 | PORTS_FILE | `registry_path` `+0` | 数据目录;跨重启恢复 |
| 路由表 | `(String, SocketAddr) → Route::Engine…` | `enum Route` `+0` | 内存,8192 上限 |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 五档模式是「跟随/默认/绑定/独立/直连」的完整覆盖** —— 每档一个明确语义,没有「自动猜测」。**为什么**:代理决策含糊就会静默直连或意外代理;显式枚举让每档可测试。**不这样会怎样**:布尔「开/关」无法表达「跟随统一代理但绑定 OAuth」这类组合。**影响面**:前端五档 UI 与枚举一一对应;新增档位需全链(存储/解析/注入)同步。

**M2 合成身份「只存在于桌面路由器」** —— 注释 416 与 422-423 双重划界。**为什么**:client proxy 的出口是「传输层属性」,若合成身份流入账号库/上游池,会凭空多出假账号、污染用量归属。**不这样会怎样**:路由器生成的假账号被当成真实账号参与配额/切换。**影响面**:任何拿到 `load_route` 结果的代码只能当传输参数用;持久化/展示走 `target_view`(email 清空防误导)。

**M3 fail-closed 三连** —— 来源删除 validate_reference 显式失败;监听失败不静默 None;绑定入口装不上报错。**为什么**:代理是安全边界,「看起来配了实际没生效」是静默裸奔。**不这样会怎样**:用户以为流量走了隧道,实际系统代理直连。**失效条件**:失败意味着客户端可能启动不了——这是接受的代价(对比静默裸奔)。**影响面**:新增注入路径必须保持「显式失败」纪律。

**M4 稳定端口的进程内/跨重启双语义** —— docstring 305-307:进程内恒定+重启后按注册表。**为什么**:客户端配置里写死了端口,端口漂移=配置失效;注册表让它跨重启稳定。**失效条件**:注册表损坏走「校验读」不当作空(注释 173-174)——宁可报错不可覆盖他人端口。**影响面**:手动删注册表会失去稳定性;备份包含该文件。

**M5 未知所有权不当空表** —— 注释 173-174。**为什么**:注册表可能被并发进程写一半;当成空表会重分配已用端口,两个客户端抢一个端口。**影响面**:注册表读写必须全走 checked read。

**M6 客户端代理只管 API Key 账号** —— `target_account` 硬校验。**为什么**:OAuth 账号已有账号级代理(21 篇,统一代理/独立绑定);两套若都作用于 OAuth 账号会产生「谁赢」歧义。**影响面**:21 篇 eligible 与本篇校验互为补集的语义要在文档与 UI 都说清。

### 2.5 开发实现图

```mermaid
flowchart LR
    subgraph UI[账号代理卡片(五档)]
        SAVE[保存 Setting] --> STORE[(codex-client-proxies.json<br/>加密 ≤1024 项)]
    end
    LAUNCH[启动绑定 K 的 CLI] --> RES[resolve 五态分派]
    RES -->|Inherit 有出口| PRE
    RES -->|BoundOauth| BS[bound_snapshot<br/>绑定 OAuth 账号出口]
    RES -->|Independent| VR[validate_reference<br/>来源删除→stale]
    RES -->|Direct/ClientDefaults| NOINJ[不注入]
    BS & VR & PRE[resolve_prepared_route<br/>preflight+desktop_target] --> DR[desktop_router.ensure<br/>注册表+监听 fail-closed]
    DR --> INJ[注入稳定端口]
    INJ --> DR2[desktop_routes /_cockpit/proxy-route<br/>Route::Engine → 引擎隧道(21)]
    DR2 --> TUN[(mihomo 隧道)]
```

- **前提**:目标为 API Key 账号;出口快照有效。
- **分支**:五态;注入/显式失败。
- **终点**:客户端流量经引擎或明确直连;注册表跨重启稳定。

### 2.6 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| `Mode` 枚举 | 存储/解析/注入/前端五档 UI 全链 |
| 合成身份字段 | 「只入路由器」红线(M2);`target_view` 脱敏 |
| 注册表格式 | checked read(M5);备份说明 |
| 错误码族 | `CLIENT_PROXY_*` 前端映射 |
| `ROUTE_PREFIX` | 与 26 篇网关 target 语法的兼容 |

**本篇未覆盖**:desktop_routes.rs 的 Route::Engine 转发循环体、`save`/`save_account_binding` 函数体、`process_close_lifecycle.rs` 注入点细节(2540 起)——`[源码未确认]`;26 篇网关侧 target 语法。

---

## 3. 证据、缺口与源码索引

- **已回核**:`src-tauri/src/modules/codex_client_proxy.rs` 15-58、77-159、208-298、402-486、539-588;`src-tauri/src/modules/codex_proxy_desktop_router.rs` 166-216、305-362;`src-tauri/src/modules/codex_proxy_desktop_routes.rs` 8-14。
- **`[推断]`**:「五档与前端账号代理卡片一一对应」由 `target_view` 的展示字段与 21 篇 zh-CN 文案(disabledHint/modeUnifiedHint)组合推断。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`src-tauri/src/modules/codex_client_proxy.rs:15:ROUTE_PREFIX;24:Mode;145:target_account;208:bound_account_id;223:bound_snapshot;265:validate_reference;402:synthetic;424:upstream_route;428:load_proxy_route;446:resolve;468:resolve_prepared_route;547:target_view`;`src-tauri/src/modules/codex_proxy_desktop_router.rs:169:registry_path;308:ensure;333:ensure_for_account;353:ensure_account_entry;362:prepared_url`;`src-tauri/src/modules/codex_proxy_desktop_routes.rs:9:PATH;10:MAX_ROUTES;11:SECRET;13:Route`。
- **关联**:21(账号级代理/引擎)、26(本地访问网关)、10(存储)。

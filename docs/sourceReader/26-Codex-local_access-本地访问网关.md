# Codex local_access 本地访问网关

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。子系统规模:`src-tauri/src/modules/` 内 **174 个** local_access 相关文件(当日计数),另有 `codex_native_api/` 契约与服务器。本篇深潜**核心机制**——路由契约(RouteRequest/Route/ServiceError 逐字段)、网关运行时与作用域、原生传输(指纹/ALPN/代理快照)、SSH API 服务、与代理引擎的联动;其余 150+ 文件给结构地图与归属。**不覆盖**:单文件级逐函数深潜(量大,按需增补)、Claude 桌面网关(30 篇关联)、前端 API 服务页细节(43 篇)。

## 0. 结论速览

### 0.1 这项能力现在能做什么

「API 服务」让本机与远程的 CLI 工具(官方 Codex CLI 等)通过 Cockpit 的**本地网关**使用账号池:请求进来 → 按模型/会话/账号偏好/能力要求**选一个账号**(Route) → 带上该账号的凭据转发上游;并发受限(permit)、断流续接(continuity)、配额本地闸门、官方授权回退、SSH 远程账号也能进池。它同时是代理引擎(21 篇)的下游消费者——网关出口随账号绑定走隧道。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 路由契约三件套 `RouteRequest`/`Route`/`ServiceError` 的**每个字段都带安全语义注释**,是一份可执行的边界合同 | `src-tauri/src/modules/codex_native_api/contract.rs` · `struct RouteRequest` `+0`(25-47)、`struct Route` `+0`(144-181)、`struct ServiceError` `+0`(238-255) |
| 2 | `target_account_id` 是 **host-only**:「public callers must not acquire broader scope through this header」——公共调用者不能靠头扩权 | 同文件 · `RouteRequest.target_account_id` 注释(32-33) |
| 3 | `permit` 持有到「请求或流真正结束」——并发闸门覆盖流式响应全程;测试里信号量满返回 `429 account_busy` | 同文件 · `Route.permit` 注释(179-180);`src-tauri/src/modules/codex_native_api/tests.rs` 130-138 |
| 4 | 失败分类是**本地举证制**:`transport_failure` 必须是本地类型化证据、「never inferred from an upstream message」;`upstream_not_sent` 只认 HTTP 发出前的构建/连接失败(超时不算) | 同文件 · `ServiceError` 注释(247-251) |
| 5 | 本地配额闸门拒绝的账号 ID **不出公共错误响应**(`local_rejected_account_id`)——上游错误出界消毒 | 同文件 · 注释(252-254) |
| 6 | 续接与所有权分离:`continuity_account_id` 只管凭据命名空间,业务归属始终 `account_id`;`owner_id` 含工作区且**独立于 token 刷新** | 同文件 · `Route` 注释(146-149) |
| 7 | 网关监听端口在代理通道重建后**保持稳定**,只刷新 sidecar 策略/鉴权元数据(「its dial port stays stable」) | `codex_proxy_runtime.rs` 注释 136 与 `notify_local_access_gateway_after_proxy_change` `+0`(137-139) |
| 8 | 作用域(scope)重绑对**运行中的原生网关**生效并持久化;生命周期操作互斥有超时 | `codex_local_access_tests_service_transitions.rs` · `access_scope_rebinds_a_running_native_gateway_and_persists` `+0`(51)、`disable_times_out_while_another_lifecycle_operation_holds_lock` `+0`(182) |

---

## 1. 生产视角

**小结**:用户视角是「把账号加进 API 服务池 → CLI 工具配好本地端点 → 请求被智能分配」。下表把可观察行为钉死。

### 1.1 参与者、真实入口与前置条件

| 上游能力 | 动作 | 用户可见承诺 |
|---|---|---|
| API 服务页(池/配额地板/成员) | 管理账号池成员 | 成员变更即时反映到路由候选 |
| 官方 Codex CLI | 指向本地网关端点 | 按模型/会话智能选号;断流续接 |
| SSH 远程账号 | 加入 API 服务 | 远程账号与本地账号同池(SSH 目录路径/端口有专属逻辑) |
| 代理切换 | 触发网关重载 | CLI 连接的端口不断(拨号口稳定),策略后台换 |

**前置条件**:网关运行中;账号可路由(凭据有效、未被本地闸门拒绝)。

### 1.2 生产主流程图(一次 CLI 请求的路由)

```mermaid
flowchart TD
    C[CLI 工具请求本地网关] --> R[构造 RouteRequest<br/>model/会话/偏好/能力]
    R --> G{本地配额闸门}
    G -->|无可用账号| REJ[429 account_busy 等<br/>被拒账号 ID 不外泄]
    G -->|选中| RT[构造 Route:<br/>owner/continuity/ACL 指纹/permit]
    RT --> U[带账号凭据转发上游<br/>Responses/Chat/Anthropic 三协议]
    U -->|成功| OK[响应回 CLI<br/>permit 持有到流结束]
    U -->|官方路由失败| FB[同源本地回退<br/>official_fallback_* 记录]
    FB --> OK
    U -->|传输失败| ERR[本地类型化错误<br/>区分 upstream_not_sent]
    ERR --> CLI[CLI 收到消毒后的错误]
```

- **前提**:网关运行;池内有可路由账号。
- **分支**:闸门/回退/传输失败三路;图片请求与辅助操作有独立路径。
- **终点**:响应或消毒错误;permit 全程持有。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出与接收方 | 失败时 |
|---|---|---|---|---|
| 路由决策 | RouteRequest | 按 model/偏好/能力选账号 | Route(含凭据头) | 闸门拒绝→429 |
| 转发 | Route | 按协议(wire_api)发上游 | 上游响应 | 传输失败本地举证 |
| 回退 | 官方失败 | same-source local fallback | 记录 fallback 注册 | 记录进错误 |
| 作用域变更 | 用户设置 | 重绑运行中网关+持久化 | 新 scope 生效 | 生命周期锁超时 |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到/CLI 收到 | 底层 |
|---|---|---|
| 池满 | `429 account_busy` | permit 信号量 |
| 模型被 Key 策略排除 | `403 model_excluded`(测试语义) | model ACL |
| 上游炸了 | 消毒后的错误;不泄露被拒账号 | 出界消毒 |
| 官方路由抖动 | 用户无感(同源回退) | official_fallback_* |
| 改作用域 | 网关不断线,新范围生效 | scope rebind |
| 换代理 | CLI 不掉线 | 拨号口稳定 |

**边界与非目标**:网关不做 HTTPS 终结对外(本地端点);`target_account_id` 只在 host 侧有效;图片输入与生成是两条独立判定。

### 1.5 一次真实操作示例

**主例:官方 CLI 经网关发一条请求**

1. CLI 指向本地网关端点发请求(model=gpt-x,带会话 ID)。
2. 网关构造 RouteRequest;本地闸门检查池内账号配额 → 选中账号 A,构造 Route(owner_id 含工作区、ACL 指纹、permit)。
3. 按 Responses 协议带 A 的凭据转发 `chatgpt.com/backend-api/codex`;流式响应开始,permit 持有。
4. 流结束 permit 释放;会话续接状态记在 A 的凭据命名空间(continuity_account_id)。
5. 若 A 官方路由失败 → 同源本地回退(记录 fallback 注册 ID),CLI 无感。

**失败对照**:池中所有账号都忙 → CLI 收到 `429 account_busy`;若某账号是被本地配额闸门拒绝的,它的 ID **不会**出现在错误里——避免把内部池状态暴露给公共调用方。

---

## 2. 开发视角

**小结**:契约在 codex_native_api/contract.rs(字段级注释即规范);运行时三件——foundation 的 ProviderGatewayRuntime、gateway_runtime(1342 行,含 SSH)、native_transport;模型在 src-tauri/src/models/codex_local_access.rs(全路径见下表)。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 路由契约 | `src-tauri/src/modules/codex_native_api/contract.rs` · `struct RouteRequest` `+0`、`struct Route` `+0`、`struct ServiceError` `+0`、`enum WireApi` `+0`(203)、`enum TransportFailureKind` `+0`(231)、`struct EndpointOverride` `+0`(196) | 字段注释即规范 |
| 原生服务器 | `src-tauri/src/modules/codex_native_api/server.rs` · `Handle` `+0`(173)、`Options` `+0`(29) | 内部未逐行读 |
| 网关运行时 | `src-tauri/src/modules/codex_local_access_foundation.rs` · `ProviderGatewayRuntime` `+0`(704) | foundation 层 |
| 网关细节 | `src-tauri/src/modules/codex_local_access_gateway_runtime.rs`(1342 行) · `SshApiService` `+0`(1122)、`remote_account` `+0`(1130) | SSH 融合 |
| 原生传输 | `src-tauri/src/modules/codex_local_access_native_transport.rs` · `NativeTransportContext` `+0`(139)、`NativeTransportRecovery` `+0`(33)、`native_transport_fingerprint` `+0`(176)、`native_http_client` `+0`(233)、`native_codex_responses_alpn` `+0`(563) | 测试 688:代理快照不触网 |
| 数据模型 | `src-tauri/src/models/codex_local_access.rs` · `CodexLocalAccessScope` `+0`(56)、`default_access_scope_for_existing_config` `+0`(149)、`CodexLocalAccessModelRoute` `+0`(473)、`CodexLocalAccessProxyRoute` `+0`(1025) | |
| 代理联动 | `src-tauri/src/modules/codex_proxy_runtime.rs` · `notify_local_access_gateway_after_proxy_change` `+0`(137) | 21 篇 M6 下游 |
| SSH 服务 | `src-tauri/src/modules/ssh_server_api_service.rs` · `sync_server` `+0`(199)、`reconcile` `+0`(260);`src-tauri/src/modules/ssh_server.rs` · `sync_account_to_server` `+0`(579) | 远程进池 |
| 命令面 | `src-tauri/src/commands/codex_local_access_commands.rs`(`codex_local_access_refresh_model_data` `+0` 13 等) | 经 codex 门面 |
| 生命周期测试 | `codex_local_access_tests_service_transitions.rs` · `access_scope_rebinds_a_running_native_gateway_and_persists` `+0`(51) | 行为锚 |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 |
|---|---|---|---|---|
| L1 | CLI 请求 | — | `server.rs` 接收 | 构造 RouteRequest |
| L2 | 路由器 | — | `Route` 构造 | owner/continuity/ACL 指纹;permit 获取(失败 429) |
| L3 | 转发层 | — | `native_http_client` `+0` | 指纹缓存客户端;ALPN 按 Responses 协议;代理快照可录制 |
| L4 | 失败路径 | — | `ServiceError` 构造 | 本地举证字段;出界消毒 |
| L5 | 代理变更(21 篇 A6) | 异步 | `trigger_gateway_reload_in_background` | 「账号代理通道已重建」;拨号口不动 |
| L6 | 作用域设置 | — | scope rebind | 运行中重绑+持久化(测试 51) |

### 2.3 字段、转换、状态、持久化

| 数据 | 字段语义(摘) | 锚点 |
|---|---|---|
| RouteRequest | target_account_id=host-only;excluded=仅本次;auxiliary=保 ACL 的非 Responses 操作;capability_fallback_from=只取显式配置的备份 | `struct RouteRequest` `+0` |
| Route | transport_identity/ACL 指纹永不出上游;proxy_route=消毒诊断;permit 到流结束 | `struct Route` `+0` |
| ServiceError | transport_failure 本地举证;upstream_not_sent 严判;local_rejected_account_id 不出公共响应 | `struct ServiceError` `+0` |
| 状态 | scope 持久化;网关运行态内存 | `src-tauri/src/models/codex_local_access.rs` 与 foundation |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 字段级安全注释=合同** —— contract.rs 几乎每个字段一条「能做什么/不能做什么」。**为什么**:路由器是账号凭据的分配器,任何字段被误用都是越权面;注释让 code review 有逐条对照。**不这样会怎样**:新调用方把 `target_account_id` 当「偏好」传,公共请求拿到 host 范围账号。**影响面**:新增 RouteRequest 字段必须配注释+路由器实现+测试三方同步。

**M2 permit 覆盖流全程** —— 「Held until the request or stream actually ends」。**为什么**:流式响应的并发占用在流结束才释放;提前释放会让并发上限失真、账号过载。**影响面**:任何新增长连接路径(WebSocket endpoint)都必须接同一 permit 语义。

**M3 本地举证制错误分类** —— transport_failure/upstream_not_sent 的注释划清「本地证据」与「上游消息推断」。**为什么**:自动重试/降级决策要区分「没发出去(可安全重试)」与「发出去了(可能已计费)」;信上游消息会被伪造。**不这样会怎样**:把上游超时当「未发送」而重试,造成重复计费。**影响面**:重试策略与 22/20 篇错误分类共享该纪律。

**M4 出界消毒两处** —— response_error 出界消毒;local_rejected_account_id 不进公共响应;proxy_route 永不上转发。**为什么**:错误响应是公共面;池内部状态(哪个账号被本地拒绝)是敏感运营信息。**影响面**:新增错误字段默认按「不外泄」处理,显式放行才加。

**M5 拨号口稳定、策略后台换** —— 注释 136 直述。**为什么**:CLI 客户端握着端口;换代理若重监听,所有客户端断线。**影响面**:网关端口管理不得随代理变化;21 篇 M6 的收敛协议依赖此保证。

**M6 SSH 远程账号同池** —— gateway_runtime 内嵌 SshApiService/remote_account;sync_server/reconcile 在 ssh_server_api_service。**为什么**:远程开发场景(CLI 跑在服务器)也要用池;统一路由避免两套配额逻辑。**影响面**:SSH 断连时的账号健康判定;`api_service_ssh_catalog_path`(1166)与本地路径分流。

**M7 作用域重绑对运行中网关生效** —— 测试名即行为:「rebinds a **running** native gateway and persists」。**为什么**:改作用域重启网关会断 CLI;热重绑让设置变更无感。**失效条件**:生命周期操作互斥(测试 182:disable 在锁被占时会超时)——并发设置变更需容忍失败重试。**影响面**:设置页并发保存的 UX。

### 2.5 开发实现图

```mermaid
flowchart LR
    subgraph CLIENTS[调用方]
        CLI[官方 Codex CLI] --> GW
        SSHC[SSH 远程 CLI] --> GW
    end
    subgraph GW[本地网关]
        SRV[codex_native_api/server] --> ROUTER[路由器<br/>RouteRequest→Route]
        ROUTER --> GATE[本地配额闸门<br/>permit 信号量]
        GATE --> TR[native_transport<br/>指纹缓存/ALPN/代理快照]
    end
    TR --> UP[(上游: chatgpt backend / api.openai / xai)]
    GW --> MGR[foundation ProviderGatewayRuntime<br/>scope 持久化/热重绑]
    PROXY[代理引擎(21 篇)] -->|trigger_gateway_reload<br/>拨号口稳定| GW
    SSH[ssh_server 同步] --> MGR
    GW --> OBS[消毒错误/活动记录(21 篇 activity)]
```

- **前提**:网关运行;池内账号可路由。
- **分支**:闸门/回退/传输失败;本地/SSH。
- **终点**:响应或消毒错误;permit 全程。

### 2.6 结构地图与未覆盖清单

174 文件按前缀归簇(当日 `ls` 计数):`codex_local_access_*`(foundation/gateway_runtime/native_transport/native_routes/native_grok/anthropic_models/chatgpt_plan_binding…)、`codex_local_access_tests_*`(服务转换/侧车网关/配额摘要/接管维护)、`codex_native_api/`(contract/server/request_upload/anthropic_models/continuity_bridge)、`ssh_server*`、前端 `codexLocalAccess*`。

**本篇未覆盖**(按需增补的深潜清单):`codex_native_api/server.rs` 请求处理全链、`continuity_bridge/`(断流续接容量管理)、图片路由(`ImageRouteRequest/ImageRoute` 211-229)、`codex_local_access_foundation.rs` 700 行前后的运行时状态机、SIWC 授权流(official_authorization_revision 的签发面)、图片生成账号池(20 篇模型的消费细节)——以上 `[源码未确认]`,本篇只给锚点与语义注释。

---

## 3. 证据、缺口与源码索引

- **已回核**:`src-tauri/src/modules/codex_native_api/contract.rs` 全量字段注释(16-258);`codex_proxy_runtime.rs` 134-139、620-633;`src-tauri/src/modules/codex_native_api/tests.rs` 117-276(Route mock/permit/429);符号锚点全部 offset 实测。
- **`[推断]`**:「SSH 断连健康判定」由 remote_account 加载失败分支(403 websocket_control_denied)推断。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`src-tauri/src/modules/codex_native_api/contract.rs:25:RouteRequest;144:Route;203:WireApi;231:TransportFailureKind;238:ServiceError`;`src-tauri/src/modules/codex_proxy_runtime.rs:137:notify_local_access_gateway_after_proxy_change`;`src-tauri/src/models/codex_local_access.rs:56:CodexLocalAccessScope;473:CodexLocalAccessModelRoute;1025:CodexLocalAccessProxyRoute`;`src-tauri/src/modules/codex_local_access_native_transport.rs:139:NativeTransportContext;176:native_transport_fingerprint;233:native_http_client;563:native_codex_responses_alpn`;`src-tauri/src/modules/codex_local_access_gateway_runtime.rs:1122:SshApiService`。
- **关联**:21(代理引擎与联动)、20(配额数据)、27(client_proxy)、28(目录绑定)、23(SSH 服务端)。

# Codex 目录与绑定(资源深潜)

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:出口**资源目录**(subscription/manual/strategy 三类来源的存储、导入预览、刷新、自动刷新循环、删除影响预览)与**绑定快照**(Binding 编码/校验/摘要,统一代理与客户端代理共用的凭据载体);命令面 21 个 `codex_proxy_catalog_*`。**不覆盖**:订阅解析器逐行(节点/分组语法)、统一代理消费侧(21 篇 M7)、客户端代理消费侧(27 篇)、引擎隧道(21 篇)。

## 0. 结论速览

### 0.1 这项能力现在能做什么

「出口资源」分三类来源:**订阅链接**(自动刷新)、**手工节点**、**策略**(自建分组,成员上限 64)。导入先预览(原生 profile 直接识别),保存进加密存储;每个来源有单飞守卫、可取消的长操作;到期的订阅**自动刷新**,刷新成功后把引用它的统一代理与客户端代理**一并重同步**——「否则自动刷新后账号仍走旧节点」。账号/客户端绑定的是一份**编码快照**(Binding),出界前经图校验(拒绝环/孤儿/内建名遮蔽)。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 来源三类:`subscription` / `manual` / `strategy`(「与 subscription / manual 并列的第三类 catalog 来源」);策略成员上限 64 | `src-tauri/src/modules/codex_proxy_strategy.rs` · `Const:KIND` `+0`(13-15) |
| 2 | 存储是**加密 JSON**(codex-proxy-sources.json,kind 同名)+文件锁(`codex-proxy-sources.lock`,符号链接拒绝)+明文超限即拒(`CATALOG_LIMIT`) | `src-tauri/src/modules/codex_proxy_catalog.rs` · `mutate` `+0`(511-539) |
| 3 | 长操作有两层取消:Operation 状态机(JOBS 上限 64,commit 用 **CAS 0→2**,取消后提交失败 `CATALOG_CANCELLED`)+SourceGuard 来源级单飞 | 同文件 · `Operation::begin` `+0`(860-886)、`commit` `+0`(950-955)、`SourceGuard` `+0`(930-949) |
| 4 | 重排是**全量 ID 置换**语义:「防止过期 UI 丢掉新导入的来源或复活并发已删除的来源」——长度与成员都必须完全匹配 | 同文件 · `reorder` 注释(564-565) |
| 5 | 展示脱敏:自定义健康检查 URL 的 query **不进展示元数据**(「can contain a secret query」) | 同文件 · `public_latency_url` `+0`(230-238) |
| 6 | 策略来源改名与分组名同步:「分组 ID 由来源 ID 派生,改名不会让已有绑定失效」 | 同文件 · `rename` 注释(776) |
| 7 | 自动刷新是**独立维护**:有效期判定与旧版开关无关;刷新成功后**双 resync**(统一代理+客户端代理),后者失败仅告警 | 同文件 · `auto_refresh_loop` `+0`(2016-2044)、`due_sources` `+0`(2002,注释 2000-2001) |
| 8 | Binding 是编码快照:URL_SAFE_NO_PAD 前缀编码;校验拒绝**环/孤儿/内建名遮蔽**,selector 必须单成员且 default 吻合,urltest interval 限 30~86400 秒 | `codex_proxy_catalog_binding.rs` · `decode` `+0`(780-794)、`validate` `+0`(631-766)与测试(`rejects_injected_capabilities_cycles_and_orphan_nodes` `+0` 951) |

---

## 1. 生产视角

**小结**:用户视角是「导入订阅 → 看节点 → 绑定给账号/统一代理 → 订阅自动更新,绑定跟着走」。

### 1.1 参与者、真实入口与前置条件

| 上游能力 | 动作 | 用户可见承诺 |
|---|---|---|
| 资源页(CodexProxyResources) | 导入/预览/重命名/重排/删除来源 | 并发操作互斥(忙提示);删除前有影响预览 |
| 统一代理/客户端代理 | 引用来源生成绑定快照 | 来源自动刷新后引用同步更新 |
| 策略编辑器 | 自建分组(≤64 成员) | 改名不断绑定 |
| 延迟测试 | 测节点延迟 | 自定义测速 URL 不外泄到展示层 |

**前置条件**:存储可写(加密);订阅 URL 可达(导入/刷新时)。

### 1.2 生产主流程图(订阅自动刷新→引用同步)

```mermaid
flowchart TD
    T[后台循环: 每 60 秒] --> D{来源到期?<br/>订阅链接+间隔到/解析器升级}
    D -->|是| R[单飞守卫下刷新<br/>可取消 Operation]
    D -->|否| WAIT[继续等下一轮]
    R -->|成功| RS1[统一代理 resync<br/>引用同来源的快照更新]
    R -->|失败| KEEP[保留旧快照,下一轮再试]
    RS1 --> RS2[客户端代理 resync<br/>失败仅告警]
    RS2 --> OK[账号走新节点]
```

- **前提**:来源是订阅链接;自动循环已启动(应用启动 spawn)。
- **分支**:到期两条件;刷新成败;双 resync 各自结果。
- **终点**:引用方快照与来源目录一致。

### 1.3 输入、处理、输出与接收方

| 环节 | 输入 | 实际处理 | 输出与接收方 | 失败时 |
|---|---|---|---|---|
| 导入预览 | 订阅链接/粘贴文本 | native 识别或结构化解析 | 预览行(有效/无效/重复计数) | 「CATALOG_LIMIT」超限 |
| 保存来源 | 来源定义 | 文件锁+加密原子写 | 来源卡片 | 忙/超限错误码 |
| 刷新 | source_id | 单飞+取消状态机 | 新目录视图 | 取消→CATALOG_CANCELLED |
| 删除影响 | source_id | 只读汇总(账号/策略/统一代理) | 影响清单 | — |
| 绑定 | 选节点/分组 | 编码 Binding 快照 | 引用串(统一代理/客户端代理存) | 校验拒绝(INVALID) |

### 1.4 业务分支、异常表现、重复操作与边界

| 场景 | 用户看到 | 底层 |
|---|---|---|
| 两个窗口同时改同一来源 | 后者「忙」提示 | 文件锁/SourceGuard |
| 刷新中被取消 | 操作标记取消,提交被拒 | CAS commit |
| 订阅源升级了解析器 | 到期条件含 parser_version 落后 | 自动重解析 |
| 绑定的来源被删 | 引用方标 stale(21/27 篇) | 失效而非回退 |
| 删除来源 | 先看影响预览(涉及哪些账号/策略/统一代理) | dependencies 只读 |
| 自定义测速 URL 带密钥 | 展示层看不到 query | public_latency_url |

**边界与非目标**:目录不做节点级测速调度(引擎/观测层负责);Binding 不含凭据明文(节点凭据在引擎启动时才注入,21 篇 M1);策略成员上限 64 是硬约束。

### 1.5 一次真实操作示例

**主例:导入订阅 → 绑定统一代理 → 自动刷新后走新节点**

1. 用户粘贴订阅链接 → 预览显示解析出的节点/分组与有效性计数 → 保存。
2. 在「统一代理出口」面板选该来源某节点 → 启用(21 篇链 A)——Binding 快照含 source_id/item_id/selections。
3. 一天后订阅源更新了节点 → 自动循环判定到期 → 单飞刷新成功 → 目录 revision 更新。
4. 刷新成功回调统一代理 resync → 引用快照重新生成 → 未绑定账号的下一次连接走**新**节点;客户端代理 resync 同步(失败仅日志)。
5. 用户全程无感知,只有活动面板显示新出口。

**失败对照**:刷新时用户点了取消 → Operation 状态置 1 → 扫描/写回完成后的 `commit` CAS 失败 → `CATALOG_CANCELLED`,旧目录原样保留;已完成的下载不复活成半更新状态。

---

## 2. 开发视角

**小结**:单文件存储+三层并发控制(文件锁/Operation/SourceGuard)+一条自动维护循环;Binding 是「目录→消费方」的唯一载体。

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 目录存储与操作 | `src-tauri/src/modules/codex_proxy_catalog.rs` · `struct Store` `+0`(115)、`mutate` `+0`(511)、`reorder` `+0`(566)、`rename` `+0`(765)、`remove` `+0`(1557)、`dependencies` `+0`(1574)、`preview` `+0`(745)、`Operation` `+0`(855)、`SourceGuard` `+0`(930)、`auto_refresh_loop` `+0`(2016)、`due_sources` `+0`(2000)、`public_latency_url` `+0`(230) | 2000+ 行 |
| 策略来源 | `src-tauri/src/modules/codex_proxy_strategy.rs` · `Const:KIND` `+0`(13)、`Const:MAX_MEMBERS` `+0`(15)、`rename_group`(调用点 778)、`validate` `+0` | 第三类来源 |
| 绑定快照 | `src-tauri/src/modules/codex_proxy_catalog_binding.rs` · `decode` `+0`(780)、`validate` `+0`(631)、`summary` `+0`(804)、`belongs_to_source` `+0`(795)、`outbounds` `+0`(798)、`names` `+0`(801) | 消费方唯一入口 |
| 解析器 | `codex_proxy_subscription_parser.rs` · `ParsedCatalog` `+0`(27);native 子模块(`document`/`inspect_mode`/`valid_reference`,调用点 750/1131/634) | 内部未逐行读 |
| 命令面 | `src-tauri/src/commands/codex_proxy_catalog.rs`(21 命令,注册于 `src-tauri/src/lib.rs` 1309-1329) | 薄壳 |
| 消费方 | 21 篇(`snapshot_with_group` 调用点/`decode` 调用点)、27 篇(`resync_source`) | 交叉引用 |

### 2.2 真实调用链与关键源码锚点

| 步骤 | 调用方 | → | 被调用方 | 关键逻辑 |
|---|---|---|---|---|
| C1 | 导入命令 | 异步 | `preview` `+0` → `manual::prepare`/`native::document` | 结构化/原生两路 |
| C2 | 保存 | 异步 | `mutate` `+0` | 文件锁→改→上限检查→加密原子写 |
| C3 | 刷新 | 异步 | `Operation::begin` `+0`+`SourceGuard` `+0` | 双层并发;`cancellable` 包装工作 |
| C4 | 完成 | 同步 | `commit` `+0`(CAS) | 取消后提交失败 |
| C5 | 自动循环 | 异步 | `due_sources` `+0` → `refresh` → 双 `resync_source` | 60s tick;失败降级 |
| C6 | 统一代理 apply(21 篇 A3) | 异步 | `catalog::snapshot_with_group` → `binding::decode` | 快照生成+校验 |
| C7 | 引擎启动(21 篇 B6) | 同步 | `binding::outbounds`/`names` | 解码出节点结构喂引擎 |

### 2.3 字段、转换、状态、持久化

| 数据 | 结构 | 锚点 | 存储 |
|---|---|---|---|
| 来源 | `Source{id,kind,name,revision,catalog,parser_version,last_attempt_at,…}` | `struct Source` `+0`(41) | 加密 JSON(kind=`codex-proxy-sources`) |
| Binding | `{version(1\|2\|3), source_id, item_id, group_id, name, outbounds[], names, network}` | `decode` `+0` | 前缀编码串,存于引用方 |
| 操作状态 | JOBS: {state AtomicU8, created, active} | `Operation` `+0` | 内存 |
| 目录视图 | `CatalogView`(来源卡片+延迟+用法) | `view` `+0`(295) | 命令返回 |

### 2.4 核心机制与 why(每条含设计动机/失效条件/影响面)

**M1 三层并发控制各管一段** —— 文件锁管「落盘互斥」,Operation 管「长操作取消」,SourceGuard 管「同来源串行」。**为什么**:三者粒度不同——落盘是最小临界区、取消要贯穿整个下载/解析、单飞防同源重复刷新。**不这样会怎样**:要么取消不了(锁里轮询),要么同源并发刷新互相覆盖。**失效条件**:JOBS 满 64(极端并发)时报忙而非排队——显式拒绝优于隐形积压。**影响面**:新增长操作必须三件套齐配。

**M2 全量置换重排** —— 注释 564-565。**为什么**:前端持有的是旧视图;增量「移动 X 到第 N 位」语义在并发下会丢新来源或复活已删来源;全量置换+严格校验让 stale UI 必须先刷新。**影响面**:前端排序必须先拉最新列表。

**M3 Binding 是「值对象」而非「引用」** —— 快照编码进引用串;validate 在 decode 时全量执行。**为什么**:消费方(统一代理/客户端代理)只需持串即可复验;来源删除后旧快照能被显式判 stale(fail closed,27 篇 M3),而不是悬空引用。**不这样会怎样**:引用式设计会让「来源改了但引用还是旧的」不可判定。**影响面**:Binding 结构升级(version 3=native)靠版本分派;`belongs_to_source` 供删除影响预览反查。

**M4 校验拒绝图恶意结构** —— 环/孤儿/内建名遮蔽/注入 capabilities(测试名即清单);selector 单成员+default 吻合、urltest 30~86400s。**为什么**:Binding 会喂给 mihomo 引擎当配置;恶意构造的图可让流量绕过预期出口(内建名遮蔽=bypass)。**不这样会怎样**:一个恶意订阅源能劫持全部走该绑定的流量。**影响面**:新增节点类型必须进 validate 白名单并配测试;`blocking_leaves_are_revalidated_without_accepting_builtin_shadowing_or_bypass`(981)锁定 bypass 语义。

**M5 自动刷新后的双 resync 是一致性闭环** —— 注释 2031 直述后果(「账号仍走旧节点」)。**为什么**:Binding 是值对象,来源更新不会自动传导;resync 让引用方重生成快照。**失效条件**:client_proxy resync 失败仅告警(不阻塞统一代理)——两消费方独立降级。**影响面**:新增 Binding 消费方必须挂进该 resync 链。

**M6 展示层密钥卫生** —— public_latency_url 拒绝带 query 的 URL。**为什么**:测速 URL 常含 token;进展示元数据等于把密钥写进可导出的视图。**影响面**:任何新的展示字段都要过「是否含上游密钥」审查。

### 2.5 开发实现图

```mermaid
flowchart LR
    subgraph SRC[来源三类]
        SUB[subscription 订阅] --> STORE
        MAN[manual 手工] --> STORE
        STR[strategy 策略 ≤64] --> STORE
    end
    STORE[(codex-proxy-sources.json<br/>加密+文件锁)] --> OPS[Operation 取消/CAS commit<br/>SourceGuard 单飞]
    OPS --> LOOP[auto_refresh_loop 60s<br/>due_sources→refresh]
    LOOP -->|成功| RS[统一代理+客户端代理<br/>双 resync]
    STORE --> GEN[snapshot_with_group<br/>生成 Binding]
    GEN --> ENC[编码: PREFIX+base64url]
    ENC --> VAL[decode 时 validate:<br/>环/孤儿/内建名/区间]
    VAL --> CONS[消费方: 统一代理(21)/客户端代理(27)/引擎(21)]
```

- **前提**:存储可写;订阅可达(订阅类)。
- **分支**:三类来源;取消/完成;刷新成败。
- **终点**:消费方快照与目录一致;恶意结构进不来。

### 2.6 后续引用与修改联动清单

| 改动 | 必须同步检查 |
|---|---|
| `Source`/`Store` 结构 | 快照兼容(serde default);mutate 上限 |
| Binding version | validate 分派+消费方兼容(21/27 篇 decode 调用点) |
| 新来源 kind | strategy 样板(KIND/rename_group 同步/resync 挂链) |
| validate 规则 | 对应测试(rejects_*/blocking_leaves_*) |
| 自动刷新间隔 | due_sources 两条件;解析器升级通道 |

**本篇未覆盖**:`codex_proxy_subscription_parser.rs` 解析语法与 `codex_proxy_native_profile.rs` profile 目录(节点/规则级,`[源码未确认]`);`manual::prepare` 结构化预览细节;21 个命令逐个签名(13 篇式清单可按需生成)。

---

## 3. 证据、缺口与源码索引

- **已回核**:`src-tauri/src/modules/codex_proxy_catalog.rs` 36-39、230-238、477-560、564-615、745-787、855-955、1118-1136、1459-1574、1999-2044;`codex_proxy_catalog_binding.rs` 628-832 与测试名;`codex_proxy_strategy.rs` 10-16。
- **`[推断]`**:「Binding 不含凭据明文」由「快照只含节点结构、引擎启动才注入」(21 篇 M1)组合推断。
- **`[源码未确认]`**:见 2.6 未覆盖清单。
- **源码索引**:`src-tauri/src/modules/codex_proxy_catalog.rs:41:Source;115:Store;230:public_latency_url;511:mutate;566:reorder;745:preview;765:rename;855:Operation;930:SourceGuard;950:commit;1557:remove;1574:dependencies;2002:due_sources;2016:auto_refresh_loop`;`src-tauri/src/modules/codex_proxy_catalog_binding.rs:631:validate;780:decode;795:belongs_to_source;804:summary`;`src-tauri/src/modules/codex_proxy_strategy.rs:13:KIND`。
- **关联**:21(统一代理/引擎消费)、27(客户端代理消费)、13(存储纪律同源)。

# Zustand Store 体系

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:`src/stores/` 60 个 store(当日计数)的组织、`createProviderAccountStore` 泛型工厂、`agtools.*` 缓存键(67 处引用,带版本后缀)、序号防护与显示快照模式;单个复杂 store 的业务全集在 02/20 篇。**不覆盖**:service 层(42 篇)、组件层(43 篇)。

## 0. 结论速览

### 0.1 Store 体系的四条铁律

前端状态一致性靠四个机制:①**显示快照先行**——启动先渲染 localStorage 缓存,凭据相关动作等后端回来再解;②**序号防护**——列表请求带自增序号,旧响应到得晚直接丢弃;③**带版本的缓存键**——`agtools.*` 键名含 v1/v2 后缀,结构升级靠换键不靠迁移;④**泛型工厂**——provider 账号 store 由 `createProviderAccountStore` 生成,18 家 provider 不复制 store 代码。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 缓存是 **localStorage 直读**而非 zustand persist:`localStorage.getItem(CODEX_ACCOUNTS_CACHE_KEY)`(51/65)——`persist(` 全库仅 2 处 | `src/stores/useCodexAccountStore.ts` 51/65;当日 grep |
| 2 | `agtools.*` 键 67 处引用,**键名带版本**:accounts.cache.v1/claude.accounts.cache.v2——升级=换键,旧键自然废弃 | 当日 grep;键样例 12+ |
| 3 | 序号防护标准形:`const requestId = ++fetchCodexAccountsSeq;…if (requestId !== fetchCodexAccountsSeq) return;` | 同文件 237(+2 自增,+6 守卫,03 篇已核) |
| 4 | 显示快照模式:「Resolve credential-dependent actions after rendering a display-only startup snapshot」(80 行注释)——列表页首帧可用,凭据动作延后 | 同文件 80 行注释 |
| 5 | provider 工厂:`createProviderAccountStore` `+0`(77)——30 篇前端四件的基石 | `src/stores/createProviderAccountStore.ts` |
| 6 | 控制器轮询防护:generation 计数丢弃旧快照+800ms 活动轮询 | 21 篇 `useCodexProxyEngineController`(35/46/60) |
| 7 | 60 个 store 文件按域分:每 provider 账号/实例 store+全局配置 store | 当日 `ls src/stores/*.ts` 计数 |

---

## 1. 生产视角

**小结**:用户感知是「打开页面数据立即在(缓存)、稍后自动变准(后端)、并发操作互不覆盖(序号)」。

### 1.1 行为承诺

| 场景 | 用户看到 | 机制 |
|---|---|---|
| 冷启动打开账号页 | 上次的账号列表立即出现 | localStorage 显示快照 |
| 网络慢时快速切页 | 不出现「旧数据覆盖新页」 | 序号防护 |
| 升级后首次打开 | 新结构缓存,无迁移卡顿 | 版本化键名 |
| 18 家 provider 页面行为一致 | 一致 | 泛型工厂 |

### 1.2 数据流图

```mermaid
flowchart LR
    MOUNT[页面挂载] --> CACHE[读 agtools.* 缓存<br/>显示快照先行]
    CACHE --> SEQ[发起后端请求<br/>requestId=++seq]
    SEQ --> RESP{响应序号==当前?}
    RESP -->|是| SET[setState+写缓存<br/>键带版本]
    RESP -->|否| DROP[丢弃旧响应]
    SET --> UI[凭据动作解除限制]
```

- **前提**:键名匹配当前版本。
- **分支**:序号命中/丢弃。
- **终点**:缓存与后端最终一致。

### 1.3 一次真实操作示例

**主例:冷启动账号列表**

1. 页面挂载 → 读 `agtools.accounts.cache` 显示快照 → 列表立即渲染(含「凭据相关操作待解锁」态)。
2. `fetchAccounts` 发起请求,自增序号 N。
3. 响应返回且序号仍是 N → setState+写回缓存;若用户中途又触发了请求 N+1 → 本次响应被丢弃。
4. 凭据相关动作(切换/启动)解除限制。

**失败对照**:响应 1 慢于响应 2 到达 → 守卫 `requestId !== seq` 命中 → 响应 1 整包丢弃——列表永远显示「最新一次请求」的结果。

---

## 2. 开发视角

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 复杂 store 样板 | `src/stores/useCodexAccountStore.ts` · `fetchAccounts` `+0`(237) | 序号/缓存/合并三件套 |
| provider 工厂 | `src/stores/createProviderAccountStore.ts` · `createProviderAccountStore` `+0`(77) | 30 篇 |
| 控制器(非 store 的状态层) | `src/components/codex/useCodexProxyEngineController.ts`(21 篇) | generation+轮询 |
| 缓存键 | 各 store 顶部常量(`agtools.*`) | 版本后缀约定 |
| 全局配置 | useSideNavLayoutStore/useUiConfigStore(40 篇启动水合) | 偏好先行 |

### 2.2 核心机制与 why

**M1 版本化键名优于迁移** —— v1/v2 后缀。**为什么**:缓存是「可以丢」的数据,迁移逻辑(读旧→转换→写新)的价值低于换键的成本;旧键由下次 GC/用户清理。**不这样会怎样**:迁移 bug 会让坏缓存永久残留。**影响面**:结构升级=新键名+旧行为不读。

**M2 显示快照与「待解锁」态是 UX 合同** —— 80 行注释。**为什么**:账号数据涉及凭据有效性,首帧只能保证「显示」不能保证「可操作」;明示解锁边界避免用户点了没反应。**影响面**:新页面必须声明哪些动作依赖后端。

**M3 工厂消灭 18 份复制** —— createProviderAccountStore。**为什么**:provider store 的差异只在类型与键名;复制会让一次防护修复改 18 处。**影响面**:工厂签名变更=全 provider。

### 2.3 后续引用与修改联动清单

| 改动 | 同步检查 |
|---|---|
| 缓存键升级 | 新版本后缀;40 篇水合段 |
| 工厂签名 | 全 provider store |
| 序号模式 | 新列表 store 复制该形(2.2 M 样板) |

**本篇未覆盖**:60 个 store 逐一清单;persist( 的 2 处用途 `[源码未确认]`;跨 store 事件(emitAccountsChanged,03 篇已证)。

---

## 3. 证据、缺口与源码索引

- **已回核**:60/67/2 计数(当日);缓存读取行;序号样板(03 篇核过);工厂符号。
- **`[源码未确认]`**:见 2.3。
- **源码索引**:`src/stores/useCodexAccountStore.ts:51:缓存读;65:当前账号缓存读;80:显示快照注释;237:fetchAccounts`;`src/stores/createProviderAccountStore.ts:77:createProviderAccountStore`。
- **关联**:03(序号消费)、21(控制器)、30(工厂)、40(水合)、45(store 测试)。

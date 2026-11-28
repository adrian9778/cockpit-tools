# Zustand Store 体系(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:`src/stores/` 60 个 store 的组织、通用账号 store 工厂、缓存快照与序列计数防护、跨 store 同步事件;单个复杂 store(如 codex)的功能全集在 02/20 篇。

## 0. 结论速览

### 0.1 现在做什么

前端所有 provider 页面共享同一套状态模式:列表先渲染 localStorage 缓存快照,后台拉真实数据;每次拉取带自增序号,过期响应直接丢弃;账号/当前账号变化通过全局事件广播给所有页面。简单 provider 用一个工厂函数生成 store,复杂 provider(codex)用专属全量 store——但防护规则一致。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 60 个 store 文件;简单 provider 经 `createProviderAccountStore` 工厂创建,注入 `listAccounts`/`deleteAccounts`/`exportAccounts` 等 api | `src/stores/` 计数;`src/stores/createProviderAccountStore.ts` · `listAccounts` 接口声明(行 31) |
| 2 | 缓存键带 profile 后缀:`agtools.codex.accounts.cache${STORAGE_PROFILE_SUFFIX}`、`...current${SUFFIX}`(50 篇展开 profile) | `src/stores/useCodexAccountStore.ts` · 行 37-38 |
| 3 | 缓存读取做防御:非数组丢弃、无 id 项过滤、经 `toProviderAccountDisplayCache` 归一,并用 `replaceLegacyAccountDisplayCache` 就地迁移遗留格式;写失败静默忽略 | `src/stores/createProviderAccountStore.ts` · `loadCachedAccounts` `+0~+13`(行 95)、`persistAccountsCache` `+0~+6`(行 110) |
| 4 | 序列计数防护:工厂内 `fetchAccountsSeq`/`fetchCurrentAccountSeq`(行 92-93),codex store 同款 `fetchCodexAccountsSeq` | `createProviderAccountStore.ts` 行 92;`src/stores/useCodexAccountStore.ts` · `fetchAccounts +3` |
| 5 | 空响应守卫:工厂维护 `allowNextEmptyAccountList`/`allowNextEmptyCurrentAccountId` 开关,防止瞬时空响应清掉 UI | `createProviderAccountStore.ts` 行 90-91 |
| 6 | 当前账号 ID 持久化可配置:persist/hydrate 两个独立开关(有 currentAccountResolver 时默认不持久化),读回后经 `normalizeCurrentAccountId` 对账号列表校验 | 同文件 · 行 85-89、`normalizeCurrentAccountId` `+0`(行 148) |
| 7 | 统一视图映射:`mapper.getDisplayEmail`/`getUsage` 把各 provider 字段归一成 hourly/weekly 百分比(互相回退) | 同文件 · `mapAccountsForUnifiedView` `+0`(行 158) |
| 8 | 跨 store 同步事件:`accounts:changed`、`accounts:current-changed`、`platform:active-focus`,经 `emitAccountsChanged`/`emitCurrentAccountChanged` 发出 | `src/utils/accountSyncEvents.ts` · 行 7-10、89/93 |
| 9 | codex 专属 store 提供接管恢复:`restoreActiveTakeoverIfNeeded`(warn 级失败不阻塞) | `src/stores/useCodexAccountStore.ts` · `restoreActiveTakeoverIfNeeded` `+0`(行 280) |
| 10 | 权威快照语义:导入/授权返回的账号走 `applyAccountSnapshot`,先作废旧序号再合并,防旧回读覆盖 | `useCodexAccountStore.ts` · `applyAccountSnapshot` `+0`(行 288,含注释) |

## 1. 生产视角

- 打开任意 provider 页:列表**立即**有内容(缓存),随后被后台数据无声替换;网络失败时保留缓存不闪空。
- 同一账号在多个页(账号页/实例页/托盘/设置)状态一致:事件广播 + 各页订阅。
- 切换当前账号后,刷新页面仍是它(ID 持久化);账号被删除后残留 ID 会被 normalize 清掉。
- profile 隔离:开发/测试 profile(VITE_COCKPIT_TOOLS_PROFILE)的缓存不污染正式数据(50 篇)。

## 2. 开发视角

### 2.1 实现地图

| 职责 | 锚点 |
|---|---|
| 工厂 | `src/stores/createProviderAccountStore.ts` · options 接口行 31-40、内部状态行 85-93 |
| 缓存层 | 同文件 · `loadCachedAccounts` `+0`(行 95)、`persistAccountsCache` `+0`(行 110)、`toProviderAccountDisplayCache`/`replaceLegacyAccountDisplayCache`(调用点) |
| 当前账号 | 同文件 · `loadCurrentAccountId` `+0`(行 118)、`persistCurrentAccountId` `+0`(行 132)、`normalizeCurrentAccountId` `+0`(行 148) |
| 统一视图 | 同文件 · `mapAccountsForUnifiedView` `+0`(行 158) |
| codex 全量 store | `src/stores/useCodexAccountStore.ts` · 缓存键行 37-38、`fetchAccounts` `+0`(行 237)、`fetchCurrentAccount` `+0`(行 259)、`restoreActiveTakeoverIfNeeded` `+0`(行 280)、`applyAccountSnapshot` `+0`(行 288)、`deleteAccounts` `+0`(行 456)、JSON 导入调用点行 533 |
| 同步事件 | `src/utils/accountSyncEvents.ts` · 常量行 7-10、`emitAccountsChanged` `+0`(行 89)、`normalizeProviderPagePlatformId` `+0`(行 80) |
| 其他复杂 store | `useSideNavLayoutStore`、`useUiConfigStore`(main.tsx 引用,50 篇)等 60 个 |

### 2.2 真实数据流(自然语言)

以「打开 Windsurf 页」为例:页面挂载,工厂 store 先跑 `loadCachedAccounts`——从 localStorage 读 `agtools.windsurf.*` 键,JSON 解析失败或结构不对就返回空数组(缓存坏不影响渲染),读到旧格式缓存会顺手迁移成新显示格式并写回。接着发起真实拉取:序号 +1,`loading=true`;响应回来先验序号,期间用户切页/再触发导致序号变化的话,这份响应整体作废——这是防止「慢响应覆盖新状态」的唯一闸门。数据合法则写入 store、更新缓存、按需 hydrate 账号 profile;空列表在守卫开关不允许时被拒收(避免后端瞬时异常把用户列表清空)。当前账号同理:ID 读写独立键,读回后必须在账号列表里存在,否则置 null。任何变更(切号/导入/删除)都会 `emitAccountsChanged`,订阅方(App.tsx 行 3385 等)据此各自刷新——store 之间不直接互调,靠事件解耦。

### 2.3 开发实现图

```mermaid
flowchart TD
    PAGE[provider 页面挂载] --> CACHE[loadCachedAccounts<br/>防御解析+遗留迁移]
    CACHE --> UI[先渲染列表]
    PAGE --> FETCH[fetchAccounts<br/>seq+1]
    FETCH --> V{序号仍最新?}
    V -->|否| DROP[丢弃响应]
    V -->|是| E{空列表且守卫拒绝?}
    E -->|是| KEEP[保留现有状态]
    E -->|否| SET[写入 store+缓存]
    SET --> EMIT[emitAccountsChanged]
    EMIT --> SUBS[订阅页各自刷新]
    SNAP[导入/授权权威快照] --> INV[作废全部旧序号]
    INV --> MERGE[applyAccountSnapshot 合并]
    MERGE --> EMIT
```

### 2.4 必须保持的规则(AGENTS.md 与代码双重佐证)

| 规则 | 依据 |
|---|---|
| 新 provider 默认走工厂;只有确有复杂状态才写全量 store | 30 篇步骤 + 工厂接口 |
| 缓存写失败必须静默,不能打断 UI | `persistAccountsCache` 注释 |
| 序号防护不可删;权威快照必须先作废旧序号 | 两 store 实现与 02 篇规则表 |
| 空列表不可无条件接受 | `allowNextEmptyAccountList` 语义 |
| 缓存键必须带 profile 后缀 | 行 37-38 形态;50 篇 |

## 3. 证据、缺口与源码索引

- 已回核:工厂行 85-170;codex store 关键函数;同步事件文件公开面;缓存键字面值。
- `[源码未确认]`:`toProviderAccountDisplayCache`/`replaceLegacyAccountDisplayCache` 函数体;60 个 store 全量清单逐个用途。
- 源码索引:`src/stores/createProviderAccountStore.ts:31:listAccounts接口;92:fetchAccountsSeq;95:loadCachedAccounts;110:persistAccountsCache;148:normalizeCurrentAccountId;158:mapAccountsForUnifiedView`;`src/stores/useCodexAccountStore.ts:37:缓存键;237:fetchAccounts;280:restoreActiveTakeoverIfNeeded;288:applyAccountSnapshot;533:importCodexFromJson调用点`;`src/utils/accountSyncEvents.ts:7:事件常量;89:emitAccountsChanged`。
- 关联:02(场景)、20(codex store)、40(启动链)、42(service)、50(profile)。

# Service 层与 invoke 契约(前端侧)

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:`src/services/` 123 个文件、639 处 invoke 调用(当日计数)的组织模式、薄封装约定、错误码到 i18n 的映射位置;Rust 侧注册面在 14 篇。**不覆盖**:命令注册契约(14 篇 N1-N6)、store 消费(41 篇)。

## 0. 结论速览

### 0.1 Service 层是什么、不是什么

Service 层是**类型化的 invoke 薄壳**:每个命令一个导出函数,拼参数、声明返回类型、抛出后端字符串错误——**没有业务逻辑**(业务在 Rust 命令体与后端模块)。它存在的意义是给组件一个可 import、可 mock、可类型检查的边界;错误码到用户文案的映射发生在组件/hooks 层(engineInstallErrorKey 一类映射表),不在 service 内。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 规模:123 个 service 文件、639 处 invoke(当日 grep)——平均每文件 5 个封装 | 当日计数 |
| 2 | 薄封装样板:`importCodexFromJson(jsonContent): Promise<CodexAccount[]>` 一行 invoke+类型 | `src/services/codexService.ts` · `importCodexFromJson` `+0`(477) |
| 3 | 错误映射在消费层:`engineInstallErrorKey(caught)`(21 篇)、`proxyEnginePrerequisiteCode`(21 篇 Provider)——service 不做映射 | 21 篇 |
| 4 | 命名契约:文件按域分(codexService/codexProxyTargetService/…),函数名与命令一一对应 | 14 篇 N4 |
| 5 | 事件订阅**不在** service 层:事件走 `subscribeTauriEvent`(23 篇),service 只做请求-响应 | 23 篇 |

---

## 1. 使用指南(生产视角即「开发者如何用」)

### 1.1 新命令的前端三步

| 步骤 | 动作 | 锚 |
|---|---|---|
| 1 | 在对应域文件加薄封装(invoke+类型) | codexService 477 样板 |
| 2 | 组件调用 service 函数,catch 里映射错误码 | 21 篇映射表样板 |
| 3 | 需要推送的场景改走事件(43/23 篇) | — |

### 1.2 一次真实操作示例

**主例:导入账号的前端链(03 篇 A1 的 service 视角)**

```ts
export async function importCodexFromJson(jsonContent: string): Promise<CodexAccount[]> {
  return invoke('import_codex_from_json', { jsonContent });
}
```

- 组件 catch → `String(error)` 或映射键 → i18n;service 不吞错、不重试。
- **失败对照**:参数名拼错(camelCase 违例)→ Rust 收不到字段,反序列化错误——14 篇契约的 N3 步。

---

## 2. 开发视角

### 2.1 实现地图与机制

| 职责 | 说明 |
|---|---|
| 域文件 | 123 文件按 provider/域分组(当日计数) |
| 类型来源 | `src/types/` 共享类型+后端 serde camelCase 返回 |
| 错误流 | `Err(String)` 原样 reject(14 篇 M4);映射在组件层 |
| 反模式红线 | service 内不做业务/不持状态/不订阅事件(职责三分离) |

**M1 为什么薄壳值得 123 个文件** —— 类型检查与可 mock 是收益;坏处(文件多)用命名域化缓解。**影响面**:绕过 service 直接 invoke 的代码=破坏可 mock 边界。

### 2.2 后续引用与修改联动清单

| 改动 | 同步检查 |
|---|---|
| 新命令封装 | 14 篇 N1-N6 全链 |
| 返回类型变更 | types/ 与消费组件 |
| 错误码 | 映射表(组件层) |

**本篇未覆盖**:123 文件逐一清单(按需 grep);跨 service 组合模式 `[源码未确认]`。

---

## 3. 证据与索引

- **已回核**:123/639 计数;样板符号(14 篇核过)。
- **源码索引**:`src/services/codexService.ts:477:importCodexFromJson`;`src/services/codexProxyTargetService.ts:20:acceptCodexProxyTarget`(27 篇)。
- **关联**:14(契约)、41(store)、43(组件)、21(错误映射)。

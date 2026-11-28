# Service 层与 invoke 契约(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:`src/services/` 123 个文件(约 19856 行)的组织模式、invoke 包装约定、类型化返回、跨 service 组合;Rust 侧注册面在 14 篇。

## 0. 结论速览

| # | 结论 | 证据 |
|---|---|---|
| 1 | service 是**薄包装**:每个导出函数 ≈ 一条 `invoke('snake_case命令', {camelCase参数})` + 类型标注,不含业务逻辑 | `src/services/windsurfService.ts` 行 1-12(直接 import invoke 与类型) |
| 2 | 命名对齐:provider 专属命令归 `{provider}Service.ts`(如 `windsurf_oauth_login_start`),通用账号命令在 `accountService.ts` | `src/services/windsurfService.ts:75`;`src/services/accountService.ts:8-66` |
| 3 | 返回类型在 service 文件内或从 `types/` 导入,响应接口与 Rust 序列化结构对齐(camelCase) | `windsurfService.ts` · `interface WindsurfOAuthLoginStartResponse`(行 4-12) |
| 4 | codexService.ts 最大(74 处 invoke),覆盖配置/模型目录/实例/导入等面 | `src/services/codexService.ts` invoke 计数 |
| 5 | 复合操作在 service 层组合:如 `codexCapabilityFallbackService` 并行拉 state+accounts(`Promise.all`)、`accountTransferService` 把各 provider 导入导出函数编成注册表 | `src/services/codexCapabilityFallbackService.ts:6`;`src/services/accountTransferService.ts:56` |
| 6 | 数据迁移服务聚合各 provider 的导入导出:`dataTransferService.ts` 内 `codex: codexService.importCodexFromJson` 映射 | `src/services/dataTransferService.ts:342` |
| 7 | 错误处理:service 不吞错,Promise reject 上抛,由 store/组件兜底(store catch 后置 error 状态,41 篇) | 02 篇链路;41 篇 fetch catch |
| 8 | 前端运行时诊断独立成 util(`captureError`/`recordFrontendStage`/`markFrontendReady`),service 层不直接埋点 | `src/utils/errorReporter.ts` · 行 151-195 |

## 1. 生产视角

- 用户点任何按钮,前端都经 service 发一条命令给 Rust;service 层的质量表现为「按钮点了有反应且类型安全」。
- 新增功能的落地路径:Rust 命令(14 篇清单第 4 步)→ service 包装 → store/组件调用。

## 2. 开发视角

| 职责 | 锚点 |
|---|---|
| 标准 provider service | `src/services/windsurfService.ts`(OAuth 三段行 75-93、响应接口行 4-12) |
| 通用账号 service | `src/services/accountService.ts` · 行 8-66(list/add/oauth/quota 全套) |
| 最大 service | `src/services/codexService.ts` · 74 处 invoke;`importCodexFromJson` `+0`(行 477) |
| 组合型 | `src/services/codexCapabilityFallbackService.ts` · 行 6;`src/services/accountTransferService.ts` · 行 56 |
| 迁移聚合 | `src/services/dataTransferService.ts` · 行 342 |
| 测试 | service 同目录 `.test.ts`(如 `codexAccountProxyService.test.ts`),node:test runner(45 篇) |

- 数据流:组件/store → service 函数 → invoke → 14 篇命令层;返回经 serde camelCase 反序列化进类型。
- 修改联动:改 Rust 命令签名必须同步 service 参数对象与返回类型;命令改名必须全局搜 invoke 字符串。

## 3. 证据、缺口与源码索引

- 已回核:123 文件计数与总行数;windsurf/account/codex 三个样本 service;组合型与迁移聚合样本。
- `[源码未确认]`:123 个 service 逐个清单未展开;部分 service 是否有副作用封装(如事件发射)未逐一核。
- 源码索引:`src/services/windsurfService.ts:4:WindsurfOAuthLoginStartResponse;75:login_start`;`src/services/accountService.ts:8:list_accounts`;`src/services/codexService.ts:477:importCodexFromJson`;`src/services/dataTransferService.ts:342:codex映射`;`src/services/accountTransferService.ts:56:listAccounts注入`。
- 关联:14(命令层)、41(store)、40(启动)、45(测试)。

# 证据索引 — 41-45 前端系列(重写)
基准 adrian@b5024ba9;核实 2026-11-28;当日实测。

## 41 Store 体系
- src/stores/ 60 个 .ts 文件(当日 ls)
- agtools.* localStorage 缓存键: 67 处引用(当日 grep);样例: agtools.accounts.cache/current/store.v1、agtools.claude.accounts.cache.v2、agtools.codebuddy.current_account_id、agtools.antigravity_legacy.instances.cache、agtools.codebuddycn.*——**键名带版本后缀(v1/v2)**
- 缓存实现: localStorage 直读(useCodexAccountStore.ts 51/65: CODEX_ACCOUNTS_CACHE_KEY/CODEX_CURRENT_ACCOUNT_CACHE_KEY),非 zustand persist(persist( 仅 2 文件)
- 序号防护: fetchAccounts requestId=++fetchCodexAccountsSeq(237+2,守卫 +6)
- 显示快照: startup snapshot 先渲染缓存,凭据相关动作后取(AGENTS;80 行注释「Resolve credential-dependent actions after rendering a display-only startup snapshot」)
- 工厂: createProviderAccountStore.ts · createProviderAccountStore +0(77)
- 控制器轮询: useCodexProxyEngineController 800ms+generation 计数(21 篇)

## 42 Service 层
- src/services/ 123 个 .ts(当日);invoke 调用 639 处(当日 grep)
- 薄封装样板: codexService.ts importCodexFromJson(477,14 篇 N4)
- 事件订阅不在 service 层(23 篇 tauriEventListener)
- 错误映射: engineInstallErrorKey(21 篇)/proxyEnginePrerequisite(21 篇)

## 43 组件与页面
- 页面=状态切换(RENDERABLE_PAGE_VALUES 250,40 篇);components/codex/ 80+ proxy 组件(21 篇 ls)
- 每页 provider 对: XxxAccountsPage/XxxInstancesPage(AGENTS;30 篇前端四件)
- 模态框体系: confirmDialog/使用 useEscClose(23 篇 CodexSessionManager)
- 样式: 每组件/页面伴随 .css;tokens 在 styles/(AGENTS)

## 44 i18n
- 18 个 locale JSON(当日 ls);扁平点键(codex.proxy.* 实例见 21 篇)
- scripts/check_locales.cjs 强制键同步(CI;AGENTS);**本地运行 exit=1 因 node_modules 缺 typescript(locale_references.cjs require 失败)——环境未装依赖,非仓库问题 [待运行验证:装依赖后复跑]**
- useTranslation + 回退字面量: t('key','Fallback')(AGENTS;23 篇实例)
- CLI 共享 i18n 资源(15 篇 message())

## 45 测试体系
- Node 内置 test runner: scripts/run_ts_tests.cjs spawnSync tsx --test(43-44);npm test / npm test -- <path>
- harness: tests/helpers/reactHookHarness.ts loadHookModule(7)→vm.runInNewContext(54)+require 映射;codexServiceMemberDraftHarness.ts;codexNativeQuotaFixture.cjs
- store 测试: runInNewContext+createRequire+ts 转译(AGENTS;useCodexAccountStore.test.ts)
- timer: context.mock.timers(AGENTS)
- Rust 侧 .test.cjs 同跑(AGENTS;codex_proxy_engine_delay_tests 等非 .test.cjs 命名为 rust 测试)

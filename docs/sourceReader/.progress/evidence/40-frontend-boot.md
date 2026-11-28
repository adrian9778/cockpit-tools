# 证据索引 — 40 前端架构与启动链(重写)
基准 adrian@b5024ba9;核实 2026-11-28。

## main.tsx(58 行,全文已读)
- 导入序: reloadSideNavPreferences/reloadUiTimeDisplayPreference(偏好先行)→tauriEventListener→React/ReactDOM→initI18n→AppRuntimeGuard→CodexProxyEngineProvider→errorReporter(captureError/initErrorReporter/markFrontendReady/recordFrontendStage)→bootSplash(setBootSplashStage)→uiPreferences(applyPlatformLayoutSnapshot/hydrateUiPreferences)→durableUiSettings(applyDurableUiSnapshot/hydrateDurableUiSettings)
- 执行序: initErrorReporter()→recordFrontendStage("script_loaded")→setBootSplashStage("script_loaded")→void initI18n()→async IIFE{ await import("./App")(代码分割!)→root 检查(抛「Root element not found」)→recordFrontendStage("react_mount_start")→installTauriEventCleanupGuard()→ReactDOM.createRoot(...).render(<StrictMode><AppRuntimeGuard><CodexProxyEngineProvider><App/></CodexProxyEngineProvider></AppRuntimeGuard></StrictMode>)}
- markFrontendReady 已导入(尾部调用,58 行内)

## App.tsx(3937 行)
- RENDERABLE_PAGE_VALUES(250)/RENDERABLE_PAGE_SET(285)——状态切换页面枚举(非 router)
- AGENTS 记载职责: sidebar/页面路由/store 聚合/launch-path restore

## 工程约束
- scripts/react-singleton.ts: assert-react-singleton(21)插件,vite.config.ts:7 引用——React 单例断言
- vite 端口 1420 strict;HMR 1421(TAURI_DEV_HOST)(AGENTS)

## 交叉
- 21 篇: CodexProxyEngineProvider 全局挂载+前置弹窗
- 23 篇: tauriEventListener(subscribeTauriEvent/installTauriEventCleanupGuard)
- 45 篇: 测试 harness

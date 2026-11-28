# 证据索引 — 23 会话管理与 CLI 守护进程(重写)
基准 adrian@b5024ba9;核实 2026-11-28。

## 自动化服务器(GUI 侧,15 篇的服务器端)
- config.rs: ServerStatus 全字段{ws_port, version(app), pid, started_at, auth_token, automation_version}(53 起字段/getter);get_preferred_port(2820)=user config ws_port;get_actual_port(2826)=运行时状态;save_server_status(2833-2855)=**write_secret_string_atomic(0600)**+log「服务状态已保存: ws_port=…,pid=…」;init_server_status(2858-2877)=WS 启动后调用,automation_version=automation_protocol::VERSION
- handlers: src-tauri/src/modules/automation/{mod.rs 385 行,accounts.rs,quotas.rs}(内部未逐行读 [源码未确认])
- CLI 侧对应(15 篇): ServerStatus serde 只取三字段,多余字段忽略
- lib.rs 592-596 附近: codex_proxy_catalog auto_refresh_loop 与 desktop_router restore_on_startup 常驻 spawn(21 篇)

## CLI 守护进程 codex_cli_daemon.rs(827 行)
- 模块 docstring(1):「Notify users after profile changes and restart the shared CLI daemon on request.」——官方 Codex CLI app-server 守护进程是跨 profile 共享的;账号/档案变更后 GUI 通知并可按需重启
- CONTROL_SOCKET="app-server-control/app-server-control.sock"(13,codex_home 下);unix: UnixStream connect(36 起),「Long profile paths can point at a short runtime socket」路径过长时回退短运行时 socket
- RestartOutcome{Restarted, WorkspaceConfirmed, WorkspaceUnconfirmed}(32-38 camelCase);RESTART_UNCONFIRMED(22)/WORKSPACE_MISMATCH(24) 码;managed_daemon_is_idle(activity 模块,cfg unix)
- windows 分支 #[cfg(any(unix, windows))](8-11/17-30)
- 测试 CHILD_HOME=COCKPIT_TEST_EXITED_DAEMON_HOME(661)
- 前端: CodexCliDaemonNotice.tsx(27 组件/close/copy/restart/readNotice)——通知条

## 会话管理(前端 UI 面+后端指针)
- CodexSessionManager.tsx(234 起,1600+ 行):
  - 列表: listSessionsAcrossInstances({titleQuery}) 跨实例聚合;buildGroups 按 cwd 分组(84);buildDefaultExpandedGroups 空(110)
  - token 统计: getSessionTokenStatsAcrossInstances(sessionIds) 按组懒加载(629-671);版本号 tokenStatsVersionRef 防旧响应(642/647)
  - 回收站: listTrashedSessionsAcrossInstances/handleMoveToTrash/handleRestoreFromTrash(673-816)
  - 同步: syncThreadsAcrossInstances 需≥2 实例确认(877-908);handleSyncSelectedToInstance 按目标实例(910)
  - 导出/导入: previewSessionExport→saveFileDialog(zip)→确认导出(1237-1284);导入预览/选择(1434+)
  - 打开: openSessionLocation/openSessionRollout(1555-1583,定位/回放)
  - 修复: handleOpenRepair('visibility'|'history')(960)
  - loadSessions 单飞(loadSessionsPromiseRef,583-627)
- 后端: codex_session_visibility_projects.rs、codex_session_history_sanitize.rs(create:515)等(内部未逐行读 [源码未确认])
- main.rs cli_resume 分支(01 篇): Codex CLI resume 启动器

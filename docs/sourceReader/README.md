# Cockpit Tools 源码文档库

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(`adrian` 分支,工作区干净)。建库核实日期:2026-11-28。共 28 篇正文 + 本索引 + 规范篇;每篇头部自带基准行,刷新时逐篇更新。

## 这套库是什么

Cockpit Tools 是一个 Tauri v2 桌面应用,集中管理约 18 个 AI 编码工具的账号、配额与本地代理路由。本库按「生产视角 → 开发视角」双层组织:前三篇给全景与一条真实操作主线,其余按领域深潜(后端基础 / Codex 子系统 / Provider 体系 / 前端 / 横切)。新人建议按下方学习路径顺序读;改某块代码前先读对应篇的「修改联动清单」。

## 学习路径

```mermaid
flowchart TD
    A[00 规范篇<br/>记法与陷阱] --> B[01 系统骨架<br/>三crate+四启动路径]
    B --> C[02 一次真实操作<br/>导入Codex账号全路径]
    C --> D[03 主链路逐跳拆解]
    D --> E{想深入哪块?}
    E -->|数据底座| F[10 账号存储 → 11 加密 → 13 分组DB]
    E -->|Codex| G[20 账号配额 → 21 代理 → 22 唤醒 → 23 会话 → 24 注入 → 25 导入]
    E -->|多工具接入| H[30 三件套模式 → 31/32/33 实例 → 34 矩阵]
    E -->|前端| I[40 启动链 → 41 Store → 42 Service → 43 组件 → 44 i18n → 45 测试]
    E -->|运维| J[50 数据目录 → 51 构建 → 52 发布CI]
    F --> K[12 OAuth(被多处引用)]
    H --> K
    G --> L[14 命令层 / 15 CLI(契约)]
    I --> L
```

## 篇目导航

| 篇 | 一句话定位 | 层 |
|---|---|---|
| [00 文档规范](00-docs-style-guide.md) | 记法、结构、本仓库特有陷阱(include! 门面/#[path] 嵌套等) | 导航 |
| [01 系统骨架与生产总览](01-系统骨架与生产总览.md) | 三 crate + 前端 SPA;同二进制四条启动路径;~1000 命令注册面 | L1 |
| [02 一次真实操作](02-一次真实操作-从启动到账号就绪.md) | 启动→打开 Codex 页→JSON 导入→列表可见,逐步对照代码 | L2 |
| [03 主链路逐环节拆解](03-主链路逐环节拆解.md) | 同一操作的每一跳:对话框→controller→invoke→门面→落盘→事件 | L3 |
| [10 账号存储与身份模型](10-账号存储与身份模型.md) | 每账号一 JSON + 索引自修复 + 四级身份匹配 + 原子写/隔离 | L4 后端 |
| [11 加密与凭据安全](11-加密与凭据安全.md) | 整文件 AES-256-GCM 信封、密钥管理、.bak 加密、30 天轮换 | L4 后端 |
| [12 OAuth 接入模式](12-OAuth接入模式.md) | 统一 start/complete/cancel 三段式 + 本地回调服务器 + deep-link 变体 | L4 后端 |
| [13 数据库与账号分组](13-数据库与账号分组.md) | account_groups.sqlite schema、JSON→SQLite 后台迁移、13+ 库全景 | L4 后端 |
| [14 Tauri 命令层与 IPC 契约](14-Tauri命令层与IPC契约.md) | 1066 定义/~1000 注册、平铺 vs 嵌套、新增命令六步清单 | L4 后端 |
| [15 Cockpit CLI](15-Cockpit-CLI.md) | 直连三平台 + WebSocket 自动化协议(状态文件发现/版本校验) | L4 后端 |
| [20 Codex 账号体系与配额同步](20-Codex-账号体系与配额同步.md) | 23 分片门面、并发三重防护(变更锁/身份五字段/提交去重) | L4 Codex |
| [21 Codex 代理引擎与 Sidecar](21-Codex-代理引擎与Sidecar.md) | mihomo 租约隧道、stdin 密钥、离线/在线双供给、131 模块地图 | L4 Codex |
| [22 Codex 唤醒调度与配额刷新](22-Codex-唤醒调度与配额刷新.md) | 重置时刻规划(due/next)、窗口过滤、池模式、退避执行 | L4 Codex |
| [23 Codex 会话管理与 CLI 守护进程](23-Codex-会话管理与CLI守护进程.md) | 控制套接字重启三态、终端续跑接管、会话数据面地图 | L4 Codex |
| [24 Codex App 注入与运行时增强](24-Codex-App注入与运行时增强.md) | CDP 注入、版本化拆卸重建、SSH 远程、DeepSeek 专项 | L4 Codex |
| [25 Codex 账号导入与迁移](25-Codex-账号导入与迁移.md) | 四入口 + 批量会话制 + 本地自动导入 + 可携带元数据 | L4 Codex |
| [30 Provider 三件套模式](30-Provider-三件套模式.md) | Rust 三件 + 前端四件镜像、新增 provider 九步清单 | L4 Provider |
| [31 Windsurf Provider 实例](31-Windsurf-Provider-实例.md) | 6888 行四模块、用户数据目录发现、Firebase 认证 | L4 Provider |
| [32 Kiro Provider 实例](32-Kiro-Provider-实例.md) | AWS OIDC 设备授权、IDC token、本机凭据导入 | L4 Provider |
| [33 Claude Provider 实例](33-Claude-Provider-实例.md) | 9 分片门面、桌面认证双轨、CLI 同步、macOS 门控分片 | L4 Provider |
| [34 Provider 矩阵与差异一览](34-Provider-矩阵与差异一览.md) | 16 行三件套矩阵 + 特例群(桌面认证/客户端拉起/deep-link) | L4 Provider |
| [40 前端架构与启动链](40-前端架构与启动链.md) | 启动屏阶段、33 页状态切换路由、事件订阅、store 聚合 | L4 前端 |
| [41 Zustand Store 体系](41-Zustand-Store-体系.md) | 60 store、工厂注入、缓存快照+序列计数+空列表守卫 | L4 前端 |
| [42 Service 层与 invoke 契约](42-Service-层与invoke契约.md) | 123 个薄包装、类型对齐、组合型 service | L4 前端 |
| [43 组件与页面结构](43-组件与页面结构.md) | 77 组件/92 页面/hooks81/presentation 纯函数/Worker | L4 前端 |
| [44 i18n 体系](44-i18n体系.md) | 18 语言、en-US 基准、CI 三规则键检查 | L4 前端 |
| [45 前端测试体系](45-前端测试体系.md) | node:test 无框架、hooks VM 装置、Rust 侧 .test.cjs | L4 前端 |
| [50 配置、数据目录与 Profile](50-配置-数据目录与Profile.md) | 目录解析优先级、别名红线、config/server 文件、双轨 profile | L4 横切 |
| [51 构建开发环境与脚本](51-构建开发环境与脚本.md) | vite 1420/watch 忽略、React 单例、tauri-dev 包装、SDKROOT 纠正 | L4 横切 |
| [52 版本发布与 CI](52-版本发布与CI.md) | PR 矩阵、tag 触发 release、preflight 门禁、双 CHANGELOG | L4 横切 |

## 维护约定

- 刷新任何篇目:先跑 `python3 .progress/sr_tools.py verify <篇>` 定位失效引用 → 按第 2 节记法修正 → 回写 `.progress/tasks.json`。
- 新增能力:判断归属篇(30 篇步骤清单 / 34 篇矩阵 / 14 篇命令面),大能力新增篇目并更新本索引。
- 全库校验:`python3 .progress/sr_tools.py verify *.md`。

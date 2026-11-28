# Cockpit Tools 源码文档库

> 代码基准:`adrian@b5024ba9`(`adrian` 分支;被描述代码基准 `a243d941`,建库后无应用源码改动,工作区干净)。核实日期:2026-11-28(v2 八条门禁重写轮)。**32 篇正文 + 本索引 + 规范篇**;每篇头部自带基准行,刷新时逐篇更新。

## 这套库是什么

Cockpit Tools 是一个 Tauri v2 桌面应用,集中管理约 18 个 AI 编码工具的账号、配额与本地代理路由。本库按「生产视角 → 开发视角」双层组织:全景三篇给主线,其余按领域深潜(后端地基 / Codex 深水区 / Provider 体系 / 前端 / 工程)。新人按学习路径顺序读;改某块代码前先读对应篇的「修改联动清单」(2.x 节)。

## 学习路径

```mermaid
flowchart TD
    A[00 规范篇<br/>记法+八条门禁+陷阱] --> B[01 系统骨架<br/>三crate+四入口]
    B --> C[02 一次真实操作<br/>14 跳主线]
    C --> D[03 主链路逐跳拆解]
    D --> E{想深入哪块?}
    E -->|数据底座| F[10 账号存储 → 11 加密 → 13 分组DB]
    E -->|Codex 深水区| G[20 账号配额 → 21 代理引擎 → 22 唤醒 → 23 会话/守护 → 24 注入 → 25 导入迁移]
    G --> G2[26 本地访问网关 → 27 客户端代理 → 28 目录与绑定]
    E -->|多工具接入| H[30 三件套模式 → 31/32/33 实例 → 34 矩阵]
    E -->|前端| I[40 启动链 → 41 Store → 42 Service → 43 组件 → 44 i18n → 45 测试]
    E -->|工程| J[50 数据目录 → 51 构建 → 52 发布CI]
    F --> K[12 OAuth / 14 命令层 / 15 CLI]
    H --> K
    I --> K
```

## 篇目导航

| 篇 | 一句话定位 | 层 |
|---|---|---|
| [00 文档规范](00-docs-style-guide.md) | 记法、八条门禁、两大结构陷阱(include! 门面/#[path] 嵌套) | 导航 |
| [01 系统骨架与生产总览](01-系统骨架与生产总览.md) | 三 crate+同二进制四入口(main.rs 逐行)+模块地图 | L1 |
| [02 一次真实操作](02-一次真实操作-从启动到账号就绪.md) | 14 跳主线:启动→导入→代理就绪,每跳锚点+失败出口 | L2 |
| [03 主链路逐环节拆解](03-主链路逐环节拆解.md) | 六类输入形态判定链+三分型 upsert+后处理;双入口拆分 | L3 |
| [10 账号存储与身份模型](10-账号存储与身份模型.md) | 确定性 ID+四层身份匹配+四件套落盘+三重自愈 | L4 后端 |
| [11 加密与凭据安全](11-加密与凭据安全.md) | AES-256-GCM 信封、密钥管理、备份/隔离、30 天轮换、双档原子写 | L4 后端 |
| [12 OAuth 接入模式](12-OAuth接入模式.md) | 单槽回环服务器(双栈/state 三档/手动兜底)+Google client+invalid_grant 复核 | L4 后端 |
| [13 数据库与账号分组](13-数据库与账号分组.md) | 单 SQLite 多 scope、三代格式迁移、乐观并发、`group.rs` 命名陷阱 | L4 后端 |
| [14 Tauri 命令层与 IPC 契约](14-Tauri命令层与IPC契约.md) | 1046 命令/109 文件/门面注册;新增命令六步;事件全景 | L4 后端 |
| [15 Cockpit CLI](15-Cockpit-CLI.md) | 直连面+自动化面(WS 协议/双版本门/requestId 匹配) | L4 后端 |
| [20 Codex 账号体系与配额同步](20-Codex-账号体系与配额同步.md) | auth_mode 双态、本地错误不污染缓存、单飞+等待者合并、ceil 余量 | L4 Codex |
| [21 Codex 代理引擎与 Sidecar](21-Codex-代理引擎与Sidecar.md) | stdin 密钥/0700 目录/租约 Drop/先起新再换旧/安装管线 CAS/十个机制 why | L4 Codex |
| [22 Codex 唤醒调度与配额刷新](22-Codex-唤醒调度与配额刷新.md) | 五种调度、锁中毒恢复、双阈值自动切换、候选空不动 | L4 Codex |
| [23 Codex 会话管理与 CLI 守护进程](23-Codex-会话管理与CLI守护进程.md) | 跨实例会话管理、守护进程三态重启、状态文件 0600 | L4 Codex |
| [24 Codex App 注入与运行时增强](24-Codex-App注入与运行时增强.md) | auth.json 合并写/速度档三层键/CDP/投影三兄弟 | L4 Codex |
| [25 Codex 账号导入与迁移](25-Codex-账号导入与迁移.md) | 官方存储权威(七级优先)、批量导入可恢复快照 | L4 Codex |
| [26 本地访问网关](26-Codex-local_access-本地访问网关.md) | RouteRequest/Route/ServiceError 字段级安全契约、SSH 同池、拨号口稳定 | L4 Codex·新增 |
| [27 客户端代理](27-Codex-client_proxy-客户端代理.md) | API Key 客户端五档出口、合成身份红线、稳定端口 fail-closed | L4 Codex·新增 |
| [28 目录与绑定](28-Codex-目录与绑定-资源深潜.md) | 三类来源、取消 CAS、自动刷新双 resync、Binding 图校验 | L4 Codex·新增 |
| [30 Provider 三件套模式](30-Provider-三件套模式.md) | 共享泛型基建+闭包注入;core/GUI 双版分工;六步新增清单 | L4 Provider |
| [31 Windsurf Provider 实例](31-Windsurf-Provider-实例.md) | GitHub OAuth 五件+密码/本地收编双备选、Chromium 加密三平台 | L4 Provider |
| [32 Kiro Provider 实例](32-Kiro-Provider-实例.md) | IDC 设备授权流、core 重逻辑、运行时用量增强 | L4 Provider |
| [33 Claude Provider 实例](33-Claude-Provider-实例.md) | 双轨凭据、9 分片门面、桌面网关独立鉴权 | L4 Provider |
| [34 Provider 矩阵与差异一览](34-Provider-矩阵与差异一览.md) | 当日枚举存在性矩阵+三个差异轴 | L4 Provider |
| [40 前端架构与启动链](40-前端架构与启动链.md) | 两段式启动+三层包裹+状态切换页面模型 | L4 前端 |
| [41 Zustand Store 体系](41-Zustand-Store-体系.md) | 显示快照+序号防护+版本化缓存键+工厂 | L4 前端 |
| [42 Service 层与 invoke 契约](42-Service-层与invoke契约.md) | 123 文件/639 invoke 薄壳;错误映射在消费层 | L4 前端 |
| [43 组件与页面结构](43-组件与页面结构.md) | 业务下沉 hooks、provider 分域、弹窗形态 | L4 前端 |
| [44 i18n 体系](44-i18n体系.md) | 18 locale、CI 键同步、CLI 同资源 | L4 前端 |
| [45 前端测试体系](45-前端测试体系.md) | node:test+tsx、hooks VM 装置、mock.timers | L4 前端 |
| [50 配置、数据目录与 Profile](50-配置-数据目录与Profile.md) | 三级解析、双 profile、已证文件一览表 | L4 工程 |
| [51 构建开发环境与脚本](51-构建开发环境与脚本.md) | scripts 20 文件全景、包装脚本红线、npm scripts 全表 | L4 工程 |
| [52 版本发布与 CI](52-版本发布与CI.md) | 五 workflow、preflight 五段、双 CHANGELOG | L4 工程 |

## 维护约定

- 刷新任何篇目:先 `python3 .progress/sr_tools.py verify <篇>` 定位失效引用 → 按 [00 篇](00-docs-style-guide.md) 记法修正(全路径/运行期文件不带反引号) → 符号级抽查用 `offset` → 回写 `.progress/tasks.json`。
- 新增能力:判断归属(30 篇六步 / 34 篇矩阵 / 14 篇 N1-N6);大能力建深潜篇并更新本索引+tasks.json。
- 全库校验:`python3 .progress/sr_tools.py verify *.md`(v2 轮终态:全库 0 失效)。
- 八条门禁是成稿判据(00 篇第 3 节);修订旧篇同样适用。

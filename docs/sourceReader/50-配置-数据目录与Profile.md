# 配置、数据目录与 Profile

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:数据目录解析链(环境变量→用户偏好→默认)、dev/prod 双 profile、目录内**全部已证文件**的一览表;各业务文件语义指向对应篇。**不覆盖**:UserConfig 各配置项(逐项见能力篇)、备份迁移(`backup-directory-migration-progress` 事件,14 篇)。

## 0. 结论速览

### 0.1 数据目录的解析优先级

`resolve_data_dir`(`crates/cockpit-core/src/modules/data_paths.rs` `+0` 100)按序:①环境变量 `COCKPIT_TOOLS_DATA_DIR`(显式覆盖,实例启动器/CLI 分支用它)→②用户偏好文件(可在设置里改,按 home+profile 分存)→③默认位置。**profile 双轨**:`is_dev_profile`(23)区分 dev/prod——dev 跑测试不会污染真实数据;前端缓存键(41 篇 agtools.*)与 Rust 目录同受 profile 影响。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | 环境变量优先:`environment_data_dir` 读 `COCKPIT_TOOLS_DATA_DIR` | `data_paths.rs` · `environment_data_dir` `+0`(29-30) |
| 2 | 用户偏好可持久:`read/save_data_dir_preference`(59/73),偏好路径本身含 `is_dev_profile()` 维度 | 同文件 59-91 |
| 3 | 自定义目录:`active_custom_data_dir`(93)——用户显式选择过的目录 | 同文件 |
| 4 | profile 影响 Rust 目录与前端键双端(AGENTS:`VITE_COCKPIT_TOOLS_PROFILE` 选非 prod 后缀) | AGENTS;`is_dev_profile` `+0`(23) |
| 5 | 目录内文件全部有主(见 1.2 一览表)——「未知文件」不应存在,新增文件须登记 | 各篇证据汇总 |

---

## 1. 生产视角

### 1.1 目录文件一览(全部已证,谁写谁读)

| 文件/目录 | 写入方(篇) | 读取方 |
|---|---|---|
| `accounts/{id}.json`+索引+active 指针 | 各 provider upsert(10) | 列表/启动/CLI |
| `secure-account-storage.key`(+legacy `account-token.key`) | 首次建号生成(11) | 一切密文读 |
| `account_groups.sqlite` | 分组保存(13) | 分组面板 |
| codex-unified-proxy.json(21 篇) | 统一代理 enable(21) | 出口解析 |
| codex-proxy-sources.json(+.lock)(28 篇) | 目录操作(28) | 资源页/刷新循环 |
| codex-client-proxies.json(27 篇) | 客户端代理保存(27) | 启动注入 |
| proxy-engine/release-*/ 目录+active.json(21 篇) | 安装器(21) | 引擎路径解析 |
| 服务状态文件 | WS 启动(23) | cockpit-cli |
| 批量导入会话目录 | 批量导入(25) | 恢复 |
| 用户配置(config) | 设置项 | 全栈 |

### 1.2 生产流程图(目录解析)

```mermaid
flowchart LR
    START[需要数据目录] --> E{COCKPIT_TOOLS_DATA_DIR?}
    E -->|是| USE1[用环境变量目录]
    E -->|否| P{有用户偏好?}
    P -->|是| USE2[用偏好目录]
    P -->|否| DEF[默认目录<br/>按 dev/prod profile]
    USE1 & USE2 & DEF --> CREATE[不存在则创建(10 篇 get_data_dir)]
```

- **前提**:目标位置可写。
- **分支**:三级优先;双 profile。
- **终点**:全栈共享同一目录实例。

### 1.3 一次真实操作示例

**主例:用环境变量做隔离测试**

1. `COCKPIT_TOOLS_DATA_DIR=/tmp/cockpit-test` 启动应用 → 全部文件落在 /tmp,真实数据零接触。
2. 账号/分组/代理配置从零开始(无缓存可读)。
3. 测试完删 /tmp 目录即清理——10 篇「目录不存在则创建」保证可重建。

**失败对照**:偏好文件损坏 → `read_data_dir_preference` 失败回默认目录;用户自定义目录被外接盘拔走 → 读写报 IO 错,不静默换目录。

---

## 2. 开发视角

### 2.1 实现地图与机制

| 职责 | 锚点 |
|---|---|
| 解析链 | `data_paths.rs` · `resolve_data_dir` `+0`(100)、`environment_data_dir` `+0`(29)、`read/save_data_dir_preference` `+0`(59/73)、`active_custom_data_dir` `+0`(93)、`is_dev_profile` `+0`(23) |
| 前端键 | 41 篇 agtools.*(profile 后缀) |
| 常驻文件语义 | 一览表各行指向篇目 |

**M1 profile 双端一致是测试隔离的根** —— Rust 目录与前端缓存键同受 profile。**不这样会怎样**:dev 前端读 prod 缓存,测试污染真实显示。**影响面**:新增缓存键/文件必须带 profile 维度。

### 2.2 后续引用与修改联动清单

| 改动 | 同步检查 |
|---|---|
| 新文件 | 登记进 1.2 表+对应篇 |
| 解析优先级 | 三级顺序;实例启动器(CODEX_HOME 分支,23 篇) |
| profile 键 | 前后端两端 |

**本篇未覆盖**:UserConfig 字段全集(`src-tauri/src/modules/config.rs` 58 起,逐项属能力篇);备份迁移机制 `[源码未确认]`。

---

## 3. 证据与索引

- **已回核**:data_paths 六符号;文件一览全部有篇目证据;npm/scripts 当日枚举。
- **源码索引**:`crates/cockpit-core/src/modules/data_paths.rs:23:is_dev_profile;29:environment_data_dir;59:read_data_dir_preference;73:save_data_dir_preference;93:active_custom_data_dir;100:resolve_data_dir`。
- **关联**:10(目录创建)、11(密钥文件)、13/21/23/25/27/28(各文件)、41(前端键)、51(脚本)。

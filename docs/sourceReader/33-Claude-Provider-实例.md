# Claude Provider 实例

> 代码基准:`adrian@b5024ba9`(HEAD,即文档库提交;被描述代码与建库基准 `a243d941` 一致,之后无应用源码改动;工作区干净)。核实日期:2026-11-28。范围:Claude 三件套的差异面——**API Key 供应商配置 + OAuth provider 双轨**、桌面 App 网关(26 篇关联)、9 分片门面;模式共性在 30 篇。**不覆盖**:桌面网关转发循环(26 篇已给 `handle_request` 锚)、加密轮换(11 篇)。

## 0. 结论速览

### 0.1 Claude 接入的独特之处

Claude 是「**双轨凭据+网关托管**」的样板:API Key 账号带完整供应商配置(base_url/model catalog/extra env,`ClaudeApiKeyProviderConfig`),OAuth 账号另有 provider 注册面;桌面 App 流量经**本地网关**(`claude_desktop_gateway`,26 篇已证 401 鉴权/模型列表/转发)。账号文件经 9 分片门面组织,GUI 侧 30 天密钥轮换(11 篇)在 Claude 存储上最先落地。

### 0.2 关键结论

| # | 结论 | 证据 |
|---|---|---|
| 1 | API Key 供应商配置是**结构化对象**:`ClaudeApiKeyProviderConfig`——桌面网关配置的 update/save/import 三命令共用 | `src-tauri/src/modules/claude_account_oauth_provider.rs` · `ClaudeApiKeyProviderConfig` `+0`(14);调用关系图 |
| 2 | `import_api_key` 是完整规范化管线:normalize_claude_api_key→model_catalog→account_id→provider base_url→extra env→官方 base_url 识别 | 同文件 import_api_key 调用面 |
| 3 | 账号文件经 **9 分片门面**(claude_account.rs include!)——00 篇结构陷阱表 | `src-tauri/src/modules/claude_account.rs` |
| 4 | 桌面网关有独立鉴权:本地 api_key 校验 401(`/v1/models` 列表从 desktop_models 生成,支持 1m 上下文标记) | `claude_desktop_gateway.rs` · `handle_request` `+0`(315-384,26 篇引用) |
| 5 | 命令族 claude:: 30(14 篇;注册于 `src-tauri/src/lib.rs`)——三家中最多,含桌面网关管理 | 注册面见 14 篇命令族计数 |
| 6 | GUI 密钥 30 天轮换的实战场:GUI `secure_account_storage`(11 篇 M5)最先服务 Claude 账号面 | 双 secure_account_storage 职责(00 篇表) |

---

## 1. 生产视角

### 1.1 双轨场景

| 场景 | 路径 | 用户可见 |
|---|---|---|
| API Key 接入 | import_api_key 规范化管线 | 账号带供应商配置(model catalog/extra env) |
| OAuth 接入 | provider 注册面 | 官方登录凭据 |
| 桌面 App 使用 | 本地网关(独立 api_key 鉴权) | Claude App 指向本地端点即用 |
| 多账号切换 | 9 分片账号面+网关配置切换 | App 凭据/网关同步换 |

### 1.2 生产流程图(桌面 App 经网关)

```mermaid
flowchart TD
    APP[Claude 桌面 App] -->|本地端点| GW[claude_desktop_gateway<br/>本地 api_key 鉴权]
    GW -->|401| REJ[密钥不符拒绝]
    GW -->|GET /v1/models| MODELS[desktop_models 列表<br/>supports1m 标记]
    GW -->|业务请求| FWD[map_request_body→转发上游]
    FWD --> OK[响应回 App]
```

- **前提**:网关运行;App 配置了本地 api_key。
- **分支**:鉴权/模型列表/转发。
- **终点**:App 无感使用 Cockpit 管理的凭据。

### 1.3 一次真实操作示例

**主例:API Key 账号导入并接桌面网关**

1. 用户粘贴 Anthropic API Key → `import_api_key` 管线:key 规范化→模型目录→账号 ID→base_url(官方识别)→extra env。
2. 入库(9 分片门面背后的加密管线);GUI 轮换窗口开始计时。
3. 桌面网关按 `ClaudeApiKeyProviderConfig` 保存配置(update/save_desktop_gateway)。
4. Claude App 指向本地端点 → `/v1/models` 返回 desktop_models;业务请求鉴权后转发。
5. 用户在 App 内正常对话;Cockpit 侧用量可见。

**失败对照**:App 用错本地密钥 → 网关 401「Unauthorized」——与上游凭据无关,提示检查本地密钥即可。

---

## 2. 开发视角

### 2.1 实现地图

| 职责 | 文件 · 符号 | 说明 |
|---|---|---|
| 供应商配置 | `src-tauri/src/modules/claude_account_oauth_provider.rs`(1037 行) · `ClaudeApiKeyProviderConfig` `+0`(14) | 桌面网关配置载体 |
| 账号门面 | `src-tauri/src/modules/claude_account.rs`(9 分片 include!,00 篇表) | 分片间共享作用域 |
| 桌面网关 | `src-tauri/src/modules/claude_desktop_gateway.rs` · `handle_request` `+0`(315)、`GatewayRuntime` `+0`(39,26 篇引用)、`generate_local_api_key`(210) | 独立鉴权域 |
| 轮换 | GUI secure_account_storage.rs(11 篇,全路径见该篇索引) | 30 天窗口 |
| 命令族 | claude:: 30(14 篇) | 含网关管理四命令(update/save/import_desktop_gateway) |

### 2.2 核心机制与 why(差异点)

**M1 API Key 账号自带「供应商配置」而非裸 key** —— ClaudeApiKeyProviderConfig 承载 base_url/catalog/env。**为什么**:Claude 生态第三方中转普遍;中转的模型目录与官方不同,配置必须随账号走。**影响面**:导入管线的规范化字段集即兼容面。

**M2 桌面网关独立鉴权域** —— 本地 api_key 与上游凭据分离(generate_local_api_key)。**为什么**:App 只认得「一个本地密钥」;上游凭据轮换不要求 App 重配。**影响面**:本地密钥泄露面=本机;26 篇同款纪律。

### 2.3 后续引用与修改联动清单

| 改动 | 同步检查 |
|---|---|
| ProviderConfig 字段 | import 管线+网关消费+34 篇矩阵 |
| 门面分片 | 00 篇陷阱表;include 顺序 |
| 网关鉴权 | generate_local_api_key 生命周期 |

**本篇未覆盖**:桌面网关转发/映射函数体(`map_request_body`/`forward_request`,26 篇锚点已给 `[源码未确认]`);OAuth provider 注册流程细节;9 分片各自职责表。

---

## 3. 证据、缺口与源码索引

- **已回核**:provider 配置符号与调用面;网关 handle_request 段(26 篇已核);门面分片数(00 篇)。
- **`[源码未确认]`**:见 2.3。
- **源码索引**:`src-tauri/src/modules/claude_account_oauth_provider.rs:14:ClaudeApiKeyProviderConfig`;`src-tauri/src/modules/claude_desktop_gateway.rs:39:GatewayRuntime;210:generate_local_api_key;315:handle_request`;`src-tauri/src/modules/claude_account.rs`(9 分片门面)。
- **关联**:30(模式)、26(网关同构)、11(轮换)、34(矩阵)。

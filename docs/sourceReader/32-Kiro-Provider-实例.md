# Kiro Provider 实例(第四层)

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:Kiro 三件套 + IDC token + 凭据导入的模块组织与关键锚点;通用 OAuth/存储机制在 10/12 篇。

## 0. 结论速览

| # | 结论 | 证据 |
|---|---|---|
| 1 | 五个模块共 6942 行:account(1465)、instance(1815)、oauth(3333)、idc_token(93)、import_credentials(236) | 文件计数 |
| 2 | 账号 API 与 Windsurf 完全同构(索引路径/load/touch/list/checked/upsert(KiroOAuthCompletePayload)/单全量刷新/删除) | `src-tauri/src/modules/kiro_account.rs` · 行 80/111/163/499/508/556/730/756/804/818 |
| 3 | 登录走 **AWS OIDC 设备授权**:`https://oidc.{region}.amazonaws.com/device_authorization`(region 占位);grant 类型含 device_code + refresh_token | `src-tauri/src/modules/kiro_oauth.rs` · `KIRO_AWS_OIDC_DEVICE_AUTH_ENDPOINT_FMT` `+0`(行 34);`src-tauri/src/modules/kiro_oauth.rs` 行 2474 的 grantTypes |
| 4 | IDC token 独立小模块:AWS IDC 的 Grant/TokenRequest/request,专项测试断言「设备授权与刷新都按 AWS JSON 请求格式」 | `src-tauri/src/modules/kiro_idc_token.rs` · `struct Grant` `+0`(行 6)、`struct TokenRequest` `+0`(行 21)、`request` `+0`(行 28)、`device_authorization_uses_aws_json_request` `+0`(行 39)、`refresh_uses_aws_json_without_device_code_or_scope` `+0`(行 66) |
| 5 | 支持从本机 Kiro IDE 凭据导入:`build_payload_from_local_files`;凭据模块含 Microsoft token 端点与注册 start_url 提取 | 同文件 · `build_payload_from_local_files` `+0`(行 1617);`src-tauri/src/modules/kiro_import_credentials.rs` · `microsoft_token_endpoint` `+0`(行 200)、`start_url_from_registration` `+0`(行 187) |
| 6 | 运行时用量 enrich:payload 可带运行时用量数据 enrich 后入库;账号级 token 刷新复用 payload 刷新 | `src-tauri/src/modules/kiro_oauth.rs` · `enrich_payload_with_runtime_usage` `+0`(行 2039)、`refresh_payload_for_account` `+0`(行 2338) |
| 7 | 前端镜像完整:`useKiroAccountStore`/`useKiroInstanceStore`/`KiroAccountsPage`/`KiroInstancesPage` | `src/stores/`、`src/pages/` 清单 |
| 8 | 设备授权测试单独成文件:`src-tauri/src/modules/kiro_oauth_device_tests.rs` 经 `#[path]` 挂载(cfg 门控) | `src-tauri/src/modules/kiro_oauth.rs` · 行 23-24 |

## 1. 生产视角

- 用户在 Kiro 页登录:应用发起 AWS OIDC 设备授权(用户在浏览器输入设备码确认)→ 账号入库;也可从本机已装 Kiro IDE 的凭据直接导入。
- 用量信息在导入/刷新时 enrich 进账号;token 失效可单刷/全刷。
- 实例页配置 Kiro 用户目录与启动参数(与 Windsurf 同模式)。

### 1.1 生产流程图(设备授权)

```mermaid
sequenceDiagram
    participant U as 用户
    participant FE as Kiro 页
    participant BE as kiro_oauth.rs
    participant AWS as AWS OIDC(region 端点)
    U->>FE: 点登录
    FE->>BE: kiro_oauth_login_start
    BE->>AWS: device_authorization(设备码请求)
    AWS-->>U: 浏览器输入设备码确认
    AWS-->>BE: device_code 换 token(grantTypes: device_code+refresh_token)
    BE->>BE: (可选)enrich 运行时用量
    BE-->>FE: KiroOAuthCompletePayload
    FE->>U: 账号入库可见
```

- 前提:region 正确;用户完成浏览器确认。
- 分支:本机凭据导入(build_payload_from_local_files)绕过设备授权。
- 终点:payload 经 upsert_account 落盘(与 Windsurf 同构)。

## 2. 开发视角

| 职责 | 锚点 |
|---|---|
| 设备授权端点 | `src-tauri/src/modules/kiro_oauth.rs` · 行 34-35(region 模板字符串) |
| 设备码结构 | `src-tauri/src/modules/kiro_oauth.rs` · 行 70/92(两个含 `device_code` 字段的结构) |
| 本地凭据导入 | `src-tauri/src/modules/kiro_oauth.rs` · `build_payload_from_local_files` `+0`(行 1617);`src-tauri/src/modules/kiro_import_credentials.rs` 全 outline |
| IDC token | `src-tauri/src/modules/kiro_idc_token.rs` 全 outline(93 行,已整读范围) |
| 账号持久化 | `src-tauri/src/modules/kiro_account.rs` · 行 80-818(与 Windsurf 同构,10 篇通用存储) |
| 实例 | `src-tauri/src/modules/kiro_instance.rs`(1815 行,内部未读 `[源码未确认]`) |
| 测试 | `kiro_oauth_device_tests.rs`(`#[path]` 挂载,行 23-24) |

- 数据流:设备授权 → KiroOAuthCompletePayload →(可选 enrich)→ `upsert_account` → 通用加密存储。

### 2.1 开发实现图

```mermaid
flowchart TD
    FE[useKiroAccountStore] --> CMD[commands kiro_oauth_login_*]
    CMD --> KO[kiro_oauth.rs:3333<br/>AWS OIDC 设备授权]
    KO --> IDC[kiro_idc_token.rs<br/>Grant/TokenRequest]
    KO --> LOCAL[build_payload_from_local_files<br/>本机凭据导入]
    IC[kiro_import_credentials.rs<br/>microsoft_token_endpoint/<br/>start_url_from_registration] --> LOCAL
    KO --> ENR[enrich_payload_with_runtime_usage:2039]
    ENR --> UP[kiro_account.rs:556 upsert_account]
    UP --> CORE[cockpit-core 通用存储]
    KO --> REF[refresh_payload_for_account:2338<br/>→ refresh_account_token:730]
```

- 前提:idc_token 与设备测试断言同一 AWS JSON 请求格式。
- 分支:设备授权 vs 本地凭据导入。
- 终点:入库走 10 篇四级匹配与加密写。
- 修改联动:改 AWS OIDC 端点/region 需同步 idc_token 与设备测试断言。

## 3. 证据、缺口与源码索引

- 已回核:五模块行数;账号 API 行号面;设备授权端点与 grantTypes;idc_token 与 import_credentials outline。
- `[源码未确认]`:oauth 函数体(3333 行仅锚点);instance 内部;region 取值来源。
- 源码索引:`src-tauri/src/modules/kiro_oauth.rs:34:KIRO_AWS_OIDC_DEVICE_AUTH_ENDPOINT_FMT;1617:build_payload_from_local_files;2039:enrich_payload_with_runtime_usage;2338:refresh_payload_for_account`;`src-tauri/src/modules/kiro_idc_token.rs:6:Grant;28:request;39:device_authorization_uses_aws_json_request`;`src-tauri/src/modules/kiro_account.rs:556:upsert_account;756:refresh_all_tokens`;`src-tauri/src/modules/kiro_import_credentials.rs:187:start_url_from_registration;200:microsoft_token_endpoint`。
- 关联:12(OAuth)、30(模式)、31(Windsurf 对照)、10(存储)。

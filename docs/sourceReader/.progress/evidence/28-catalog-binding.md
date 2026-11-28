# 证据索引 — 28 目录与绑定(新增深潜篇)
基准 adrian@b5024ba9;核实 2026-11-28。

## codex_proxy_catalog.rs
- 静态(36-39): JOBS HashMap(64 上限 873)/SOURCES_BUSY HashSet/AUTO_STARTED
- 模型(41-129): Source/SourceUsage/StrategyMemberRecord/SourceDefault/Store/CatalogView
- public_latency_url(230-238): 注释「A custom health-check URL can contain a secret query…must not enter display metadata」——展示脱敏
- path(477)=codex-proxy-sources.json;mutate(511-539): 文件锁 codex-proxy-sources.lock(符号链接拒绝)→try_lock_exclusive CATALOG_BUSY→plain>MAX_STORE/2→CATALOG_LIMIT→加密 kind="codex-proxy-sources"→0600 原子写
- blocking(540-560): 10s+IO 信号量→CATALOG_BUSY/TIMEOUT
- reorder 注释(564-565):「A full ID permutation prevents a stale UI from dropping newly imported sources or resurrecting concurrently removed ones」;长度+成员校验→CATALOG_CHANGED(588-595)
- Operation(855-886): id 必须 uuid;JOBS≥64→CATALOG_BUSY;cancel state=1;commit(950-955) CAS 0→2 失败→CATALOG_CANCELLED
- SourceGuard(930-949): 来源级单飞,Drop 释放
- rename(765-787): strategy kind→strategy::rename_group 同步(注释 776:「策略的分组名与来源名保持同步:分组 ID 由来源 ID 派生,改名不会让已有绑定失效」);revision=新 uuid
- remove(1557-1572);dependencies(1573-1574):「删除来源前的影响预览…只读、不修改任何配置」
- preview(745-764): native profile 检测(native::document)
- **auto_refresh_loop(2016-2044)**: 60s tick;due_sources(2000-2015): has_subscription_url && (parser_version<PARSER_VERSION 未重试 || 间隔到 REFRESH_INTERVAL_MS);注释(2000-2001)「Independent maintenance…regardless of legacy opt-out values」;refresh 成功→**统一代理+客户端代理双 resync**(2031-2038 注释:「统一代理引用同一来源时必须同步快照,否则自动刷新后账号仍走旧节点」;失败 warn「[ClientProxy] source resync failed」)

## codex_proxy_catalog_binding.rs
- Binding version 1|2|3;decode(780-794): PREFIX+URL_SAFE_NO_PAD,≤MAX_BYTES,network.validate,validate
- validate(631-766): v3=native valid_reference 单 outbound;v1/2=short_text 四字段/group_id/outbounds 1..MAX_ITEMS/names 数量匹配;tag 拒内建名/重复;**mihomo-group**(group 校验,select 组成员恰 1);selector 必须 1 成员且 default==成员;urltest interval 30..=86400、tolerance≤65535、url 校验;**dialer-proxy 依赖边**(716-719);图环/孤儿(测试 951: rejects_injected_capabilities_cycles_and_orphan_nodes;981: blocking_leaves_are_revalidated_without_accepting_builtin_shadowing_or_bypass)
- belongs_to_source(795-797);summary(804-832): v3→RESOURCE 协议摘要含 catalogSelections;v1/2→选中名解析(select default/mihomo-group select 首成员)
- PREFIX 编码(628): format!("{PREFIX}{}", URL_SAFE_NO_PAD.encode)

## codex_proxy_strategy.rs
- KIND="strategy"(13):「与 subscription / manual 并列的第三类 catalog 来源」;MAX_MEMBERS=64(15)

## 关联
- 21 篇: Reference/统一代理(快照校验 decode);commands/codex_unified_proxy.rs SourceGuard 使用
- 27 篇: client_proxy resync_source
- 命令面: codex_proxy_catalog_* 21 命令(21 篇 lib.rs 1309-1329)
- 前端: CodexProxyResources/ResourceForm/StrategyPanel/useCodexProxyPreview/codexProxyStrategyService
- parser: codex_proxy_subscription_parser ParsedCatalog(27);native_profile::catalog(21 篇证据:组类型 select/url-test/fallback/load-balance/relay/native)

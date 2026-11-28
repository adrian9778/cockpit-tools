# 证据索引 — 13 数据库与账号分组(重写)
基准 adrian@b5024ba9;核实 2026-11-28;已确认。

## account_groups_store.rs(src-tauri/src/modules/,核心)
- 常量: DATABASE="account_groups.sqlite"(20);ANTIGRAVITY="antigravity"(17)
- store(platform)(44-49): GroupStore::new(data_dir, filename(platform))——按平台 scope 一库多域
- GroupStore{root,scope}(96-99);GroupSnapshot{data,revision} camelCase(103-106);State(108-117,迁移状态: source/offset/stamp/position/present/complete)
- legacy(source)(124-131): source1=root/{scope} 文件;source2=.json.bak——两代旧格式
- open(133): Connection::open(root/DATABASE)
- snapshot(215-221): load→encode rows→{data,revision}
- groups_for_member(242-279): complete? SQL `SELECT DISTINCT g.position,g.metadata FROM group_members m JOIN account_groups g USING(scope,source,position) WHERE m.account_key=?3 ORDER BY position`;未完成→commit+schedule+legacy 内存过滤(JSON accountIds 包含)
- replace_json(323-325)=parse+replace(expected, false)——乐观并发 expected revision
- seed_json(327);assign_member(342)/edit(421)/replace(434)/put_group(472)
- schedule(507-513): maintenance::schedule("account-groups:{path}", migrate_batch)
- migrate_batch(515-589): complete→true;source0→1;legacy 文件 stamp=len+modified(「迁移期间旧账号分组文件发生变化」拒绝);Input BATCH_BYTES 分批;source1 格式无效且有 .bak→切 source2;NotFound+.bak→切;NotFound+无 stamp→complete;Immediate 事务;state!=before→Ok(false)(他人已完成);put_group 逐条
- legacy_error(667-673): Budget→「旧账号分组单项超出迁移预算,原文件已保留」;Format→「旧账号分组格式无效,原文件已保留」

## 命令面
- commands/account.rs: load_account_group_snapshot(platform)(794)/seed_account_groups(ANTIGRAVITY)(801)/load_account_groups(810→load_platform_account_groups(ANTIGRAVITY))/save_account_groups(data,expected_revision)(815)
- Codex: commands/codex_model_provider_commands.rs load_codex_account_groups(38)=load_platform_account_groups("codex");save_codex_account_groups(43)=save_platform_account_groups("codex",…)——同库不同 scope;经 commands/codex.rs 门面注册(lib.rs 1373-1374)
- ⚠ commands/group.rs 是**另一件事**: get_group_settings/set_model_group/set_group_name/delete_group/update_group_order/get_display_groups——模型/显示分组,与账号分组无关(命名陷阱)
- 前端: src/services/accountGroupService.ts loadGroups:151(10 callers);src/services/codexAccountGroupService.ts loadGroups:214/saveGroups:220/deleteCodexGroup:253/updateCodexGroupSortOrder:271

## 关联事实
- 索引迁移同型: core account.rs schedule_index_store(10 篇 M7);wakeup_verification_store 也有 migrate_batch(222)——迁移模式是全库惯例
- query-and-migration-rules.md 契约: 有界批次/幂等/原文件保留——migrate_batch 是落地样板

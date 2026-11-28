# UPDATE-SPEC — cockpit-tools 源码文档库编写规范

- 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净;未跟踪 AGENTS.md、scripts/sync.sh 非应用源码,不纳入)。
- 核实日期:2026-11-28。输出目录:`docs/sourceReader/`。
- 用户决策:形态 A 四层库 / 全库均衡 / ~28 篇 / 不 commit 只写盘。

## 定位记法(符号+偏移,禁裸行号)

- Rust 固有方法:`src-tauri/src/modules/xxx.rs` · `impl Type` · `method` `+0`(+0 = fn 签名行,非 impl 行)。
- Rust trait impl:`xxx.rs` · `impl Trait for Type` · `method` `+0`(跨 impl 必须写明所属 impl)。
- Rust 类型/自由函数:`xxx.rs` · `struct Name` / `enum X` / `trait T` / `fn f` `+0`。
- TS:`src/stores/createProviderAccountStore.ts` · `createProviderAccountStore` `+0`。
- 调用关系双方标注:`调用方 A+6 ↓ 被调用方 B+0`;调用点明写「调用点」。
- 文末源码索引可给 `文件:符号:绝对行号`(行号由 `sr_tools.py offset` 实时核对)。

## 双层结构(每篇硬约束)

1. 头部代码基准行(分支@完整SHA+工作区状态;核实日期;范围)。
2. `0. 结论速览`(0.1 能做什么/谁能用/得到什么;0.2 关键结论表 3-7 条)。
3. `1. 生产视角`(参与者/入口/前置 → 流程图 → 输入处理输出 → 分支异常 → 真实例子;生产层不出现函数名行号)。
4. `2. 开发视角`(实现地图 → 技术前置 → 调用链锚点 → 字段持久化 → 机制分支失败 → 开发图+配置表+异常表;后续引用与修改联动)。
5. `3. 证据、缺口与源码索引`(已回核/未实测分栏;四标记:`[源码未确认]` `[源码未找到]` `[推断]` `[待运行验证]`)。
- 实质篇 ≥2 图(生产流程图 + 开发实现图)+ ≥3 表;图后有前提/分支/终点说明。
- 函数级深潜判据:删掉符号声明清单后,仍能读懂代码怎么工作;每篇 ≥1 条自然语言真实数据流。

## 内容红线

禁臆测;否定结论(「无 X」)必须记录检索范围;未读取的生成代码标「未读取,不臆测」;宏生成符号标「宏生成」回 derive 行;生产未实测标 `[待运行验证]`,代码默认值不冒充线上值;冲突以当前工作区为准并列差异。禁 `TODO/略/同上/相关配置/按需处理`。

## 执行顺序与验收

顺序:00/README 骨架 → 01→02→03(L1→L3)→ 10-15(被依赖机制)→ 20-25 → 30-34 → 40-45 → 50-52 → README 终版 → 全库 verify + 符号级校验。

每篇闭环:取证(≤200 行/次 Read,检索结果 ≤80 行)→ 写盘 → `sr_tools.py verify <本篇>` 疑似失效=0 → 回写 tasks.json/state.json。

终验:`verify docs/sourceReader/*.md` 一次全量 + 符号级校验脚本 + 结构抽检(生产层在前、图表齐、基准行齐)。

## 既有架构认知(待逐篇核证,不得直接当事实引用)

- AGENTS.md 记载:三 crate workspace、IPC 面 lib.rs:916 generate_handler、main() 三分支启动器、provider 三件套、agtools.* 缓存键、1420 端口等——**写作时必须逐一回源码核实后才能落笔**。

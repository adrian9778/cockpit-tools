# 文档规范与定位约定

> 代码基准:`adrian@a243d9415da9a45a61dc9f98451c615bfad4ffcd`(工作区干净)。核实日期:2026-11-28。范围:本库全部篇目的记法、结构、验收标准。权威来源:`.progress/UPDATE-SPEC.md`(完整规范)与 `source-doc-4layer` / `source-doc-refresh` 两个 skill。

## 1. 每篇固定结构

```text
头部代码基准行(分支@完整SHA + 工作区状态 + 核实日期 + 范围)
0. 结论速览(0.1 能做什么;0.2 关键结论表)
1. 生产视角(参与者/入口/前提 → 流程图 → 分支异常 → 真实例子;不出现函数名与行号)
2. 开发视角(实现地图 → 数据流走读 → 开发图 → 规则/异常/常量表)
3. 证据、缺口与源码索引(已回核 / [源码未确认] / [推断] / [待运行验证] 分栏 + 源码索引 + 关联篇)
```

生产视角整体位于开发视角之前;每层先小结后细节;实质篇 ≥2 图(生产流程 + 开发实现)+ ≥3 表。

## 2. 定位记法(符号+偏移,禁止裸行号正文引用)

| 场景 | 写法 |
|---|---|
| Rust 固有方法 | `src-tauri/src/modules/<文件>`(`x.rs` 为模板写法,下同)· `impl Type` · `method` `+0`(+0 = fn 签名行) |
| Rust trait impl | `src-tauri/src/modules/<文件>` · `impl Trait for Type` · `method` `+0`(跨 impl 必须写明所属 impl) |
| Rust 类型/自由函数 | `<文件>` · `struct Name` / `fn f` `+0` |
| TS/JS | `src/stores/<文件>` · `symbol` `+0` |
| 调用关系 | 双方标注:调用方 `A+6` ↓ 被调用方 `B+0`;调用点写「调用点」 |
| 行号 | 仅文末「源码索引」给 `文件:符号:绝对行号`;行号漂移用 `sr_tools.py offset` 实时重取 |

## 3. 事实红线(四标记)

`[源码未确认]`(找不到证据但不断定没有)/ `[源码未找到]`(全量查过确实无)/ `[推断]`(有据解释)/ `[待运行验证]`(需运行环境)。禁 `TODO/略/同上/相关配置`;否定结论必须给检索范围;代码默认值不得冒充线上值。

## 4. 本仓库特有陷阱(已踩实,新篇必读)

| 陷阱 | 说明 | 首次记录 |
|---|---|---|
| include! 门面 | `src-tauri/src/modules/codex_account.rs`(23 分片)、`src-tauri/src/modules/claude_account.rs`(9 分片)、`src-tauri/src/commands/account.rs` 用 include! 把平铺文件拼进同一模块作用域;分片单独看不完整,符号可能「消失」 | 03/33 篇 |
| `#[path]` 嵌套 | 物理平铺、逻辑嵌套(`account_cli_launch.rs` = `commands::account::cli_launch`);注册表以逻辑路径为准 | 14 篇 |
| 同名两模块 | core 与 GUI 各有一个同名 secure_account_storage 模块(路径见 11 篇),职责不同(core 原语/GUI 轮换) | 11 篇 |
| 运行期文件名 | config.json/server.json/*.sqlite 等是运行期数据文件非源码,verify 时写明「运行期数据文件」 | 13/50 篇 |
| 模板写法 | `Xxx_account.rs` 等模式名不带反引号或加「模板写法」标注,避免被当真实路径 | 30 篇 |
| AGENTS.md 漂移样例 | 「main.rs 三分支」实际转发逻辑在 lib.rs;「模块可混 js/css」已证实但具体分布需逐篇核 | 01 篇 |

## 5. 工具与验收

- 定位/校验:`python3 docs/sourceReader/.progress/sr_tools.py {offset|verify|locate|outline}`。
- 每篇落盘门禁:`verify <本篇>` 疑似失效 = 0(说明性引用与运行期文件名可解释放行)。
- 全库终验:`verify docs/sourceReader/*.md` 一次 sweep + 符号级抽检。
- 更新既有篇目遵循 `source-doc-refresh` skill;新增篇目先登记 `.progress/tasks.json`。

# 证据索引 — 15 Cockpit-CLI(重写)
基准 adrian@b5024ba9;核实 2026-11-28;已确认。

## main.rs(211 行)
- clap Parser;command: Option<Commands>(17);Platform enum(21,value_enum ignore_case)
- Commands(38-65): List{platform}/Switch{platform,account「Exact account ID or a unique email address」}/Quota{platform}——直连;Account{AccountCommand}/ApiService{ApiServiceCommand}——自动化
- AccountDisplay(Tabled) 输出 ID 等;main(153) 分派: List 157/Switch 167/Quota 199/Account 205→automation::run_account(json)/ApiService→run_api_service
- `--json` 全局输出开关(print_data,automation.rs 106-114: json? compact : pretty)

## automation.rs(187 行,全文已读)
- 依赖 core automation_protocol::{AccountPlatform,Operation,Outcome,Reply,Request,REQUEST_TYPE,RESPONSE_TYPE,VERSION}(3-6)
- AccountCommand(15-27): Platforms/List{platform}/Quota{platform,account_id,--refresh}/Switch{platform,account_id};ApiServiceCommand(29-40): Members/Add{account_ids}/Remove{account_ids}
- ServerStatus{ws_port,auth_token,automation_version}(44-48)
- message(key)(51-54): config::get_user_config().language + i18n::translate——**CLI 输出随用户语言**
- parse_platform(56-64): AccountPlatform::ALL 精确匹配,失败 i18n「invalidPlatform」
- run(117-127): status_path=config::get_server_status_path()→读文件失败 with_context「hostUnavailable」→serde 解析失败同;Outcome::Ok{data}→print_data;Outcome::Error{code,message}→anyhow!「{code}: {message}」
- request(129-187): automation_version!=VERSION→「version_mismatch: i18n」;auth_token 空→「unauthorized: i18n」;ws://127.0.0.1:{ws_port} 5s 连接超时(AUTOMATION_CONNECT_TIMEOUT);request_id=uuid v4;Request{version,request_id,auth_token,command} 包 {"type":REQUEST_TYPE,"payload"};总 120s 超时;只认 type==RESPONSE_TYPE 且 payload.requestId==request_id 的消息;Reply.version!=VERSION→AUTOMATION_VERSION_MISMATCH;流断→AUTOMATION_DISCONNECTED;超时→i18n「responseTimeout」

## 直连面(main.rs 157-205)
- List/Switch/Quota 直接调 cockpit-core(modules::…,函数体在 main.rs 157-204,未逐行读——直连语义:Switch 只切默认客户端档案)
- 自动化面 Switch 走 GUI Operation::Switch(服务端实现未读 [源码未确认])

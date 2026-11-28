# 证据索引 — 12 OAuth 接入模式(重写)
基准 adrian@b5024ba9(代码 a243d941);核实 2026-11-28。

## 回环服务器 src-tauri/src/modules/oauth_server.rs
- OAuthFlowState(10-17): auth_url/redirect_uri/expected_state/cancel_tx(watch)/code_tx/rx(oneshot);单全局槽 OAUTH_FLOW_STATE OnceLock<Mutex<Option>>(19)——同时仅一个授权流
- 常量(20-23): OAUTH_CALLBACK_PATH="/oauth-callback";MAX_HTTP_REQUEST_BYTES=32KB;REQUEST_READ_TIMEOUT=5s;OAUTH_FLOW_WAIT_TIMEOUT=10 分钟
- 内置响应页(29-63): 成功「✅ 授权成功!…2s 自动关窗 script」/失败 400「❌ 授权失败+message」/OPTIONS CORS Allow-Origin:*/404
- process_callback_request(182-261): 读请求→parse method/target→OPTIONS 直通→URL 解析(绝对 http(s) 或补 http://localhost:{port})→path 必须 /oauth-callback 否则 404→extract code+state 校验三档错误:「未能在回调中获取 Authorization Code」「未能在回调中获取 OAuth state」「授权状态校验失败,请重新发起授权」→成功页
- 双栈绑定(263-307): OAuthCallbackListeners{ipv4,ipv6,port};注释「Listen on both loopback families before advertising localhost. A single-family machine gets an explicit IP so the browser cannot choose an unbound address」;callback_redirect_uri(271-279) 按 (v4,v6) 组合选 localhost/127.0.0.1/[::1]
- ensure_oauth_flow_prepared(318-375): 已有流→直接返回其 auth_url(幂等,不重绑);bind→port→redirect_uri→state_token=uuid v4→oauth::get_auth_url(redirect,state);spawn accept loop: select!{ipv4 accept, ipv6 accept, cancel.changed()}→process_callback_request→拿到 code: emit "oauth-callback-received"+oneshot send→break;存流状态;emit "oauth-url-generated"(带 auth_url)
- prepare_oauth_url 包装(377-379);cancel_oauth_flow(381+)
- parse_manual_callback_url: 手动粘贴回调 URL 支持(函数存在,内部未逐行读)

## 共享 Google client oauth.rs(core 与 GUI 平行,同常量)
- CLIENT_ID/CLIENT_SECRET 硬编码(3-4);TOKEN_URL=oauth2.googleapis.com/token;USERINFO_URL;AUTH_URL=accounts.google.com(5-7)
- DEFAULT_OAUTH_CLIENT_KEY="antigravity_enterprise"(8): 只支持此 key,其他→Err「未知 OAuth client: {},当前版本仅支持 {}」(64-74)
- TOKEN_REFRESH_SKEW_SECONDS=900(9) 提前 15 分钟;AICODE_SCOPE(GUI pub,10);scope_lacks_aicode(GUI)
- NATIVE_OAUTH_USER_AGENT="vscode/1.X.X (Antigravity/4.3.0)"(12/13) 注释「Match Antigravity-Manager's native OAuth UA…Do not run version probes or remote discovery on the authorization path」
- TokenResponse(14-30): access_token/expires_in/token_type/refresh_token/id_token/**scope**(桌面端据此判断缺 aicode 需重授权)/oauth_client_key
- get_auth_url(84-114/92-122): openid+cloud-platform+…scopes
- exchange_code(117-168): 15s client;成功打 oauth_client_key;**无 refresh_token→log_warn「Google 未返回 refresh_token,可能之前已授权过此应用」**;失败带 body_len
- refresh_access_token_at(184-235): **invalid_grant 首次退避 500ms 再确认一次**「OAuth invalid_grant,短暂退避后再次确认」;attempts bounded(unreachable 兜底)
- get_user_info(238-257);ensure_fresh_token(260+): token_needs_refresh(expiry,now) 判定

## provider 分叉
- codex_oauth.rs(2269 行): 自有 OAuth(ChatGPT);refresh_access_token:1699/refresh_access_token_with_fallback:1735/refresh_access_token_with_account_proxy:1742(**账号代理刷新**)/exchange_code_for_token_internal:1304/reauth_proxy_account:2011;内部未逐行读
- kiro_oauth.rs: start_login:2570 + kiro_oauth_device_tests——设备授权流模式(内部未逐行读)
- 其余 provider oauth 文件列表: claude_account_oauth_provider/codebuddy(+cn)/cursor/github_copilot/grok/minimax_code/trae/windsurf_devin/chatgpt_plan_oauth/qoder(core)
- oauth_pending_state.rs: 内部未读 [源码未确认];pending 语义从 Account.pending_oauth 字段(10 篇)与待授权行导入(03 篇)侧面证实

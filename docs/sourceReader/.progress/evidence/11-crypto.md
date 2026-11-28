# 证据索引 — 11 加密与凭据安全(重写)
基准 adrian@b5024ba9(代码 a243d941);核实 2026-11-28;全部已确认。

## account_file_crypto.rs(core,180 行,全文已读)
- 常量: KEY_FILE="secure-account-storage.key"(12) LEGACY_TOKEN_KEY_FILE="account-token.key"(13) VERSION=1(14) ROTATION_SECONDS=30*24*60*60(15)
- SecureAccountEnvelope(18-26): version/kind/algorithm/key_id/nonce/ciphertext/encrypted_at(i64)
- restore_legacy_antigravity_token(28-52): 旧 token_encrypted 字段{version,nonce,ciphertext}→account-token.key 解密→回填明文 token;version!=1→「历史账号 token 加密版本不受支持」;已有 token 则跳过
- lock_account_file_for_write(62-67): 40ms 上限注释「A foreground edit may arrive just after a background replacement starts. Bound the wait…never turns contention into a hang」;lock 文件=path+".lock"(69-75);try_lock_exclusive 循环 2ms(76-89)
- read_key(91-99): base64→32B;read_or_create_key_at(100-128): 存在即读;否则 key.lock(符号链接拒绝「账号详情加密密钥锁无效」)→try_lock(忙→「正在初始化,请重试」)→double-check→**rand::random 32B→base64→write_secret_string_atomic**(122-125)
- decrypt_envelope(130-139): version!=1‖algorithm!="AES-256-GCM"→「账号详情加密版本不受支持」
- decrypt_payload(141-160): nonce base64 必须恰 12B
- serialize_with_cipher(162-180): 12B 随机 nonce/thread_rng;信封 key_id="local-secure-account-storage-v1";pretty JSON

## core secure_account_storage.rs
- cipher(19-21)=Aes256Gcm;decode(23-36): BOM→JSON→有 ciphertext→信封解密;有 token_encrypted→legacy 回填;否则明文直读
- write_at(69-121): 10 篇已录;密钥 read_or_create_key_at(root/KEY_FILE)(112);备份=旧值 seal 写 backup_path 再原子写新值(117-120)

## GUI secure_account_storage.rs
- key_path(17-19)=data_dir/KEY_FILE;read_or_create_key(21-24);cipher(26-29)
- 注释(31-32): 「Recovery must not create a missing key, rotate credentials or restore a backup over the source file.」
- read_at(49-51): root 传入的 key 路径(本地密钥库共享详情读)
- serialize_account_file(53-57)
- LocalVaultCipher(59-101): HMAC_SHA256 域分离 fingerprint("cockpit-local-vault-encryption:"+kind)→每 kind 派生独立 AES key;seal/unseal 校验 envelope.kind==kind(85-87)
- local_vault_key_path(103-105)=root/KEY_FILE
- write_account_preserving_switch_time(110-137): 写锁+update_string_atomic 合并单调 last_switched_at;注释「Merge only this monotonic metadata…credentials and quota fields keep their existing ownership」
- deserialize_encrypted_snapshot_with_rotation(189-199): needs_rotation = now - encrypted_at > ROTATION_SECONDS(197)
- deserialize_account_file(203-208): 返回 (T, needs_rewrite)——legacy 明文或超轮换窗口都 true(201-202 注释)
- AccountFileBatchDecoder(213-235): 一批详情复用已打开的 key;「a failed read can be retried by the next file (for example, while the key is being created)」
- concurrent_first_key_creation_never_replaces_the_winner / roundtrip_encrypt_decrypt_and_legacy_plaintext(测试)

## atomic_write.rs(core,191 行全文已读)
- build_backup_path(11-18)=同目录 .bak;build_temp_file_path(20-35)=.{name}.tmp.{pid}.{纳秒}.{suffix}
- quarantine_file(44-83): 改名 {name}.{safe_reason 消毒}.{纳秒};同前缀旧隔离件先清理(70-80);「隔离损坏文件」
- write_string_atomic_internal(85-113): mkdir→可选 fs::copy 备份(失败仅 log_warn「写入备份文件失败,继续写入主文件」)→写临时→rename(失败删临时)
- write_string_atomic(115-117)=backup:true;write_secret_string_atomic(119-141): **create_new+unix 0o600+sync_all**+rename;失败删临时;无备份 copy(调用方自管)
- remove_file_if_hash_matches(143-156): sha256 对比后删
- restore_from_backup(158-168): 读 .bak→write_string_atomic_internal(path,content,false)
- parse_json_with_auto_restore(170-191): 解析失败→回滚→重解析;错误「原始解析失败: …;已从 .bak 回滚,但回滚后仍解析失败: …」
- GUI 版 atomic_write.rs: path_write_lock:13/PATH_WRITE_LOCKS(路径级锁表)/restore_from_backup:469/write_secret_string_atomic:294/quarantine_file:69(内部未逐行读)

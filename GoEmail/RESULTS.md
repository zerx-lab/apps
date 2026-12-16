# 验证结果

验证时间：2026-12-16。App：`/Applications/GotEmail.app`，版本 `1.6.6`（build `103`）。

## 签名与补丁字节

命令：

```bash
cd GoEmail
./verify.sh
```

结果（节选）：

```text
/Applications/GotEmail.app: valid on disk
/Applications/GotEmail.app: satisfies its Designated Requirement
LicenseManager.access: ok
LicenseManager._status: ok
Onboarding license step: ok
Identifier=com.voprex.gotemail
Format=app bundle with Mach-O universal (x86_64 arm64)
Signature=adhoc
TeamIdentifier=not set
GotEmail patch verified
```

## 启动冒烟

在打补丁的临时副本上执行 `open -na` 后 3 秒以上进程存活（`GotEmail` 进程未退出），
说明 ad-hoc 重签与 arm64 补丁可正常拉起 App；未做首次启动 UI 的目视验证。

## 备份

- `backup/GotEmail.orig`：原版 universal 二进制
- entitlements 在每次重签时从 App 现场读取，不额外落盘（避免把团队 ID 写进仓库）

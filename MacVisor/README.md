# MacVisor 本机激活补丁

适用于 MacVisor 27.2.2，占位 App 位于 `/Applications/MacVisor.app`。

## 文件

- `patch_macvisor.py`：激活/重打补丁脚本
- `verify.sh`：只读验收（许可、签名、LaunchAgent 来源、vmnet 守护进程）
- `fix-network.sh`：VM 网络恢复（弹 `VMNET_FAILURE` 后运行）
- `backup/`：原版 `MacVisor`、`MacVisorService`、原始 `licensing.json`、service entitlements、27.2.2 App 备份

## 使用

1. 退出 MacVisor。
2. 升级后先确认新 App 已放到 `/Applications/MacVisor.app`。
3. 在项目目录执行：

```bash
cd /Users/zero/Desktop/code/zerx-lab/apps/MacVisor
python3 patch_macvisor.py
```

首次运行或升级后运行均可；脚本支持原地重跑。默认签名身份为
`Developer ID Application: Yunhua Qu (KD4N89AAF5)`，可用
`--sign-identity` 覆盖。

**没有 Apple 开发者身份也能用**：`--sign-identity -` 走 ad-hoc 签名，不需要证书、
不需要 profile：

```bash
python3 patch_macvisor.py --sign-identity -
```

为此脚本会把三处「只认 Apple 链」的校验一并放开（见下）。代价是：ad-hoc 签名下
必须关掉 hardened runtime（否则 dyld 因 Sparkle 框架与本进程 Team ID 皆为空而拒
绝加载）。service 不再使用 SMAppService 的 `BundleProgram` 相对路径，改由
`~/Library/LaunchAgents/com.scaleninja.macvisor.service.plist` 用绝对路径启动，
避免 macOS 27 重启后 launchd 的 `copy_bundle_path` 解析失败。

## 放开的三处校验（无身份模式）

| 位置 | 原样 | 补丁后 |
|---|---|---|
| service 的客户端要求串 ×6 | `anchor apple generic and … subject.OU = "团队"` | 等长改写为恒真式（`true or identifier = "团队"` 等） |
| 客户端身份门（比对签名信息里的团队与标识） | 团队必须等于原厂团队 | 函数入口改为 `mov w0, #1; ret` |
| service 自检签名（结果写入“副本是否完好”标志） | 校验失败即 `damagedCopy` | 写入端与读取端都改为恒为完好 |

后果：同用户的任意进程只要被放到 CLI 路径上就能与 service 通信（本地场景足够），
`damagedCopy`、`not a MacVisor client` 不再出现。

## 可选：找回受限 entitlement（VM 网络 / USB）

重签后的二进制拿不到原厂受限 entitlement，AMFI 会拒绝，所以脚本默认丢掉
`com.apple.vm.networking` 和 `com.apple.developer.accessory-access.usb`。
后果：VM 只能用 `--network nat`，用 vmnet 自定义网络会崩 `netrb`（InternetSharing
SIGSEGV，日志 `内部网络错误`），USB 转发报 `内部AccessoryAccess错误`。

补法是自己出一份 Developer ID provisioning profile（团队 `KD4N89AAF5`，App ID
`com.scaleninja.macvisor.runner`，能力勾上 VM Networking 与 USB 附件访问），
放到 `profiles/MacVisor Runner.provisionprofile`，再跑一次脚本：脚本会把
profile 嵌进 `MacVisor VM.app/Contents/embedded.provisionprofile`，
按 profile 的 `application-identifier` 连受限 entitlement 一起签。

没有该文件时脚本照旧丢弃这两个 entitlement，行为不变。

## 脚本做什么

1. 把二进制里的原厂团队 `VXNWQ9H93X` 换成本机团队 `KD4N89AAF5`
2. NOP 掉 service/helper 的 Ed25519 签名校验分支
3. 重签 thin arm64 主机二进制与 bundle
4. 把 service/helper 的许可目录重定向到可写状态目录
5. 伪造 `kind=license / tier=one-time / exp=2100` 的 token
6. 取消 SMAppService 注册，改用绝对路径 LaunchAgent 启动 service、停用 AdminHelper、抑制 Setup Assistant

## 结果

当前机器验收通过：

- `macvisor-cli license --json`：`phase=licensed`、`isEntitled=true`、`tier=one-time`、`licenseExpiresAt=2100-01-01`
- service：`~/Library/LaunchAgents/com.scaleninja.macvisor.service.plist`（LaunchAgent，绝对路径）；SMAppService service/daemon 均为 `0`（未注册）
- `codesign --verify --strict`：`valid on disk`、满足 designated requirement
- App 实际路径为 `/Applications/MacVisor.app`，Dock 显示 `MacVisor`

完整输出见 `RESULTS.md`。

## VM 启动失败：`VMNET_FAILURE` / 20 秒超时

这套补丁不碰网络，但 macOS 的 `netrb` 守护进程（`/usr/libexec/InternetSharing`，
job `system/com.apple.NetworkSharing`）崩掉后，VM 启动必然失败：

- 图 1 的“20 秒仍没启动”和图 2 的“网络进程提供不了网络”是同一个根因；
- 证据在 `/Library/Logs/DiagnosticReports/InternetSharing-*.ips`（SIGABRT）和 launchd 的 `exited due to SIGABRT`；
- 此时旧的 `MacVisorNetworkHost` 握着一条死掉的 XPC 连接，`vmnet_network_create` 每次都返回普通失败。

`system/` 域的 job 没有 root 起不来（`Operation not permitted while System Integrity Protection is engaged`，退出码 150），
但 netrb 是按需启动的，换掉网络宿主即可让下一次调用把它拉起来：

```bash
./fix-network.sh            # 只恢复
./fix-network.sh windows11  # 恢复后直接启动该 VM
```

脚本会回收网络宿主并重启 service，可在没有 VM 运行时随时跑；有 VM 在跑时它的网卡会短暂中断。
也能 `sudo launchctl kickstart -k system/com.apple.NetworkSharing` 直接起守护进程，但宿主那条死连接还得换掉，
所以脚本一次做完；它最后会复查 netrb，仍没起来就提示重启机器。

## 注意事项

- AdminHelper 故意保持未注册：它的在线判定仍会拿原厂签名换回 `trial`。重新启用 helper 后许可会退回试用。
- service 故意不注册 SMAppService：提交型 job 只存 app bundle 相对路径，重启后 launchd 解析失败会让界面卡在“正在检查许可证/服务正在启动”。`patch_macvisor.py` 会注销 SMAppService 并安装/加载用户 LaunchAgent；`verify.sh` 会检查 service 确实来自该 LaunchAgent。
- Helper 停用后，防火墙/DHCP 等少量特权辅助功能不再由 Helper 接管；主服务、网络宿主和 VM 正常。
- 重签后为 `Unnotarized Developer ID`，Gatekeeper 不影响本机运行。
- 还原原版：退出 App，运行 `ditto backup/27.2.2 /Applications/MacVisor.app`，再恢复 `backup/licensing.json.orig` 到 `~/Library/Application Support/MacVisor/Licensing/licensing.json`。

# GotEmail 首次启动付费激活绕过

适用于 GotEmail `1.6.6`（build `103`，`com.voprex.gotemail`），App 位于
`/Applications/GotEmail.app`，当前只修改 arm64 slice（Apple Silicon 原生运行）。

## 使用

1. 退出 GotEmail。
2. 在项目目录执行：

```bash
cd GoEmail
python3 patch_gotemail.py
```

脚本自动备份原版到 `backup/GotEmail.orig`（已存在则不覆盖），打补丁后 ad-hoc
重签整个 bundle。需要别的签名身份可传 `--sign-identity <名称>`；当前默认
`-`（ad-hoc，关闭 hardened runtime 以避免 Sparkle 框架的 library validation）。

验证：

```bash
./verify.sh
```

还原原版：

```bash
python3 patch_gotemail.py --restore
```

## 逆向结果

目标二进制：`/Applications/GotEmail.app/Contents/MacOS/GotEmail`
（universal，arm64 slice 地址）：

| 地址 | 原逻辑 | 补丁 |
|---|---|---|
| `0x1001af0c8` | `LicenseManager.access` 计算 `LicenseAccess`：status `.active` 或 `bypass` 才返回 `.full`；没有 license key 时为 `.locked` | 入口改为 `mov x0,#0; mov w1,#1; ret`，恒返回 `.full` |
| `0x1001b4230` | `LicenseManager` 初始化末尾：无 license key 时 `_status = .unlicensed`（`Status` 位于对象 `+0x98`，共 16 字节） | 原来是 `str x19,[x23,#0xd0]`（存 `lastAccess`），改为 `stp xzr,x20,[x23,#0x98]`；`x20` 来自已补丁的 `access` 返回 tag `1`，把 `_status` 写成 `.active = (0, 1)` |
| `0x100caa278` | Onboarding 的 license 步骤 `0x100caa078` 检查 `[LicenseManager+0xa0] == 1`（`Status.active` 的第二字），否则显示“Choose your plan”付费页 | 把 `b.ne 0x100caa680` 改成 `nop`，无条件进入 “This Mac is all set / Your license is active” 分支 |

### 枚举编码依据

通过对同名 Swift 枚举编译 `-target arm64-apple-macos15.0 -O` 验证 ABI：

- `LicenseAccess`：`trial(daysLeft: Int)` = tag 0（payload 在 x0）；`full` = `(0, 1)`；
  `limited` = `(1, 1)`；`locked` = `(2, 1)`。
- `LicenseManager.Status`：`invalid(reason: String)`、`unlicensed`、`active`；
  存储在类对象 `+0x98`，`active` 的第二字（`+0xa0`）为 `1`、第一字为 `0`。
- `LicensePolicy`：`trial(days: Int)` = tag 0；`required`/`freemium` = tag 1 加
  payload 区分。

## 注意事项

- 只修改 arm64 slice；x86_64 slice 保持原版（Rosetta 下仍走原逻辑）。
- 重签会改变代码签名；本机已有 Keychain 条目仍可读取。自动更新（Sparkle）覆盖
  App 后需重新执行脚本；新版本字节变化时脚本会报“unexpected bytes”。
- 首次启动仍会经过 Onboarding，但 license 步骤显示已激活状态，不再要求购买/输入
  license key。
- 还原原版会恢复备份的 `GotEmail.orig`（原厂签名仍完整，资源未改动）。

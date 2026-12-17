# IDM 6.43 build 20 注册绕过

目标：Internet Download Manager `6.43 build 20`（2026-12-03，32 位 `IDMan.exe`）。
方式：逆向启动时的序列号校验，用 `ps1`/`bat` 写入本地注册信息；不改动 `IDMan.exe`，无需联网。

## 使用

普通用户直接双击 `crack_idm.bat`：

1. 关闭正在运行的 IDM；
2. 在 `HKCU\Software\DownloadManager` 写入 `FName`、`LName`、`Email`、`Serial`；
3. 删除试用状态 CLSID 键；
4. 重新启动 IDM。

默认注册名 `Registered User`，序列号每次随机生成（`XXXXX-XXXXX-XXXXX-XXXXX`）。
可按需传参：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\crack_idm.ps1 `
  -FirstName "Your" -LastName "Name" -Email "you@example.com" `
  -Serial "ABCDE-12345-FGHIJ-67890"
```

检查：

```bat
verify_idm.bat
```

还原试用状态：

```bat
restore_idm.bat
```

## 逆向要点

- `IDMan.exe`：PE32 x86，ImageBase `0x400000`，SHA-256
  `8c7dd0642c2b8d5f3e12e762b718842ed54d26ae1567ad60a02c1b4fe7e8e099`。
- 安装包：`idman643build20.exe`，SHA-256
  `7ae9a65a10d26633eda1a4215ef11cb5dcefdca6af6b6ac5cd99831edd34e3bd`。
- 试用标志：`.data` 全局 `0x7F8D24`（文件偏移 `0x3F7124`），初值 `1`（试用）。
- 版本字符串选择位于 `0x44D7D0`：`0x7F8D24 == 0` → `"%s Full"`；否则 `"%s Trial"`。
- 序列号检查函数 `FUN_00451040`（`0x451040`）：
  - 读取 `HKCU\Software\DownloadManager` 的 `FName` / `LName` / `Email` / `Serial`；
  - 在 `0x4512C6` 检查序列号长度为 `0x17`（23），且第 5、11、17 个字符为 `-`；
  - 通过后在 `0x451309` 将 `0x7F8D24` 置 `0`（完整版）；
  - 完整版路径再调用 `FUN_0044EF80` 对照内置黑名单（`0x807BB0` 一带）与试用 CLSID 数据。
- 随机且不在黑名单中的 `5-5-5-5` 序列号可通过本地检查；联网阻断测试同样可用。
- 仅把 `0x3F7124` 的 `01 00 00 00` 改为 `00 00 00 00` 也能让 `idmvers` 变成
  `Full`，但“关于”对话框仍显示“未注册版本”；写注册表序列号+姓名才是完整授权显示。

## 边界

- 仅验证 `6.43 build 20` 的本地启动校验；若 IDM 后续版本修改校验或黑名单结构，需重新定位。
- 不修改安装目录文件；脚本仅操作当前用户注册表并重启 IDM。

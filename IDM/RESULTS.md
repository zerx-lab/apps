# IDM 验收记录

环境：macOS 宿主机上的 Windows 11 虚拟机 `windows11`，IDM `6.43 build 20`，安装包 `idman643build20.exe`。

## 重装

- 运行 IDM 卸载器选择“完全删除”，重启 Windows 11。
- 安装状态确认：`C:\Program Files (x86)\Internet Download Manager`、`HKCU\Software\DownloadManager` 与 CLSID 试用键均已清除。
- `idman643build20.exe /skipdlgs` 静默重装成功，退出码 `0`。
- 重装后原始 `IDMan.exe` 与宿主备份一致：
  `8c7dd0642c2b8d5f3e12e762b718842ed54d26ae1567ad60a02c1b4fe7e8e099`。

## 破解

- 首次启动基线：`idmvers = v6.43b20 Trial`，无 `Serial`。
- 运行 `crack_idm.ps1`：写入注册名 `Registered User` 与随机序列号
  `N6VJC-WX835-M25JF-Y3RAB`，重启 IDM。
- 运行 `verify_idm.ps1`：

```text
Serial : N6VJC-WX835-M25JF-Y3RAB
Name   : Registered User
Email  : registered@localhost
Version: v6.43b20 Full
PASS: IDM reports Full registration.
```

- 再次重启 IDM：注册表保持 `idmvers = v6.43b20 Full`，主窗口正常运行。
- 将 `internetdownloadmanager.com` / `secure.internetdownloadmanager.com` / `tonec.com`
  在 `hosts` 指向 `127.0.0.1` 后重启：仍显示 `Full`，说明启动校验不依赖联网。
- 同法测试另一随机序列号 `11111-22222-33333-44444` 也通过，确认启动时只校验格式与黑名单，
  不校验在线签发结果。
- “关于 IDM”对话框：版本显示 `6.43 Build 20 (12/03/2026) Full`，授权给已写入的
  `Registered User`（前一轮测试用 `Tester One` 已截图确认同样显示方式）。
- 将 `crack_idm.bat` 与 `crack_idm.ps1` 放到同一目录并从 PowerShell 调用 `crack_idm.bat`：
  输出随机序列号 `AYGAD-SNHD7-P2QU8-VZYB8`，重启 IDM 成功，脚本暂停提示正常。

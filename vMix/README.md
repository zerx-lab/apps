# vMix 30 激活绕过补丁

适用于 vMix `30.0.0.44 x64`（Inno Setup 安装包 `vmix30.exe`，约 546 MB）。
Windows 11 虚拟机 `windows11` 内已验证：启动无注册/激活弹窗，主界面标题显示
`vMix Pro - 30.0.0.44 x64`；打开 Settings（Display/About 页）超过 10 秒无报错，
About 页显示 `vMix Pro`、Registration Key `VMIX-BYPASS-0000-0000`、永不过期、
8192x8192、1000 输入。

## 文件

- `patched/vMix64.exe`：修补后的主程序
- `patched/plr64.dat`：修补后的加密引擎数据（13 层 XOR/资源封装后的 .NET 引擎）
- `backup/vMix64.exe.orig`、`backup/plr64.dat.orig`：原版备份
- `patch_vmix30.py`：应用/恢复补丁（校验 SHA-256）
- `patch.bat` / `restore.bat`：Windows 一键应用/还原（自动提权、自动重启 vMix）
- `RESULTS.md`：虚拟机验证记录

## 使用

先正常安装 vMix 30（默认安装路径 `C:\Program Files (x86)\vMix`），然后在 `patched/`
与 `patch.bat` 所在目录执行：

- Windows 一键：双击 `patch.bat`（自动提权，结束 vMix 后覆盖补丁并重新启动）。
- 自定义安装目录：`patch.bat "D:\vMix"`；还原原版：`restore.bat`。
- 跨平台脚本：

```sh
python3 patch_vmix30.py /path/to/vMix
python3 patch_vmix30.py --restore /path/to/vMix
```

脚本同时覆盖 `vMix.exe`（vMix 30 中与 `vMix64.exe` 字节完全相同）。

Windows VM 中（复制到 `Program Files` 需管理员权限，可先下载再提权运行批处理）：

```powershell
iwr <host>/vMix64p.exe -OutFile vMix64p.exe
iwr <host>/plr64p.dat -OutFile plr64p.dat
copy /y vMix64p.exe "C:\Program Files (x86)\vMix\vMix64.exe"
copy /y vMix64p.exe "C:\Program Files (x86)\vMix\vMix.exe"
copy /y plr64p.dat "C:\Program Files (x86)\vMix\plr64.dat"
```

## 逆向结论与补丁点

vMix 30 主程序是 VB.NET（`vMix64.exe`，字符串/控制流轻度混淆）+ 加密引擎
`plr64.dat`（XOR + 13 层内嵌资源封装，最终是 221KB 的 `EC.EC` 程序集，方法体被
Eazfuscator 风格虚拟机保护）。

1. **`plr64.dat` 引擎**
   - `EC.EC.GetE(pathE, pathS)` 原本校验 `EditionStore.xml` + RSA 签名；
     改为直接返回 `OK(0)`，并构造 `EC.Edition`：
     - `inputs=1000`、`captureInputs=1000`
     - `maximumWidth=8192`、`maximumHeight=8192`
     - `description="vMix Pro"`、`expiryDate=9999-12-31`
     - `flags="AVIRecording WMVRecording MPEGRecording MultiCorder Replay"`
     - `machineKey="VMIX-BYPASS-MK"`、`productKey="VMIX-BYPASS-0000-0000"`
     - 把引擎内部 4097 槽的 `Edition[]` 全部填成该对象（VM 保护方法靠这些槽取值）
   - `GetMK()` / `SYSGMK()` 直接返回 `VMIX-BYPASS-MK`（原实现触发 SEH）。
   - `Check()` 置空（避免联网/更新/续期检查）。
   - `GVS(135765, list, typeof(he), ...)` 改为用传入的 `he` 类型反射创建
     8 个输入分类（All/Red/Green/Orange/Purple/Aqua/Blue/Search, 枚举值
     `0..6,100`）并加入列表。原 VM 方法在当前环境返回空表，会导致
     `hd..ctor` 里 `hd.l()` `ArgumentOutOfRangeException`。
2. **`vMix64.exe`**
   - `uy.a` 中跳过 `RSACryptoServiceProvider.VerifyData` 校验（改为恒真），
     允许使用修改后的 `plr64.dat`。Cecil 重写后需把该方法头 `maxstack`
     强制改回 16，否则 `InvalidProgramException`（原 IL 有跨分支栈传值）。
   - 第 13 层引擎封装用 `Assembly.GetEntryAssembly().Location`（即
     `vMix64.exe` 自身字节）异或折叠出 64 字节密钥；重新封装 `plr64.dat`
     时必须使用**修补后**的 `vMix64.exe` 字节计算。
   - `na.b()` 置空，跳过 NV12/YV12 离屏表面能力检查（VM 显卡为
     `Red Hat VirtIO GPU DOD controller`，只支持 X8R8G8B8；否则报
     `Direct3D 9 compatible hardware required`）。
   - 反篡改延迟破坏助手全部置空为直接返回：`gzzzzzc..gzzzzzz.a()`、
     `uz/va..vi.a()`、`ozzzzzu.d()`。原逻辑会在 IL 哈希校验失败后延迟
     2–20 秒清零 `rl.a`、`szzzzzy.e`、`szzzzzy.e.i`、`rl.c`、`rl.q`、
     `VertexShader` 等，导致 Settings 约 8 秒后持续 `NullReferenceException`，
     以及点击 New 时 `uc.e()` 因 `szzzzzy.e == null` 报 `Unhandled`
     NullReferenceException（New Preset 两个下拉为空）。

## 说明

- 图形检查绕过仅用于无 3D 加速的虚拟机显示驱动；实体机可不改此点也能运行。
- 安装程序未改；重装 vMix 后重新覆盖 `patched/` 两个文件即可。

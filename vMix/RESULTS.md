# vMix 30 验证记录

验证环境：MacVisor `windows11`（Windows 11 Pro，Red Hat VirtIO GPU DOD controller，
192.168.64.254）。

## 部署

```text
C:\Program Files (x86)\vMix\vMix64.exe
  SHA-256 71233fd89f2797207f3b85cbef872e7be090104875483a9e7b04045aad88d81f

C:\Program Files (x86)\vMix\vMix.exe
  SHA-256 71233fd89f2797207f3b85cbef872e7be090104875483a9e7b04045aad88d81f

C:\Program Files (x86)\vMix\plr64.dat
  SHA-256 2a8ceb209e0f4526be234a4a144168e3a2135c23491a2a98612a5af21c316041
```

## 验收

- 启动 vMix64.exe 后不再弹出 `Registration` / `Activate` 窗口。
- 主界面正常显示，窗口标题：`vMix Pro - 30.0.0.44 x64`，默认 `1 Blank` / `2 Blank`
  输入正常渲染；状态栏 FPS 60。
- 打开 Settings：Display 页正常，无报错；About 页显示
  `vMix Pro - 30.0.0.44 x64`、Registration Key `VMIX-BYPASS-0000-0000`、
  Expiry `31 十二月 9999`、Maximum Size `8192x8192`、Inputs `1000`、
  Capture Inputs `1000`、Features `AVIRecording WMVRecording MPEGRecording MultiCorder Replay`。
- 打开 Settings 后保持超过 8 秒（越过反篡改延迟破坏），日志无
  `ProdClickTick.Error` / `DeviceLostTimer` / `Unhandled`，仅性能监控提示。
- 点击 New：`New Preset` 对话框正常加载，分辨率下拉列出 `HD 1080 (1920x1080)`，
  帧率下拉列出 `59.94p`；点击 OK 能创建新预设并返回主界面，无报错。
- 重启后等待超过 20 秒再开 Settings / New：无 `NullReferenceException`，日志无新错误。
- 日志中引擎加载正常，无 `This program has been modified` / `BadImageFormatException`。

## 过程中修掉的问题

| 现象 | 根因 | 修复 |
|---|---|---|
| `uy.a` `InvalidProgramException` | Cecil 重写把原 IL 的 `maxstack` 算成 6，但原方法跨分支传栈需 8+ | 方法头 `maxstack` 写 16 |
| 第 13 层引擎解码失败 | 该层 XOR 密钥由入口程序集自身字节折叠 | 用修补后的 `vMix64.exe` 字节重算 |
| `hd.l()` `ArgumentOutOfRangeException` | 引擎 VM 的 `GVS(135765,...)` 返回空分类表 | `EC.EC.GVS` 直接反射填充 8 个 `he` 分类 |
| `Direct3D 9 compatible hardware required` | VirtIO DOD 显卡不支持 NV12/YV12 离屏表面 | `na.b()` 置空，跳过能力探测 |
| 打开 Settings 约 8 秒后 `kk.b` / `frmmain.zzu` / `qzzzzzc.b/f` 持续 `NullReferenceException` | 反篡改检查：`lzzzzg.a() != fzzx.a()`（IL 哈希）后调用 `gzzzzzc.a()`，线程池延迟 8 秒执行 `rl.a = null` | `gzzzzzc.a()` 置空，直接返回 |
| 点 New 时 `New Preset` 下拉为空并报 `Unhandled NullReferenceException` | 多处 IL 哈希校验失败调用延迟破坏助手：`gzzzzzg.a()` 4 秒后 `szzzzzy.e = null`，`uz/va..vi.a()` 也会置空引擎；`ozzzzzu.d()` 20 秒后清 `VertexShader` | 全部 `gzzzzzc..gzzzzzz.a()`、`uz/va..vi.a()`、`ozzzzzu.d()` 置空为直接返回；重算第 13 层密钥并重打 `plr64.dat` |

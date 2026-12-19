<div align="center">

<pre>
 █████╗ ██████╗ ██████╗ ███████╗
██╔══██╗██╔══██╗██╔══██╗██╔════╝
███████║██████╔╝██████╔╝███████╗
██╔══██║██╔═══╝ ██╔═══╝ ╚════██║
██║  ██║██║     ██║     ███████║
╚═╝  ╚═╝╚═╝     ╚═╝     ╚══════╝
</pre>

`REVERSE ENGINEERING` · `PATCH` · `VERIFY`

![shell](https://img.shields.io/badge/root%40zerx--lab-0b0f14?style=for-the-badge&label=%3E_&labelColor=00c853)
![platform](https://img.shields.io/badge/platform-macOS-111827?style=for-the-badge&labelColor=1f2937&logo=apple&logoColor=white)
![targets](https://img.shields.io/badge/targets-02-2563eb?style=for-the-badge&labelColor=111827)
![status](https://img.shields.io/badge/status-VERIFIED-16a34a?style=for-the-badge&labelColor=111827)

<sub><code>0x5A 0x65 0x72 0x78</code> · one target = one directory · <code>~/apps</code></sub>

</div>

## Targets

| Directory | Target | Version | Status |
|---|---|---|---|
| [MacVisor/](MacVisor/) | MacVisor | `27.2.2` | `VERIFIED` 2026-12-16 |
| [GoEmail/](GoEmail/) | GotEmail | `1.6.6` | `VERIFIED` 2026-12-16 |
| [vMix/](vMix/) | vMix | `30.0.0.44` | `VERIFIED` 2026-12-17 |
| [IDM/](IDM/) | Internet Download Manager | `6.43b20` | `VERIFIED` 2026-12-17 |

- [MacVisor/README.md](MacVisor/README.md) — usage, patches, limits, restore
- [MacVisor/RESULTS.md](MacVisor/RESULTS.md) — verification output
- [GoEmail/README.md](GoEmail/README.md) — 首次启动付费激活绕过、patch/verify/restore
- [GoEmail/RESULTS.md](GoEmail/RESULTS.md) — verification output
- [vMix/README.md](vMix/README.md) — 40K/Pro 激活绕过、引擎解密与补丁点
- [vMix/RESULTS.md](vMix/RESULTS.md) — 虚拟机验收记录
- [IDM/README.md](IDM/README.md) — 启动序列号校验逆向、Windows 注册表写入脚本
- [IDM/RESULTS.md](IDM/RESULTS.md) — 虚拟机重装与破解验收记录
- [xianyu/README.md](xianyu/README.md) — 闲鱼商品文案、商品图与上架策略（每个软件一个独立目录）

## Quick start

```sh
cd MacVisor
python3 patch_macvisor.py     # apply / re-apply patch
./verify.sh                   # read-only check
```

GotEmail（首次启动付费激活绕过，先退出 GotEmail；无需 Apple 开发者证书）：

```sh
cd GoEmail
python3 patch_gotemail.py     # apply / re-apply patch
./verify.sh                   # read-only check
```

Quit MacVisor before patching. No Apple developer identity needed:

```sh
python3 patch_macvisor.py --sign-identity -
```

VM net failure (`VMNET_FAILURE`): `./fix-network.sh`.

IDM（Windows 11 虚拟机，双击 `crack_idm.bat`；无需管理员权限、无需联网）：

```text
IDM\crack_idm.bat
```

## Layout

```text
apps/
├── README.md
└── <App>/
    ├── README.md        # usage, patch logic, edge cases
    ├── RESULTS.md       # verification log
    ├── backup/          # original binaries and configs
    └── *.sh *.py        # patch / verify / repair scripts
```

New target: create `apps/<App>/`, write its `README.md`, add one row to `Targets`. Keep backups inside that directory.

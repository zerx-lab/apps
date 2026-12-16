# 关键结果

验证时间：2026-12-16。App 真实路径 `/Applications/MacVisor.app`，Dock 名称为 `MacVisor`。

## 许可

命令：

```bash
/Applications/MacVisor.app/Contents/Helpers/macvisor-cli license --json
```

结果：

```json
{
  "ok": true,
  "result": {
    "checkDue": false,
    "clockTampered": false,
    "deactivationPending": false,
    "isEntitled": true,
    "lastValidatedAt": "2026-12-15T23:11:33.000Z",
    "leaseExpiresAt": "2100-01-01T00:00:00.000Z",
    "licenseExpiresAt": "2100-01-01T00:00:00.000Z",
    "phase": "licensed",
    "recheckPending": false,
    "source": "keyserver",
    "supportID": "e287b71c6066161ae02fbb4dc97c7ee48d4158767a1d5d446dc82e4ccc6639c9",
    "tier": "one-time",
    "trialFeaturesPaused": false
  }
}
```

## SMAppService

命令：

```bash
/Applications/MacVisor.app/Contents/MacOS/mvzPatchRegister status
```

结果：

```text
service: SMAppServiceStatus(rawValue: 1) daemon: SMAppServiceStatus(rawValue: 0)
```

`1` 为 enabled，`0` 为 not registered；AdminHelper 故意停用。

## 签名

命令：

```bash
codesign --verify --strict --verbose=2 /Applications/MacVisor.app
```

结果：

```text
/Applications/MacVisor.app: valid on disk
/Applications/MacVisor.app: satisfies its Designated Requirement
```

## 进程

```text
/Applications/MacVisor.app/Contents/MacOS/MacVisor
/Applications/MacVisor.app/Contents/Helpers/MacVisorService
/Applications/MacVisor.app/Contents/Helpers/MacVisorNetworkHost.app/Contents/MacOS/MacVisorNetworkHost
```

## 一次性验收

```bash
cd /Users/zero/Desktop/code/zerx-lab/apps/MacVisor
./verify.sh
```

# Windows 上的运维

Linux 脚本需要替代：

| Linux | Windows |
|---|---|
| systemd 服务 | `nssm` 注册 AstrBot / NapCat 为服务 |
| cron / timer | 任务计划程序 |
| bash 脚本 | PowerShell（或装 Git Bash 直接跑 .sh） |

## health.ps1

```powershell
$ErrorActionPreference = "SilentlyContinue"
function Test-OneBot {
  try { (Invoke-RestMethod "http://127.0.0.1:3000/get_login_info" -TimeoutSec 6).status -eq "ok" }
  catch { $false }
}
if (-not (Test-OneBot)) {
  Restart-Service -Name "NapCat"
  Start-Sleep -Seconds 120
  if (-not (Test-OneBot)) { Restart-Service -Name "AstrBot" }
}
```

任务计划程序：每 15 分钟运行一次。

## 备份

```powershell
$d = "D:\qqbot-backups"; New-Item -ItemType Directory -Force $d | Out-Null
Compress-Archive -Path "D:\AstrBot\data\plugins" -DestinationPath "$d\plugins-$(Get-Date -f yyyyMMdd_HHmm).zip" -Force
Get-ChildItem "$d\plugins-*.zip" | Sort-Object LastWriteTime -Desc | Select-Object -Skip 7 | Remove-Item
```

## 注意

- 笔记本**合盖会断**：电源设置改成「合盖不睡眠」
- Windows 版 NapCat 有托盘，注意别被误关

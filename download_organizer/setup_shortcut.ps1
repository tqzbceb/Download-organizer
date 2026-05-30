$ErrorActionPreference = "SilentlyContinue"

$startMenu = [Environment]::GetFolderPath("StartMenu") + "\Programs\下载分类助手"
New-Item -ItemType Directory -Path $startMenu -Force | Out-Null

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$iconFile = "$scriptDir\app_icon.ico"
$mainPy = "$scriptDir\main.py"

$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut("$startMenu\下载分类助手.lnk")
$sc.TargetPath = (Get-Command pythonw).Source
$sc.Arguments = "`"$mainPy`" --tray"
$sc.WorkingDirectory = $scriptDir
$sc.IconLocation = $iconFile
$sc.WindowStyle = 7
$sc.Save()

Write-Host "Shortcut created: $startMenu\下载分类助手.lnk"

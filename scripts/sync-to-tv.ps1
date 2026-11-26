<#
  把电影库里的原始文件经 ADB（Wi-Fi）推到插在电视上的硬盘，电视用 Kodi 本地播放原画。
  - 只读电影库，不改不删任何源文件；电视硬盘上只新增，不删除。
  - 远端已有同名同大小的文件就跳过，所以可以反复运行、中断后重跑（被中断的那个文件会重传）。
  - Wi-Fi 实测约 5 MB/s：60 GB 的片子大约 3.5 小时。电视需保持开机。

  用法：
    .\scripts\sync-to-tv.ps1                    # 同步整个电影库里电视硬盘上没有的
    .\scripts\sync-to-tv.ps1 -Name Titanic      # 只同步文件夹名含 Titanic 的
    .\scripts\sync-to-tv.ps1 -WhatIf            # 只列出会传什么
#>
param(
    [string]$Source = 'Z:\LER-MEDIA\media\movies',
    [string]$Name   = '',
    [string]$Tv     = '192.168.1.100:5555',
    [string]$Volume = '98B20D8BB20D6ED6',
    [switch]$WhatIf
)

$ErrorActionPreference = 'Stop'
$adb = Join-Path $PSScriptRoot '..\installers\platform-tools-dl\platform-tools\adb.exe'
$log = Join-Path $PSScriptRoot '..\reports\sync-to-tv.log'
function Log($m) { $l = '{0:yyyy-MM-dd HH:mm:ss} {1}' -f (Get-Date), $m; $l; Add-Content -Path $log -Value $l -Encoding UTF8 }
function Q($s) { "'" + ($s -replace "'", "'\''") + "'" }   # 远端 shell 单引号转义

& $adb connect $Tv | Out-Null
if (-not ((& $adb devices) -match ([regex]::Escape($Tv) + '\s+device'))) { throw "连不上电视 $Tv（电视开着吗？ADB 调试开着吗？）" }
$root = "/storage/$Volume"
if ((& $adb -s $Tv shell "[ -d $root ] && echo ok") -ne 'ok') { throw "电视上没有硬盘 $Volume（没插或没挂载）" }

# 电影库里既有「一部一个文件夹」的，也有直接放在根目录的单文件，两种都算。
$items = Get-ChildItem $Source | Where-Object { -not $Name -or $_.Name -like "*$Name*" }
foreach ($d in $items) {
    foreach ($f in $(if ($d.PSIsContainer) { Get-ChildItem $d.FullName -File -Recurse } else { $d })) {
        $rel    = $f.FullName.Substring($Source.Length).TrimStart('\') -replace '\\', '/'
        $remote = "$root/$rel"
        $have   = (& $adb -s $Tv shell "stat -c %s $(Q $remote) 2>/dev/null") -as [long]
        if ($have -eq $f.Length) { Log "skip  $rel"; continue }
        $free = ((& $adb -s $Tv shell "df -k $root | tail -1") -split '\s+')[3] -as [long]
        if ($free * 1KB -lt $f.Length + 1GB) { Log "FULL  $rel（电视硬盘空间不足）"; continue }
        if ($WhatIf) { Log ("would push {0}  ({1:N1} GB)" -f $rel, ($f.Length / 1GB)); continue }

        & $adb -s $Tv shell "mkdir -p $(Q (Split-Path $remote -Parent).Replace('\','/'))" | Out-Null
        $ok = $false
        foreach ($try in 1..3) {
            Log ("push  {0}  ({1:N1} GB) 第 {2} 次" -f $rel, ($f.Length / 1GB), $try)
            & $adb -s $Tv push -Z $f.FullName $remote 2>&1 | Select-Object -Last 1 | ForEach-Object { Log "      $_" }
            $have = (& $adb -s $Tv shell "stat -c %s $(Q $remote) 2>/dev/null") -as [long]
            if ($have -eq $f.Length) { $ok = $true; break }
            Start-Sleep 20; & $adb connect $Tv | Out-Null
        }
        Log ($(if ($ok) { 'done  ' } else { 'FAIL  ' }) + $rel)
    }
}

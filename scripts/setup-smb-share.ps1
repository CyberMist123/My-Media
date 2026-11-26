<#
  只读 SMB 共享：把现有媒体目录共享给电视上的 Kodi。
  - 不移动、不复制任何文件；共享权限只有 Read。
  - 只用 SMB2/3（发现 SMB1 开着就中止）。
  - 防火墙只对「专用」网络、本地子网放行 TCP 445，不动系统自带规则。
  - 专用本地账户 kodi（不加入 Users 组，不出现在登录界面）。密码由你现场输入，不落盘。

  用法（管理员 PowerShell）：
    .\scripts\setup-smb-share.ps1            # 创建
    .\scripts\setup-smb-share.ps1 -Remove    # 撤销（删共享、防火墙规则、kodi 账户）
#>
param([switch]$Remove)

$ErrorActionPreference = 'Stop'
$ShareName = 'Media'
$SharePath = 'Z:\LER-MEDIA\media'
$User      = 'kodi'
$RuleName  = 'My Media SMB (LAN only)'

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
         ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw '请在「管理员」PowerShell 里运行。' }

if ($Remove) {
    Get-SmbShare -Name $ShareName -ErrorAction SilentlyContinue | Remove-SmbShare -Force
    Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Get-LocalUser -Name $User -ErrorAction SilentlyContinue | Remove-LocalUser
    '已撤销：共享、防火墙规则、kodi 账户。'
    return
}

if ((Get-SmbServerConfiguration).EnableSMB1Protocol) { throw 'SMB1 处于开启状态，中止。' }
if (-not (Test-Path $SharePath)) { throw "$SharePath 不存在（LER-MEDIA 未挂载？）" }

if (-not (Get-LocalUser -Name $User -ErrorAction SilentlyContinue)) {
    $pw = Read-Host "给只读账户 '$User' 设一个密码（稍后在电视 Kodi 里填）" -AsSecureString
    New-LocalUser -Name $User -Password $pw -PasswordNeverExpires -UserMayNotChangePassword `
        -Description 'Read-only SMB account for Kodi on the TV' | Out-Null
}

if (-not (Get-SmbShare -Name $ShareName -ErrorAction SilentlyContinue)) {
    New-SmbShare -Name $ShareName -Path $SharePath -ReadAccess "$env:COMPUTERNAME\$User" `
        -Description 'My Media (read-only, LAN)' | Out-Null
}

if (-not (Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $RuleName -Direction Inbound -Action Allow -Protocol TCP `
        -LocalPort 445 -Profile Private -RemoteAddress LocalSubnet | Out-Null
}

Get-SmbShareAccess -Name $ShareName | Format-Table Name, AccountName, AccessRight -AutoSize
$ip = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias 'WLAN', '以太网' -ErrorAction SilentlyContinue |
       Where-Object IPAddress -like '192.168.*' | Select-Object -First 1).IPAddress
"Kodi 地址:  smb://$ip/$ShareName/movies/"
"用户名:     $User      （密码为你刚才输入的）"

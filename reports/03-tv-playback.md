# 03 · 电视端 4K 原盘播放（Jellyfin / SMB / Kodi）

日期：2026-11-25。状态标记：✅ 已实测　⚠️ 已准备、待你在电视上验证　❌ 未测

## 1. 预检结果（均为实测）

| 项目 | 结果 |
|---|---|
| 电脑 | `192.168.1.103`（DESKTOP-Q05QRRK），**只连了 Wi-Fi**：5GHz 802.11ac 信道 161，信号 53%，协商速率 收 117 / 发 390 Mbps。千兆网口（Realtek GbE）未插线 |
| 电视 | `192.168.1.100`，Sony **KD-65X7500D**（2016 款 Android TV），**也是 Wi-Fi**（`ethernet_connected=false`），ping 2–77 ms 抖动明显。ADB 5555 端口未开 |
| 路由 | `192.168.1.1`，电脑和电视在同一网段、同一个 AP |
| 目标电影（库内） | The Truman Show：57.7 GB，**平均 74.8 Mbps**，HEVC Main10 4K，杜比视界 Profile 7.6（FEL，HDR10 兼容），TrueHD Atmos 7.1 + AC3 5.1 兼容轨，PGS + SRT 字幕（含简中 SRT） |
| Titanic（库外） | 91.3 GB，平均 62.5 Mbps，DV P7.6，TrueHD Atmos / DTS-HD MA / 国语 TrueHD，PGS 字幕。放在 `D:\My Media` 根目录，**不在任何 Jellyfin 库里**；LER-MEDIA 只剩 79 GB，放不进去 |
| 磁盘读取 | 两个文件本地读取都 >2 GB/s，磁盘不是瓶颈 |
| 代理 | 系统代理关闭，且 `192.168.*` 在绕过列表里，不影响局域网 |
| 防火墙 | Jellyfin 在「专用」网络已放行（当前网络是专用）；SMB 入站规则**未启用** |
| SMB | SMB1 关闭、SMB2/3 开启；除系统默认管理共享外没有任何共享 |
| Jellyfin | 12.4.0，服务正常，局域网 `http://192.168.1.103:8096` 可访问。**电视从未用 Jellyfin 客户端连过**，历史上只有 Chrome 网页端 |

### 之前为什么卡

1. 今天的 Jellyfin 日志显示播放端是 Chrome：服务器把 4K HDR 实时转成 **72 Mbps 的 H.264 SDR + 双声道 AAC**，而且没开色调映射（颜色发灰）。码率没降、画质和音轨全丢。
2. 电脑和电视都挂在同一个 5GHz AP 上，数据要在空中走两趟（电脑→路由→电视），可用吞吐大致减半。电脑发送协商速率 390 Mbps，实际 TCP 通常只有一半左右，再减半后与 75 Mbps 均值、100+ Mbps 峰值很接近，稍有波动就缓冲。**这一条是推断，尚未用电视端实测吞吐验证。**

**最值得先做的一件事：给电脑插网线到路由器。** 这样只剩电视一段无线。

## 2. 电脑端已完成

- ✅ Jellyfin 转码设置（通过 API 修改，原 `encoding.xml` 备份在 `%TEMP%\encoding.xml.bak-20261125`）：
  - `EnableTonemapping` false → **true**（转 SDR 时颜色正常）
  - `AllowHevcEncoding` false → **true**（客户端支持时用 HEVC 转码，可保留 HDR10）
  - NVENC 硬件加速本来就是开的，未改动
- ✅ NVENC 实测（Truman Show 第 40 分钟起 60 秒，Jellyfin 自带 ffmpeg 8.1.3，NVDEC 解码 + NVENC 编码）：

  | 方案 | 速度 | GPU / 编码器 / 解码器 | CPU |
  |---|---|---|---|
  | 4K HEVC 10bit HDR10 **40 Mbps** | 5.5× 实时 | 35% / 100% / 34% | ~21% |
  | 4K HEVC 10bit HDR10 **30 Mbps** | 5.5× | 38% / 100% / 35% | ~38% |
  | 4K HEVC 10bit HDR10 **20 Mbps** | 5.5× | 38% / 100% / 59% | ~29% |
  | 4K H.264 SDR + tonemap_cuda 30 Mbps | 4.0× | 46% / 100% / 34% | ~15% |

  转码能力绰绰有余。日志里旧的 PGS 字幕烧录转码也有 7.85×，字幕烧录不是性能问题，但会强制转码——想原画播放就用 SRT 或让客户端自己渲染 PGS。
- ⚠️ SMB 共享脚本 `scripts/setup-smb-share.ps1` 已写好并通过语法检查，**尚未执行**（需要管理员权限 + 新建账户 + 开防火墙端口，按任务书要你确认）。

## 3. 需要你做的事

### A. 电脑上（一次）

1. 管理员 PowerShell 运行（会让你输入 kodi 账户的密码）：
   ```powershell
   & 'D:\My Media\scripts\setup-smb-share.ps1'
   ```
   结果：只读共享 `\\192.168.1.103\Media` → `Z:\LER-MEDIA\media`，仅 `kodi` 账户可读，防火墙只对专用网络的本地子网放行 445。撤销：加 `-Remove`。
2. 建议：电脑插网线；在路由器里给电脑固定 IP（现在是 DHCP 的 `.103`）。

### B. 电视上：Jellyfin 官方客户端（最简单，先试这个）

1. Google Play 搜 **Jellyfin**（Jellyfin for Android TV）安装。
2. 服务器地址 `http://192.168.1.103:8096`，用户 `ler`。
3. 播放设置里把最大码率设为最高 / 自动，音频先选 AC3 兼容轨或关闭直通。
4. 播放 Truman Show，播放中在电脑打开 Jellyfin 控制台 → 活动设备，看是 **Direct Play** 还是转码及原因。
5. 若缓冲：在客户端把最大码率依次设为 40 / 30 / 20 Mbps 重试（服务器会走 NVENC）。

### C. 电视上：Kodi + SMB + 大缓存

1. 装 Kodi 21.3 Omega：Play 商店搜 Kodi；若没有或版本旧，用 U 盘侧载官方 APK `https://mirrors.kodi.tv/releases/android/arm/`（这台电视大概率是 32 位，装不上再换 `arm64-v8a`）。
2. 设置 → 左下角齿轮把级别切到 **专家**。
3. 设置 → 服务 → SMB 客户端：最小协议 **SMBv2**，最大 **SMBv3**。
4. 视频 → 文件 → 添加视频 → 浏览 → 添加网络位置：协议 Windows 网络 (SMB)，服务器 `192.168.1.103`，共享 `Media`，用户名 `kodi`，密码为你设的那个。完整地址：`smb://192.168.1.103/Media/movies/`
5. 设置 → 服务 → **缓存**：
   - 缓冲模式：缓冲所有网络文件系统（默认值，已含 SMB）
   - 内存大小：先 **128 MB**，再试 256 / 512 MB（GUI 上限 1 GB）
   - 读取系数：**自适应**（或 4×）
   - 块大小：1 MB
6. 设置 → 系统信息 → 概要看可用内存。缓存别超过可用内存的 1/3；这台 2016 款内存不大，512 MB 可能就是上限。
7. 播放时调出播放器调试信息可看缓存填充量；暂停时缓存会继续填到满。

缓存能撑多久（Truman Show 74.8 Mbps ≈ 9.35 MB/s，Kodi 把 75% 用于前向）：

| 缓存 | 前向可用 | 约等于 |
|---|---|---|
| 128 MB | 96 MB | 10 秒 |
| 256 MB | 192 MB | 20 秒 |
| 512 MB | 384 MB | 41 秒 |
| 1 GB | 768 MB | 82 秒 |

**缓存只能抹平短时波动和码率峰值。** 如果 Wi-Fi 持续吞吐低于 ~75 Mbps，缓存迟早耗尽，那时只能换网线 / 降码率转码 / U 盘。磁盘缓存（内存大小设 0）会把整个文件写进电视闪存，57 GB 不可行。

### D. 电视上：Jellyfin for Kodi（你最想要的组合）

海报墙 + 进度由 Jellyfin 管，文件由 SMB 传，Kodi 解码和缓存。

1. 先完成 C（SMB 源和缓存）。
2. Kodi 文件管理器 → 添加源 `https://kodi.jellyfin.org`；插件 → 从 zip 安装 → `repository.jellyfin.kodi.zip`；再从该仓库安装 **Jellyfin**（不是 JellyCon）。
3. 登录 `http://192.168.1.103:8096`，播放模式选 **Native (direct paths)**。
4. 在插件设置里加路径替换：`Z:\LER-MEDIA\media\` → `smb://192.168.1.103/Media/`
5. 同步「电影」库，播放一部片后回 Jellyfin 网页确认进度是否回写。

JellyCon 走 HTTP、没有路径替换，不满足"SMB 传原文件"这一条，不选。

## 4. 对比表

| 方案 | 状态 | 说明 |
|---|---|---|
| Jellyfin 原画直接播放 | ❌ 待电视端测试 | 服务器端就绪 |
| Jellyfin GPU 转码 40/30/20 Mbps | ✅ 服务器端 5.5× / ❌ 电视端未测 | 保留 4K + HDR10，丢 DV 和无损音轨 |
| Kodi + SMB 原画 | ❌ 待运行共享脚本后测 | |
| Kodi + SMB + 大缓存 | ❌ 同上 | 设置已核对 Kodi 21 源码 |
| Kodi + Jellyfin for Kodi（Native） | ❌ 同上 | 进度回写、路径替换菜单位置未在实机确认 |

电视端每项请记：首次加载时间、缓冲次数、是否 HDR、音轨。吞吐可在电脑上看（播放时运行）：

```powershell
Get-Counter '\Network Interface(*)\Bytes Sent/sec' -Continuous -SampleInterval 2 | ForEach-Object { '{0:N0} Mbps' -f (($_.CounterSamples | Measure-Object CookedValue -Maximum).Maximum * 8 / 1e6) }
```

## 5. 这台电视的硬限制（未在实机确认，按型号资料）

- 不支持杜比视界：DV Profile 7 会按 HDR10 基础层播放，画质损失很小。
- TrueHD Atmos / DTS-HD MA 无损直通需要 eARC 功放；直接用电视喇叭就选 AC3 兼容轨，或让 Kodi 解码成 PCM。
- 内置网口多为 100 Mbps：能覆盖 75 Mbps 均值，峰值靠 Kodi 缓存补，稳定性通常好于抖动的 Wi-Fi。
- 兜底：把电影拷到 exFAT/NTFS 的 USB 3.0 移动硬盘插电视，用 Kodi 本地播放。

## 5b. ADB 实测（2026-11-26，电视已开调试）

adb 在 `installers\platform-tools-dl\platform-tools\adb.exe`（Google 官方签名），连接 `192.168.1.100:5555`。

| 项目 | 实测 |
|---|---|
| 系统 | Android 9（API 28），MT5891，仅 32 位 `armeabi-v7a` |
| 内存 | 总 1.99 GB，**可用仅约 168 MB** → Kodi 缓存保持 128 MB，不要再加 |
| 存储 | /data 8.2 GB，剩 4.0 GB（磁盘缓存不可行） |
| 已装 | Kodi 21.2（Play 商店）、Jellyfin Android TV 0.20.0、Downloader |
| Kodi 设置 | SMB 最小协议 v2；缓存 128 MB / 自适应 / 块 1 MB，已生效。`sources.xml` 不存在，SMB 源尚未保存为媒体源 |
| 电视 Wi-Fi | 5GHz 信道 149，**RSSI −75 dBm**，协商速率在 30–130 Mbps 间跳动 |
| **电脑→电视真实吞吐** | adb push 150 MB × 3 次：5.2 / 4.7 / 4.6 MB/s ≈ **37–42 Mbps**（含电视闪存写入，可能略低估） |

**结论：当前 Wi-Fi 约 40 Mbps，低于 Truman Show 的 74.8 Mbps 均值，原画直放在现有无线条件下不可能流畅，任何缓存都救不了。** 出路按推荐顺序：

1. 电视插网线（100 Mbps 口，约 94 Mbps 可用，高于均值，峰值由 128 MB 缓存补）；电脑也插网线。
2. 把路由器挪近电视 / 减少遮挡，让电视 RSSI 好于 −60 dBm 后重测。
3. 无线不动：Jellyfin 客户端把最大码率设 20 Mbps，服务器 NVENC 实时转 4K HEVC HDR10（已验证 5.5×）。
4. USB 3.0 移动硬盘直插电视，Kodi 本地播放。

## 5c. 转码方案实测通过（2026-11-26 00:12）

电视 Jellyfin Android TV 0.20.0 → 设置 → Playback → Advanced playback preferences → **Max streaming bitrate = 20 Mbit/s**（原为 100）。

| 项目 | 实测 |
|---|---|
| 播放方式 | Transcode，原因：码率超限 + 音频编码不支持 |
| 视频 | 4K HEVC（NVENC），约 16.4 Mbps，**8bit SDR**（服务器做了色调映射；客户端没有申报 HDR，所以 HDR 没保留） |
| 音频 | AAC 5.1 640 kbps |
| 转码速度 | 11.1× 实时；GPU 52% / 编码器 100% / 解码器 65% |
| 网络 | 电脑发送 27–59 Mbps（客户端在预缓冲），电视 RSSI −73 dBm |
| 流畅度 | 连续 60 秒观察：播放进度前进 60 秒，无缓冲 |
| 字幕 | `…双语.chi.srt`（外挂，单轨，中文一行 + 英文一行），客户端渲染正常，不触发烧录 |
| 首次加载 | 20 秒内出画面（未精确计时） |

双语字幕由片内英文 SRT 与简中 SRT 按时间重叠合并生成，英文为时间基准。最初做的 ASS 双样式版本在该客户端只显示一种语言，已删除并换成 SRT。

## 6. 未做 / 未验证

- 电视端所有播放测试、电视可用内存、Kodi 能否装 21.3、Play 商店里的 Kodi 版本。
- 电脑↔电视的真实吞吐。
- Jellyfin Android TV 客户端与本机 Jellyfin 12.4.0 的兼容性。
- Titanic 未纳入库和共享（库盘空间不够，且未获授权移动）。

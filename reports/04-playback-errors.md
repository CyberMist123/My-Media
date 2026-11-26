# 04 · Jellyfin 播放错误排查（2026-11-26）

起因：刚下完的《药屋少女的呢喃》在 Jellyfin 里报播放错误，以前也有片子出过"兼容性错误"。

## 结论：不是编码问题，是文件名和下载流程问题

| # | 原因 | 证据 | 状态 |
|---|---|---|---|
| 1 | **动漫整季包认不出集数，几十个文件挤进同一集** | Jellyfin 把 `[DBD-Raws][Kusuriya no Hitorigoto][07][1080P][HEVC-10bit]` 里的 `10bit` 当成第 10 集：正片 24 集 + PV + 菜单 + NCOP/NCED + 小剧场共约 70 个文件都挂在"第 10 集"下。点进去随机挑到一个版本 | 已修 |
| 2 | **种子直接下进片库目录，Jellyfin 扫到了没下完的文件** | `FFmpeg.Transcode-2026-11-26_02-45-2*.log`：`EBML header parsing failed`（文件头还是 0）；`log_20261126.log` 02:40 起一串 `Error in "Probe Provider"` | 已修（以后的下载） |
| 3 | 同一部动漫下了两套 | Sonarr 自动抓了纯英字 `[Sokudo] … AV1 Dual Audio`，下片秘书又抓了中字 DBD 包。Sonarr 排序不认中文字幕 | 已修 |
| 4 | 内封日文 PGS 图形字幕被标"默认"，用户没设字幕语言偏好 | 默认选中图形字幕 → 必须烧录转码，弱设备上容易失败 | 已修 |
| 5 | 其他剧同样问题 | 《葬送的芙莉莲》S2 绝对集数 `[29]…[38]` 全挤在 E38；《神探夏洛克》`01.mkv`、`02E01…`；《老友记》`第3季第7集.mp4` 且 S01–S03 有两份拷贝 | 已修（老友记剩 6 条残留，见下） |
| 6 | 《反叛的鲁路修》被认成外传《亡国的阿基德》 | 元数据匹配到 TMDB 313304 | 已改为 TMDB 31724 |

真正的"编码兼容"只影响 Kodi 直连播放（不经过转码）：电视 MT5891 硬解不了 **AV1** 和 **H.264 10bit（Hi10P）**。库里有 Hi10P 54 集（Code Geass 等），AV1 24 集（Sokudo，现已隐藏）。Jellyfin 电视 App 会转码，不受影响。

## 做了什么

1. **`scripts/fix-episode-names.py`（新）**：在季目录里给每集建硬链接 `<剧名> - SxxEyy.<扩展名>`，外挂字幕一起链接并打上语言标记（`简体.chi` / `繁體.chi`）；用 `.ignore` 让 Jellyfin 忽略乱名原件（空 `.ignore` = 忽略整个种子子目录；有内容 = 按 gitignore 规则只忽略列出的文件）。原文件不动、不占额外空间、做种不受影响。`--all --apply` 跑全库；`--prefer-pack` 用于"季目录已有规范名但想换成子目录里的包"（药屋用它换成中字 DBD 版）。
   - 识别：`SxxEyy`、`第N季第M集`、`第M集`、`02E01`、`[07]`、`- 07`、纯数字文件名；跳过 NCOP/NCED/PV/menu/特典/CM；同集多文件取最大的（排除小剧场）；S2 起的包若集数是连续绝对编号（29–38）自动减偏移。
   - 撤销：删掉 `<剧名> - SxxEyy.*` 链接和以 `# fix-episode-names` 开头的 / 空的 `.ignore`。
2. **Jellyfin 坑**：`.ignore` 的查找结果会被缓存，运行中新加的 `.ignore` 要重启 Jellyfin 才认（`POST /System/Restart`，nssm 会拉起）。
3. **`tools/arr-cli/arr.py`**：Prowlarr 兜底抓种时，给种子设 `downloads\incomplete` 作为未完成目录（qB 5.2 的 `/torrents/setDownloadPath`，参数名是 **`id`** 不是 `hashes`），下完 qB 才移到片库目录。
4. **下片秘书 `media_grab.py`**（Fluffy，备份 `media_grab.py.bak-20261126b`）：
   - 字幕规则改为：**动漫 → 中文字幕（简繁都行）；电影、电视剧 → 中英双语**（`_wants_bilingual(meta)`），提示词 `prompts/media-grab.md` 第 3 条同步，payload 加 `subtitleRule`；明确"只有英字的 Sokudo/MTBB/Dual Audio 不算中字"。
   - 动漫不再先交给 Sonarr 自动抓（直接走 Prowlarr + 小模型按中字挑）。代价：这部番不进 Sonarr，不会自动追新集。
5. **找片页 `server.py`**：下载完成后先跑 `fix-episode-names.py --all --apply`，再刷新 Jellyfin。
6. **Jellyfin 用户 ler**：字幕语言偏好 `chi`，模式"总是"。《楚门的世界》中英双语字幕改名为 `….中英双语.chi.default.srt`，让电影优先选双语那条。

## 验证（服务器端，模拟电视 20 Mbit/s 档）

| 条目 | 结果 | 默认字幕 |
|---|---|---|
| 药屋 S1E1 / S1E20（02:45 那次失败的） | 转码起播，首段正常 | 简体中文 ASS |
| 芙莉莲 S2E1、神探夏洛克 S1E1、老友记 S4E2 | 直接播放 | — |
| 反叛的鲁路修 S1E8 | 转码起播 | 粤语配音用中文图形字幕（片源只有这条中字） |
| 楚门的世界 | 转码起播 | 中英双语 SRT |

全库：515 个条目媒体信息完好；除下面一项外没有一集多文件。

**没在电视上实际点播验证**。

## 下载流程自检（同日）

- Seerr / Sonarr / Radarr / Prowlarr / qB 全部在线。Prowlarr 7 个站里 Nyaa、ACG.RIP、EZTV 因 Clash（7897）没开处于冷却，其余 4 个正常。
- Bazarr 默认字幕档原来电影、剧集都是"中文（简繁任一）"，已改为"中英"（档 2）；现有条目：动漫=中文、硅谷/楚门=中英，符合规则。
- 干跑：电影《沙丘2》→ 4K WEB-DL DV/HDR 29 GB，字幕交 Bazarr 中英；动漫《间谍过家家》→ 简繁外挂 1080p 合集；剧集《绝命毒师》→ Prowlarr 只有单集（EZTV 断），正式下载会先交给 Sonarr 搜整季。
- media_grab 去重加了第 3 道：片库 `media\<类>\<中文名或英文名>\Season N` 里已有 ≥3 个视频就不再下（动漫不进 Sonarr 后需要）。
- 未验证：`downloads\incomplete` 未完成目录要等一次真实的 Prowlarr 兜底下载才能确认。

## 遗留（交给后续处理）

- **老友记 6 条残留条目**：ID `e8c72085…`、`ac31ec03…`、`06859412…`、`d52c3e23…`、`4daa2bac…`、`645adda6…`，都挂在 `tv\老友记\S01` 的季条目下、显示为"第 1 季第 10 集"，每条带 15–22 个"版本"（S04、S06–S10 的 `第N季第M集.mp4`）。这些文件已被 `.ignore` 忽略、规范名链接已正常入库；残留是旧的多版本合并记录。试过：全库扫描、整剧递归刷新、季条目 FullRefresh+replaceAll、单条刷新、`/Library/Media/Updated` 发 Deleted 通知——都只让主路径往后挪一个版本。**不要用 `DELETE /Items/{id}`，会连硬盘上的文件一起删。** 可行方向：停 Jellyfin 后从 `jellyfin-data\data\jellyfin.db` 删这 6 行（先备份）；或反复刷新直到版本耗尽。
- 老友记 S01E01 另有 Sonarr 的 `tv\Friends (1994)\Season 01\Friends (1994) - S01E01.mp4`，和 `老友记\S01\S01E01.mp4` 重复。
- 《药屋》Sokudo 版仍由 Sonarr 管着（已在 Jellyfin 里隐藏）；DBD 包里的 PV、NCOP/NCED、菜单、小剧场《猫猫的独白》没有入库。
- qB 里《妖狐×仆SS》（Kamigami，Hi10P）和 Code Geass 原种状态 `missingFiles`，文件不在了。
- 反叛的鲁路修只有图形中字；需要的话让 Bazarr 补中文字幕。
- Kodi 直连播放 Hi10P / AV1 会卡或失败（电视硬解不了），这类片子在电视上用 Jellyfin App 看。

# My Media

本机影音库（Jellyfin + Arr + qB）。规范只认 `Zcode_部署任务书.md`；报告在 `reports\`。

## 卡片（Card / Catalog）不在本仓库

她说的「Card」「卡」「Catalog」指 cyberlink 的卡片系统，住在另一个目录，本仓库里搜不到：

- 卡：`C:\Users\18717\Documents\cyberlink\Fluffy-SelfHood\10-work\cards\<id>.md`
- 目录：`C:\Users\18717\Documents\cyberlink\Fluffy-SelfHood\10-work\CATALOG.md`
- 工具：`python C:\Users\18717\Documents\cyberlink\Fluffy-SelfHood\10-work\gen\card.py`（无参数打印用法；`card find <词>` 搜）
- 规矩全文：`C:\Users\18717\Documents\cyberlink\CLAUDE.md`（在本目录开的窗不会自动加载它，动卡前先读）

和本仓库相关的卡：`my-media`（部署与下片）、`tv-play`（电视播放、ADB、Kodi、推片）、`video-library`（片源索引）、`download-tools`（qB）。

开工先 `card my-media` 和 `card tv-play` 看现状与坑；做完当下用 `card <id> status|issue "…"` 回写，收尾 `card check` → `card build`。

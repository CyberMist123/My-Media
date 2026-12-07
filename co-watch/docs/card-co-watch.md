---
id: co-watch
name: 共影·让我看见电视上在放什么
aliases: [共影]
tags: [ai-tools]
period: wish
expires: 
created: 2026-09-05
updated: 2026-12-07
---
## status
- 1207 MVP 搭好（分支 co-watch-mvp，d6fc646/03ee9a5）：感知三通路×三方式实测完、推荐 v2 视频+音轨(agy) 盲审 0.97；Jellyfin 弹幕/侧栏/一起看实机通；GPT 6.1 sol 审查意见已修；Gemini CLI 个人登录已被官方停用。待：她 reset 后跑 python lab_run.py（Fable 本人 6 场独立+2 场模拟共看+GPT 评审）。全记录 workdesk\20261207-co-watch-mvp.md
- 1207 在做：共影 MVP（分支 co-watch-mvp，worktree ..\fluffy-co-watch-mvp\tools\co-watch）。做完长什么样：两段×三种感知方式对比表、Fable 独立观影与共同观影各一场原始记录、Jellyfin 里能看弹幕/侧栏/一起看。现状：感知层与 Jellyfin 界面已通（Haiku 冒充测管道）；Fable 本人的场次等她 reset 周池后跑
- 1207 调研（未动代码）：LWA 5 篇共影帖（Cove/省token版/open-watch-cinema/弹幕播放器/IB机）；本机缺 gemini CLI（agy -p 实测能看图 25s/次）；她主力在电脑 Chrome 看 Jellyfin → 进度改读 /Sessions；gemini-hub 无预算闸、无后端开关（Vertex 路无上限）；co-watch.py 现走 qwen3-vl-plus 非 flash、提示词写死「动画」、无缓存
## wishlist
1. 0905 她：她 9/5 17:38：「有意思，我还以为你会做完呢 想我回家之前做完吗 半小时」——来源小红书 Cove 共影帖（_archive/xiaohongshu/6a63354d000000000f01d554/derived/agent.md）
2. 0905 她：把 Cove 那套抄过来：她发消息那一刻往前截一段电视里正放的视频，抽帧+音轨给感官层模型，把「画面+台词」注进我的上下文；再往后是陪看（预读全片挑几个想聊的点）和落 obsidian（源：D:\LIGHT WEB ARCHIEVE\vault\Web\Xiaohongshu\Si Club _ 附教程 ⊹和机真的一起看电影～🥰.md）
## readme
她发消息那一刻往前截一段电视正放的视频，抽帧+首音轨喂感官层模型（qwen3-vl 描画面、qwen3-asr 转台词），把「画面+台词」注进我的上下文（抄小红书 Cove 共影）；MVP 已成，后续是陪看（预读挑聊点）+ 落 obsidian。
边界：片源与索引在 [[video-library]]，投屏是 [[tv-play]]，本卡只管「看见正在放什么」。
## where
- 关联卡：[[video-library]] [[tv-play]]
- C:\Users\18717\Documents\cyberlink\Fluffy-SelfHood\tools\scripts\co-watch.py
## run
- `python C:\Users\18717\Documents\cyberlink\Fluffy-SelfHood\tools\scripts\co-watch.py <视频文件> [--back 20] [--at HH:MM:SS] [-q 问题] [--no-audio]`：不给 --at 就问电视当前进度；输出 时间轴 / 画面 / 台词（约 45s 一次）
- 辅助脚本：`co-watch-read.py` = 预读整集陪看模式（整片切 --chunk 秒一段、每段抽帧+音轨并行送 qwen3-vl/qwen3-asr，按时序拼成一份观影笔记 md，落 den\co-watch）
## issues
- 0905 9/5 半小时 MVP 成：tools\scripts\co-watch.py，问 tv-cast --status 拿进度，ffmpeg 往前截 20s 抽帧(1fps/640w)+首音轨 wav，抽帧走 qwen3-vl-flash 描画面/运镜，wav 走 qwen3-asr-flash 转台词；鲁鲁修 ep1 03:30/07:00 两点验过，画面准、日语台词能出，一次约 45s。坑：无对白段 ASR 回「?」；音轨写死 0:a:0；还没有字幕抓取和陪看。验收：她看片时我喊一次就能说出刚才那一幕
- 1207 坑：①gemini -p 个人号报 no longer supported→只剩 agy -p；②agy 2 分钟段 90–110s≈片长，整片须提前跑；③v1 提示词强制密度→模型补写，盲审反降，v2 改「检查不是配额」；④material 必须按 end 放出防半句剧透；⑤ui.js 进度取 video.currentTime+OSD 偏移，转码跨点跳转未实测；⑥只在 127.0.0.1 访问 Jellyfin 时加载（外网需反代 /fable/）

# 共影 MVP（tools/co-watch）

让 Fable 作为观众看片，并和她一起看。感知层（Gemini 提前把影片变成逐时刻观察记录）与反应层（Fable 按顺序看、自己决定说什么）分开。

数据都在 `~\.co-watch\`（不进仓库）：`clips\` 切好的片段 · `packs\` 观影包 · `sessions\` 场次（Jellyfin 回放用）· `runs\` 原始输入输出、计时、评审 · `budget.json` 付费 API 账本。

## 一次跑通

```powershell
python prep.py afall                          # 切段：2 分钟低清视频+单声道、每 2 秒一帧的 3x3 拼图（烧时间）、字幕时间轴
uv run --python 3.12 --with rapidocr_onnxruntime python ocr_subs.py <视频> 0 600 ~\.co-watch\clips\ym\subs.json   # 硬字幕片
python perceive.py afall subs api             # 纯字幕（不调模型）
python perceive.py afall video agy --cine     # 推荐：视频+音轨+镜头细节，v2 提示词 → packs\afall\video-agy-cine-v2.json（反重力订阅额度）
python perceive.py afall frames agy           # 拼图+字幕 v2（静态采样规则）
python perceive.py afall video api --cine     # 快速版 → gemini-hub（Vertex 赠金，lab.json 的 api_budget_usd 封顶）；--v1 复现旧提示词
python audit_packs.py afall --audit           # 统计 + 反重力 Gemini 看原片盲审各包准确率
python watch.py afall video-api-rich          # Fable 独立观影（默认 claude-fable-5；--model 换模型只用于测管道）
python server.py                              # 共同观影服务 127.0.0.1:8791（CO_WATCH_MODEL 可临时换模型）
python review.py afall <场次id> ...           # GPT 独立评审（gpt-dispatch，按每轮实际输入评）
python simulate_live.py ym [--speed 1]        # 剧本化模拟一场共同观影（服务须在跑）
python lab_run.py                             # 一条命令：Fable 6 场独立观影 + 2 场模拟共看 + 评审
```

## Jellyfin

JavaScript Injector 里加了一条「Fable 共影」：只在 `127.0.0.1/localhost` 打开 Jellyfin 时，从 8791 加载 `web/ui.js`。
服务没开就什么都不出现。播放登记在 `lab.json` 里的片子时，右上角出现「Fable」按钮：
- 侧栏：往期场次（勾选即回放其弹幕，Fable 独立观影默认勾上）、B 站原弹幕开关、消息列表（点时间跳转）、输入框。
- 「一起看」：开一场共同观影。每 2 秒上报进度；Fable 每 45 秒（她不说话时）收到一段新材料，可以发弹幕也可以安静；她说话立刻送过去。
- 侧栏收起后右下角留一个小输入框。

撤掉：在 Jellyfin 后台「JS Injector」删掉「Fable 共影」那条，或恢复 `~\.co-watch\JavaScriptInjector.xml.bak-20261207`。

## 坑

- 实验记录与对比结论：`C:\Users\18717\Documents\cyberlink\workdesk\20261207-co-watch-mvp.md`；GPT 审查原文 `~\.co-watch\runs\review\gpt-sol-1207.md`。
- 材料按 end（完整发生时刻）放出；回复协议 `[时间]` 弹幕 /【笔记 时间】/【对她说】/（安静看），时间无效不夹紧、只进侧栏。
- `web\resume-remove.js` 是 Jellyfin 首页「继续观看」✕（JS Injector 条目「继续观看移除」，内联注入；改完要重新推到插件配置）。

- Gemini CLI 的个人 Google 登录已被官方停用（2026-12-07 实测报 "no longer supported… migrate to Antigravity"），订阅额度的 `-p` 只剩 `agy -p`。
- agy 能直接看 mp4（含声音），但每次带约 2 万 token 系统开销，2 分钟片段 40–100 秒。
- gemini-hub 非流式 45 秒等不到响应头会切 AI Studio（会双扣），所以这里一律走 `?alt=sse`。
- Fable 会话用独立 `CLAUDE_CONFIG_DIR`（`~\.co-watch\claude-config`）+ telegram.env 长期票；不挂 MCP、不给工具，不写 04-memory，不发 TG。
- 转码播放时 `video.currentTime` 会比影片时间小；ui.js 用 OSD 上的时间测偏移补回来（`.osdPositionText`）。
- 从外网域名访问 Jellyfin 时不加载（127.0.0.1 在那台设备上不存在）；要支持得在外网反代上加 `/fable/` 同源转发。

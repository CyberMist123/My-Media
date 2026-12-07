# 共影（co-watch）MVP —— 给评审看的入口

让 AI 伴侣 Fable 成为电影的观看者和共同活动的参与者：感知层（Gemini 提前把影片变成带时间戳的逐时刻观察）与反应层（Fable 按顺序看、自己决定说什么；和她一起看时按她的实际播放进度增量拿材料）分离，显示在本机 Jellyfin 网页播放器上（弹幕 + 侧栏）。

**状态（2026-12-08）**：感知层三通路 × 三种方式已实测对比；Jellyfin 弹幕/侧栏/一起看实机跑通；GPT 6.1 sol 第一轮审查意见已修；**Fable 本人的观影场次还没跑**（她的周额度当时用到 93%，她说先搭好）。所有反应层的场次都是 claude-haiku-5-5 冒充 Fable 测管道，只能看机制，不能看 Fable 的表现。

## 先读这些
| 文件 | 是什么 |
|---|---|
| [docs/spec-20261207.md](docs/spec-20261207.md) | 她的原始任务书（原文） |
| [docs/report-20261207.md](docs/report-20261207.md) | 实验记录：通路、三种感知方式对比、整集测试、修复清单、下一步问题 |
| [docs/model-comparison-20261208.md](docs/model-comparison-20261208.md) | 换模型对比（3.8 Flash / 3.5、3.1 Flash-Lite / Gemini 4 Neon、Hydrogen）与价格核对 |
| [docs/references.md](docs/references.md) | 8 个参考仓库：各借了什么、许可证、两轮研读结论 |
| [code/README.md](code/README.md) | 代码入口与用法 |
| [data/runs/review/gpt-sol-1207.md](data/runs/review/gpt-sol-1207.md) | GPT 6.1 sol（medium）第一轮审查原文（及其任务书 `gpt-sol-brief-1207.md`） |
| [docs/card-co-watch.md](docs/card-co-watch.md) | 本机功能卡（现状、坑） |

## 目录
- `code/`：全部代码（与本机 `Fluffy-SelfHood` 仓库分支 `co-watch-mvp` 的 `tools/co-watch/` 同步）。`perceive.py` 感知（提示词 v2 在 `PROMPT_V2` / `CINE_V2` / `FRAMES_V2`）；`fable.py` 反应层会话与 `WATCH_BRIEF`（Fable 观影提示）、材料格式、回复解析；`watch.py` 独立观影；`server.py` 共同观影服务；`web/ui.js` Jellyfin 注入界面；`web/resume-remove.js` 首页「继续观看」✕；`audit_packs.py` 盲审；`review.py` 评审；`simulate_live.py` 剧本化模拟共同观影；`lab_run.py` 一键实验。
- `data/packs/<片段>/<变体>.json`：观影包（ym = 是，大臣 S01E01 0–10 分；afall = 坠落的审判 1:27:00–1:37:30；sv104 = 硅谷 S01E04 整集）。变体名 = 方式-通路[-rich][-cine][-v2][-模型]。
- `data/runs/perceive/<片段>/<变体>/NN-prompt.txt | NN-raw.txt`：每段送给 Gemini 的提示词与模型原始输出。
- `data/runs/audit/<片段>.json`：统计 + 盲审逐条判词。`data/budget.json`：付费 API 账本（上限 $3，已花约 $1.6）。
- `data/sessions/_smoke/`、`data/runs/live-*.jsonl`、`data/runs/watch/*/turns.jsonl`、`data/server.log`：Haiku 冒充的管道测试场次（逐轮实际输入、原始回复、耗时）。
- `data/subs/`：三段的字幕时间轴（感知输入）。坠落的审判的外挂中文字幕原本整片晚 31.3 秒，已修正后重生成。
- `transcripts/`：对话原始记录（Claude Code 导出）。`main-session/` 是这次的主对话 + 子代理记录；`sub-doctor-session/` 是顺带修字幕时间轴的另一会话。已脱敏：邮箱、小红书链接参数、几处私人文件名；一个读过她私人记忆导出文件的子代理记录（Fable 无头调用调研）未上传，其结论在主对话里。
- `refs/`：参考仓库（git submodule，钉在研读时的提交；未复制代码）。

## 想请评审重点看
1. Fable 的观影提示（`code/fable.py` 的 `WATCH_BRIEF`）与材料格式，是否会把她带成影评腔或逐条点评；在不另造人格的前提下怎么改。
2. 感知提示词 v2（`code/perceive.py`）与观影包质量：对照 `data/runs/perceive` 原始输出和 `data/runs/audit` 判词。
3. 共同观影的时序、防剧透、拖动/暂停/失败处理（`code/server.py`、`code/web/ui.js`）。
4. 下一步的方向取舍（待她决定）：要不要让 Fable 自己看几张图（按事件挑帧的经济档分镜 +「给 Fable 看一眼」），代价是吃 Fable 的额度；还是先做不花 Fable 额度的改进（按事件挑帧、跨场次小本本、拖动时打断生成、区分真安静与漏记）。详见 `docs/references.md` 末节。

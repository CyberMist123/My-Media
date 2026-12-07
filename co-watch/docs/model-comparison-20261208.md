# 换模型对比（2026-12-08）

同一个 v2 提示词（视频+音轨+镜头细节），两段各约 10 分钟，同一轮盲审。

盲审 = 反重力上的 Gemini 4 Neon medium 看原片，逐条判各包抽样的非台词观察（对=1、部分=0.5）。**局限**：裁判与 Neon 同家族，可能偏宽；每包只抽 20–36 条，同一包重审会差 ±0.1；不审台词，不审漏记。只看大差距。原始判词：`data/runs/audit/<片段>.json`。

| 模型 | 通路 | 是，大臣 | 坠落的审判 | 条数/10 分钟 | 每 2 分钟片段耗时 | 每 10 分钟花费 |
|---|---|---|---|---|---|---|
| Gemini 4 Neon low | 反重力（订阅周池） | 0.97 | 0.96 | 约 270 | 90–107 秒 | 约 25 万 token（订阅） |
| Gemini 4 Hydrogen low | 反重力（订阅周池） | 0.94 | 0.89 | 195–240 | 48–64 秒 | 约 20–23 万 token（订阅） |
| Gemini 3.8 Flash | API（Vertex 赠金） | 0.88 | 0.79 | 260–330 | 33–38 秒 | $0.12 |
| Gemini 3.5 Flash-Lite | API | 0.90 | 0.74 | 约 115 | 6–9 秒 | $0.04 |
| Gemini 3.1 Flash-Lite | API | 0.79 | 0.65 | 约 205 | 23–32 秒 | $0.04–0.06 |

## 官方价格核对（aistudio.google.com/docs/pricing，付费层 Standard，美元/百万 token）
| 模型 | 输入 | 输出 |
|---|---|---|
| Gemini 4 Carbon | 4.00 | 20.00 |
| Gemini 4 Neon | 3.00 | 15.00 |
| **Gemini 4 Hydrogen**（Gemini 4 里最便宜，有免费层） | 1.50 | 7.50 |
| Gemini 3.8 Flash（年内价，2027-01-01 翻倍） | 0.75 | 3.75 |
| Gemini 3.5 Flash-Lite | 0.30 | 2.50 |
| **Gemini 3.1 Flash-Lite**（能看视频里最便宜；音频输入 0.50） | 0.25 | 1.50 |
| Gemini 2.5 Flash-Lite（0.10 / 0.40） | — | — |

2.5 Flash-Lite 已不可用：经 hub 请求时，回包 `modelVersion` 是 `gemini-3.5-flash-lite`（被转走了）。
Gemini 4 Argon 已弃用，12-15 起转 Carbon。反重力扣的是订阅周池，不显示每个模型扣多少，所以 Hydrogen 是否比 Neon 省周池无法直接验证；它的 token 数少 15–25%、速度快一倍是实测的。

## 读法
- 单价最低的 3.1 Flash-Lite 错得最多（坠落约 20 条里错 3–4 条），不划算。
- 3.5 Flash-Lite 极快（2 分钟片段 6–9 秒），但只记了一半，只适合「来不及预处理时的快速补位」。
- API 里最稳的是 3.8 Flash（$0.12 / 10 分钟）。
- 反重力两档都比 API 准；Hydrogen 比 Neon 快一倍、略低 3–7 分（在噪声边缘）。

## 其他实测
- `gemini -p`（Gemini CLI + 个人 Google 登录）不可用：报 "no longer supported for Gemini Code Assist for individuals… migrate to Antigravity"。
- 硅谷 S01E04 整集（28.5 分钟）：反重力 Neon 串行 27.6 分钟；API 3.8 Flash 10.5 分钟 / $0.44。
- 三种感知方式（纯字幕 / 3x3 拼图+字幕 / 视频+音轨）的对比和 v1→v2 提示词的变化见 `report-20261207.md` 第二节。

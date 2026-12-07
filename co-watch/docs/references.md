# 参考项目

都以 git submodule 挂在 `refs/`，钉在研读时的提交；没有复制代码。两轮研读的子代理原始报告在 `transcripts/main-session/`（搜「参考项目源码研读」「研读两个观影开源仓库」「Jellyfin 弹幕显示方案」「LWA 共同观影调研」）。

| 仓库 | 提交 | 许可证 | 是什么 | 我们借了什么 |
|---|---|---|---|---|
| [wynsyl1014/open-watch-cinema](https://github.com/wynsyl1014/open-watch-cinema) | af0e243 | MIT | 本地影院：本地预处理成观影包（OpenCV 按事件挑帧拼分镜、字幕、CoNeTTE 英文声音描述），AI 经 MCP 按游标领取，消息绑影片时间，历史场次重放 | 游标式增量读取、拖动版本号、消息带影片时间、往期弹幕随画面重现、5 轨弹幕思路 |
| [linzhi-524/cineisle](https://github.com/linzhi-524/cineisle) | 99aeca3 | 无许可证文件 | 两台手机同步看片的 PWA/安卓 + 给外部 AI 读房间状态的 MCP；不调模型、无提示词 | 暂未借；可借「给 AI 看一眼」截帧按钮、AI 发播放控制 |
| [Sui-IB/InternalBeyond-Mobile](https://github.com/Sui-IB/InternalBeyond-Mobile) | 99f224c | PolyForm Noncommercial | 手机端「观影室」：每条消息带隐藏的观影状态尾巴（字幕+一帧+前情梗概）、弹幕、全屏聊天、冷场主动开口上限 | 可见消息与隐藏证据分开、全屏时保留输入条、主动开口限频的思路 |
| [moonlin1213/cove-sensory-mcp](https://github.com/moonlin1213/cove-sensory-mcp) | e8e6c24 | Apache-2.0 | Cove 共影的感官层：只截播放点之前约 12 秒，低清视频+音轨给模型，带缓存/超时/字幕兜底；感知提示词强调直接观察与不确定性 | 只取播放点之前、证据会过期、感知提示词的「只报直接观察、写明不确定」 |
| [Izumiko/jellyfin-danmaku](https://github.com/Izumiko/jellyfin-danmaku) | 9967db0 | MIT | Jellyfin 弹幕脚本（弹弹play 源） | 直接取用其内联的 weizhenye/Danmaku 渲染库（`code/web/danmaku.min.js`），参考挂载与 XML 解析 |
| [chen3861229/dd-danmaku](https://github.com/chen3861229/dd-danmaku) | 2b271cb | MIT | Emby 为主的弹幕扩展 | 只参考 |
| [cxfksword/jellyfin-plugin-danmu](https://github.com/cxfksword/jellyfin-plugin-danmu) | e699371 | GPL-3.0 | Jellyfin 服务端弹幕插件 | 只参考（未装） |
| [n00bcodr/Jellyfin-JavaScript-Injector](https://github.com/n00bcodr/Jellyfin-JavaScript-Injector) | dfbb8f2 | GPL-3.0 | 本机已装的注入插件 | 用它的配置接口注入我们的加载器和「继续观看」✕ |

LWA（她的小红书收藏库）里的原始帖：Cove 共影（Si Club 附 18 页教程）、《如何让 AI 和你一起看电影（省 token 版）》、open-watch-cinema 介绍帖、弹幕播放器帖、IB 机 2.0 帖——摘要见主对话「LWA 共同观影调研」。

## 第二轮研读（12-08）的结论：下一步可改什么（按收益排）
1. **让 Fable 直接看几张图**：每轮文字材料外附少量经济档分镜（open-watch-cinema 实测一集 24 分钟动画经济档约 4 万图像 token），回复协议加【看一眼 时间】，ui.js 加「给 Fable 看一眼」。补上「感知模型认错/漏记」这一最大误差源；代价是吃 Fable 额度。**待她决定。**
2. **按事件挑帧**替换固定每 2 秒（照 open-watch-cinema `observer/worker.py` `plan_events` 与 `storyboard_selection.py`：切镜分数≥0.34、动作高峰、8 秒保底、切镜后 0.3–0.8 秒取稳定帧、清晰度/曝光/模糊打分、感知哈希去重、纯色跳过）。
3. **跨场次小本本**：人物／关系／剧情／疑问分区，同片下一场开头带上，暂停时让 Fable 整理。
4. **拖动时中断正在生成的回复**（claude CLI 的中断控制请求需实测），提示词补「别积压旧评论」「她的话可能指更早的画面」。
5. 小改：用音量实测区分真安静与漏记；包没跑完也能开场（放出到已准备的位置）；配置片头片尾跳过。
6. 可选提前量：材料提前 N 秒给 Fable、弹幕钉到它写的时刻再飘（默认关）。

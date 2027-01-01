# 参数与实现细节参考

## 1. 画面版式与字体（1080×1920）
| 元素 | 参数 |
|---|---|
| 背景 | 卡片放大至 1440×1920 后居中裁 1080 宽，GaussianBlur(60)，与宣纸色 (240,235,224) 按 0.78 混合；叠加 σ=1.8 纸纹噪点与轻暗角 |
| 顶部印章 | (62,58) 起 66×66 圆角方块，朱砂 (169,59,43)，白字楷体 26，两字上下排 |
| 主标题 | (150,50)，楷体 54，墨色 (38,36,32) |
| 副标题 | (152,116)，宋体 24，灰褐 (105,96,82) |
| 页码 | 右上右对齐 x=1018：当前页码楷体 46 朱砂，`/ NN` 宋体 22 |
| 章节分段条 | y=176，高 6px，从 x=62 起总宽 ≤600（避开右侧章节文字）；已过章节朱砂、当前章节古铜金 (184,155,94)、未到浅米 |
| 章节标签 | 右对齐 (1018,166)，楷体 26 |
| 卡片本体 | 960×1280 置于 (60,226)，圆角 14，下方投影偏移 (0,10) 高斯模糊 24 |
| 底部字幕栏 | y=1568–1920 深墨 (30,29,26)，顶部 3px 金线；左上角小标签、右上角章节名；菱形分隔符 (540,1642) |
| ASS 字幕样式 | `Microsoft YaHei`, Fontsize=40, Bold=-1, 颜色 `&H00E2F1F5`（暖白），描边 `&H00201E1B` Outline=2，`{\an5\pos(540,1758)}` 居中定位 |
| 全片进度线 | `drawbox=x=0:y=1912:w='trunc(1080*min(t,TOTAL)/TOTAL)':h=8:color=0xB89B5E:t=fill` |

- 字体路径优先级：楷体 `STKAITI.TTF` → `simkai.ttf`；宋体 `simsun.ttc`；黑体 `msyh.ttc`。若在无对应字体环境运行，脚本回退系统可用字体。

## 2. edge-tts 要点
- **必须显式传 `boundary="WordBoundary"`**：edge-tts 7.x 默认 `boundary='SentenceBoundary'`，不显式指定时返回的事件流里没有 `WordBoundary`，会导致字幕时间戳列表为空。
- 事件字段：`offset` 与 `duration` 单位为 100 纳秒刻度，除以 `10_000_000` 得到秒。
- 中文 `WordBoundary` 的 `text` 通常按词/字切分且**不含标点**（如 `'黄生允'`、`'修'`、`'借书'`）。`build_video_assets.py` 会把词 token 映射回原文 cursor 位置，恢复标点并插值标点处时间，再按标点分句。
- 字幕分组：相邻短句合并至 ≤22 个非标点字符；超过 14 字时优先在靠近中点的逗号/顿号/冒号处用 `\N` 折成两行。相邻字幕结束时间做 -0.04s 间隔避让，避免闪叠。
- 常用音色：`zh-CN-YunjianNeural`（文史男声，+20%~+22% 自然）、`zh-CN-YunxiNeural`（年轻男声）、`zh-CN-XiaoyiNeural`（清亮女声，+15% 左右）。

## 3. 时间轴与低内存 ffmpeg 合成
- 常量：转场 `T=0.5s`，每页前导静音 `LEAD=0.55s`（大于 T，保证跨页配音不与转场重叠），页尾静音 `TAIL=1.0s`（最后一页 2.8s 供尾奏淡出）。
- 每页总时长量化为整帧：`D_i = round((LEAD + voice_dur + tail)*30)/30`。
- 第 i+1 页转场起点（全局）：`start_{i+1} = start_i + D_i - T`，`start_0 = 0`。总时长 `total = start_{last} + D_last`。
- 旁白第 i 段放在 `mix` 时间轴的 `start_i + LEAD` 处，字幕时间同理加上该偏移，保证声画字幕三者毫秒级对齐。

### 为什么拆成 solo + trans 再 concat
- 若把 20 路 `-loop 1` 图片同时喂入一条 19 个 `xfade` 串联的 `filter_complex`，上游解码器持续推帧、下游 xfade 按序消费，队列帧积压会耗尽内存（表现为 ffmpeg `Cannot allocate memory` 或中途截断）。
- 正确流水线（`scripts/render_video.py` 已实现）：
  1. `solo_0`：第 0 页单独渲染 `round((D_0 - T)*30)` 帧。
  2. 对 k=0..N-2：用 **2 个输入** 渲染 `trans_k`（两图各给 `-t T`，`xfade=duration=T:offset=0`，`-frames:v round(T*30)`）；再渲染第 k+1 页的 `solo`（中间页时长 `D_i - 2T`，末页时长 `D_last - T`）。
  3. 所有片段用**完全一致的编码参数**（`libx264 -crf 16 -pix_fmt yuv420p -r 30 -video_track_timescale 15360 -an`），再用 `ffmpeg -f concat -safe 0 -i list.txt -c copy` 无损拼接（不重编码、秒级完成）。
  4. 最后单次 ffmpeg 读取拼接文件，加 `drawbox` + `ass=subs.ass` 烧录字幕并混入 `mix.wav`。
- `ass=subs.ass` 使用相对文件名并在 `cwd=workdir` 下执行，规避 Windows 盘符冒号在 filtergraph 中的转义问题。
- 只换音轨：`ffmpeg -i old.mp4 -i mix.wav -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 192k -t total -movflags +faststart out.mp4`。

## 4. BGM 合成与音量校准
- 音色：Karplus-Strong 拨弦（D 调五声音阶），56 BPM 慢速分解和弦，D2/A2 根音铺垫，FFT 卷积混响。
- 高音柔化：1.2kHz–2.4kHz 平滑滚降低通，截除尖锐拨弦泛音，防止高音穿透人声。
- 平滑闪避：按人声 RMS 包络做约 2 秒窗口平滑（`clip(1 - env*12, 0.25, 1.0)`），整段讲述期间保持稳定低音量，**避免句间停顿时 BGM 突然升高的跳动感**；外加首尾淡入淡出（2s / 4.5s）。
- `bgm_ducked_stem.npy` 保存已乘包络但未乘 `bgm_gain` 的立体声底轨；最终 `mix = voice*0.88/voice_peak + bgm_base*bgm_gain` 后经软限幅。
- 响度参考（成片实测）：
  - `0.22`：BGM 间隙约 -40 dBFS（明显偏大）。
  - `0.11`：BGM 间隙约 -45 dBFS（仍不够小）。
  - `0.04`（默认）：BGM 间隙约 -57 dBFS，人声比 BGM 高约 36 dB，极轻衬底。
  - `0.02`：极微弱氛围（间隙约 -63 dBFS）。

## 5. 配图文章要点板版式（heading / bullets）
- 当 `narration.json` 某项含非空 `heading` 或 `bullets` 时，`build_video_assets.py` 切换为要点板模式：
  - 图片区：960×750 框内等比缩放居中（y=226..976）。
  - 要点面板：圆角矩形 (60,1020)-(1020,1542)，左侧 10px 朱砂竖条；标题楷体 52 位于 (104,1048)，下方浅灰分隔线 y=1122。
  - 要点列表：朱砂小菱形图标 + 微软雅黑 31（超 850px 宽自动缩字号至最低 24），行距 96（4 条时 84）。
- 卡片不含文字字段时维持原有 960×1280 等比整卡版式，向后兼容。

## 6. caption 画名标注与低内存配乐
- `narration.json` 每项可选 `"caption"`：若存在，底部左侧小标签替换为该文字，楷体金色 `(232,210,162)`，y=1594，字号 28 起（超 690px 自动缩至最低 20）。用于名画逐幅精讲时标注作品名与作者朝代。
- `synth_bgm` 使用向量化泛音合成（12 泛音指数衰减、1.2kHz 以上滚降）与多抽头延迟混响（41–2600ms 指数衰减抽头移位叠加），不使用纯 Python 逐样本循环或全长 FFT 卷积。450 秒立体声配乐约 5 秒生成，内存占用约百兆，长视频不会 MemoryError。

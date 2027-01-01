---
name: wechat-slideshow-video
description: 把微信公众号图文文章（知识卡片、注音卡片、海报组图等）制作成幻灯片播放式竖屏短视频。自动提取文章图片、核对卡片内容、生成原文诵读+白话精讲配音（带词级时间戳）、排版 1080x1920 国风底图、逐句同步字幕、古筝风免版权 BGM 与叠化转场并合成 MP4。当用户提供 mp.weixin.qq.com 文章链接并要求做成幻灯片短视频、卡片朗读视频、公众号文章转视频、图文卡片配音视频时触发使用。
agent_created: true
---

# 公众号图文卡片 → 幻灯片短视频

## 目标成品标准
- 画幅 1080×1920（9:16 竖屏）、30fps、H.264 + AAC，MP4。
- 每张卡片一页，时长 2.5–4 分钟（约 15–25 页）；旁白与卡片文字严格对应。
- 国风纸色视觉：卡片模糊晕染背景、朱砂印章、章节分段进度条、底部墨字栏、全片古铜进度线。
- 配音清晰主导，BGM 只做轻衬底；字幕按词级时间戳逐句同步；页间 0.5 秒叠化。

## 工作流程

### Step 1：抓图与核对卡片
运行 `scripts/fetch_cards.py <公众号链接> --out <工作目录>`。
- 产物：`imgs/XX.jpg`、`article.json`（标题/正文/图片清单/跳过项）、`contact_sheet.jpg`、`crops/crop_gN.jpg`。
- 用 `ViewImage` 查看 `contact_sheet.jpg`，剔除混入的知识卡片之外的二维码、引导关注图、无关横幅（在 narration.json 中不引用即可）。
- 查看 `crops/crop_gN.jpg` 逐张读清卡片上的**原文句子**与**白话译文**（字小看不清就单独放大该张卡片看）。
- 核对卡片逻辑顺序：公众号作者常把卡片按视觉节奏打乱。若乱序，在下一步 narration.json 中按原文/内容逻辑排列 `img` 顺序，不必沿用文章出现顺序。
- 同时通读 `article.json` 的 `text`，吸收文章作者的观点与金句，用于旁白升华。

### Step 2：撰写逐页旁白 narration.json
在工作目录写 `narration.json`，格式为数组：
```json
[
  {"img": "01.jpg", "chapter": "一 · 破题", "text": "..."},
  {"img": "03.jpg", "chapter": "二 · 正文", "text": "..."}
]
```
写作规则：
- 封面页：放钩子（点出目标读者痛点 + 本篇价值），30–55 字。
- 正文页：先读卡片上的原文原句（忠于原字），再用口语讲白话含义或 1 句点睛解读（参考卡片白话 + 文章解读），每页 35–75 字。
- 结尾页（可用全文卡或封面）：金句收束 + 收藏/品读引导，35–55 字。
- `chapter` 按内容分成 4–6 个章节标签（如 `二 · 书非借不能读`），同章多页共用同一字符串。
- **纯摄影配图文章（卡片本身没有文字）**：剔除文末「往期回顾/二维码/关注引导」横幅与人物头像，按正文 3–5 个知识小节选 10–16 张代表图。此时在 `narration.json` 每项额外提供 `heading`（8–16 字要点标题）与 `bullets`（2–4 条短要点，每条 ≤24 字，直接提炼正文干货），脚本会自动切换为「上方大图 + 下方国风要点板」版式
- **画名/作品图注上屏**：任何页面都可在 `narration.json` 中附 `"caption": "《画名》 朝代 · 作者"`，会显示在底部墨字栏左侧（楷体金色），特别适合名画、书法或文物逐件精讲。若混入一组长图表格，可单独给该页加 `heading` + `bullets` 使用要点板版式放大展示，其余画作页保持纯大图。，不再让横图在大片留白里显得空。旁白直接讲该图对应的知识点（口语化解释 + 关键数据），不必硬念不存在「原卡文字」。
- 生僻字、多音字若担心 TTS 误读，直接替换为同音常用字（例如“庋藏”读不准时写成“鬼藏”的同音提示或口语化解说）；引号内的文言停顿用逗号/句号明确隔开。

### Step 3：生成配音与词级时间戳
```bash
python scripts/gen_tts.py --workdir <工作目录> --script <工作目录>/narration.json --voice zh-CN-YunjianNeural --rate "+22%"
```
- 默认男声 `zh-CN-YunjianNeural`（文史讲述感）与语速 `+22%`；需要女声可用 `zh-CN-XiaoyiNeural`（语速建议 `+15%`）。
- 产出 `tts/XX.mp3` 与同名 `.json`（含 WordBoundary 词时间戳）。不要并行开超过 4 路（脚本已限流）。

### Step 4：生成底图、字幕与混音
```bash
python scripts/build_video_assets.py --workdir <工作目录> --script <工作目录>/narration.json \
  --title "篇名" --meta-line "清 · 作者  ｜  一句话题解" --seal "观物" --footer-left "原文诵读  ·  白话精讲" --bgm-gain 0.04
```
- `--seal` 取 2 个字（公众号名或书房名前两字）。
- `--bgm-gain` 默认 `0.04`：极轻衬底（BGM 内置高音柔化与 2 秒平滑闪避，句间不跳动）。用户偏好 BGM 很轻，切勿高于 `0.06`；若用户反馈 BGM 仍大，降到 `0.02`。
- 脚本同时保存 `voice_stem.npy` 与 `bgm_ducked_stem.npy`，后续调 BGM 不必重新合成音乐。

### Step 5：合成视频与自检
```bash
python scripts/render_video.py --workdir <工作目录> --out "<工作目录>/<片名>.mp4"
```
渲染完成后必须自检，全部通过再交付：
1. `ffprobe` 确认 1080×1920、30fps、时长与预期一致。
2. `ffmpeg -i 成片.mp4 -af volumedetect -vn -f null -`：mean_volume 约 -23 ~ -19 dB，max_volume 在 -6 ~ -2 dB 之间且不削波。
3. 抽至少 4 个时间点帧拼成横向长图，用 `ViewImage` 检查：封面、一个转场中点帧（`render_meta.json` 的 `starts[i] + 0.25`）、一个字幕最长的页、尾页。核对：顶部印章/标题/章节标签无重叠、字幕在底部黑栏内不溢出、卡序正确、字幕文本与当前卡片对应。
4. 用 `present_files` 交付 MP4，并简要说明时长、页数、配音与 BGM 设定。

## 只调 BGM 音量（秒级完成，不重渲染画面）
当画面与字幕已合格、用户只要求改 BGM 音量时：
```bash
python scripts/build_video_assets.py --workdir <工作目录> --remix-only --bgm-gain <新系数>
python scripts/render_video.py --workdir <工作目录> --out "<目标MP4>" --reuse-video-from "<上一版MP4>"
```
注意：若 `--out` 与 `--reuse-video-from` 是同一文件，脚本会先写临时文件再原子替换，直接传同一路径即可。

## 参考文档
- 字体、配色、坐标、edge-tts 细节、ffmpeg 拼接参数与 BGM 增益对照表：见 `references/details.md`（修改样式或排错时再读）。

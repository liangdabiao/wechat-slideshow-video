# wechat-slideshow-video

## 是什么
一个把微信公众号图文文章（知识卡片、注音卡、金句海报组图）自动转成幻灯片播放式竖屏短视频的 Agent Skill 技能, 直接在 WorkBuddy、codex等使用。产出带旁白配音、逐句同步字幕、国风视觉排版、古筝风背景乐和叠化转场的 1080×1920 MP4。

https://www.bilibili.com/video/BV1fb2WzYEye/?vd_source=86926e418c83af75f6850b5546388a79

https://www.bilibili.com/video/BV1oh2WzwEBz/?vd_source=86926e418c83af75f6850b5546388a79

<img width="669" height="1188" alt="image" src="https://github.com/user-attachments/assets/1d572937-0ca2-46b7-b9ba-0358d1b535c7" />


<img width="669" height="1176" alt="image" src="https://github.com/user-attachments/assets/82ad23b8-8f4c-497e-8e32-cbc50bac1544" />

## 能力
- 抓取公众号正文内图片，自动跳过装饰 GIF，生成卡片总览图与文字拼接图供视觉核对
- 支持按内容逻辑重排卡片顺序（不依赖文章内图片先后顺序）
- 兼容纯摄影配图文章：可选 `heading` + `bullets` 自动切换「上图 + 下方要点板」知识页版式
- edge-tts 中文配音，取词级时间戳生成精准断行字幕
- 国风排版：宣纸晕染底、朱砂印章、章节进度分段条、卡片投影、底部墨字栏、全片进度线
- 本地程序合成 D 调五声音阶古筝风 BGM（免版权），自动人声闪避压低，支持保存分轨无损重调 BGM
- 分段渲染 + 叠化转场 + 无损 concat 的低内存视频合成；只调音量时可直接复用画面流秒级重封装

## 安装与依赖
- 用户级技能目录：`~/.workbuddy/skills/wechat-slideshow-video/`（跨项目可用）
- 系统依赖：`python3`、`ffmpeg` / `ffprobe`（加入 PATH）、Windows 中文字体（楷体/宋体/微软雅黑，脚本内置回退）
- Python 包：`beautifulsoup4`、`pillow`、`numpy`、`edge-tts`

```bash
git clone https://github.com/liangdabiao/wechat-slideshow-video.git ~/.workbuddy/skills/wechat-slideshow-video
python -m pip install beautifulsoup4 pillow numpy edge-tts
```

## 快速开始
在 WorkBuddy 中直接发送：
> 把这篇公众号文章做成幻灯片短视频：https://mp.weixin.qq.com/s/xxxx

或手动按步骤调用脚本（详见 `SKILL.md`）：
```bash
# 1. 抓图与拼版预览
python scripts/fetch_cards.py "https://mp.weixin.qq.com/s/xxxx" --out ./work

# 2. 核对卡片后编写 narration.json（img / chapter / text），再生成配音
python scripts/gen_tts.py --workdir ./work --script ./work/narration.json

# 3. 生成底图、字幕、BGM 与混音
python scripts/build_video_assets.py --workdir ./work --script ./work/narration.json \
  --title "黄生借书说" --meta-line "清 · 袁枚  ｜  书非借不能读也" --seal "观物"

# 4. 合成最终 MP4
python scripts/render_video.py --workdir ./work --out "./work/output.mp4"
```

## 目录结构
```
wechat-slideshow-video/
├── SKILL.md                      # 主流程 SOP 与质量标准
├── README.md                     # 本说明文档
├── scripts/
│   ├── fetch_cards.py            # 抓公众号图片、卡片清单、总览图与文字 crop
│   ├── gen_tts.py                # 批量 edge-tts 配音（WordBoundary 时间戳）
│   ├── build_video_assets.py     # 1080x1920 底图、ASS 字幕、古筝 BGM 合成与分轨混音
│   └── render_video.py           # 分段渲染、叠化转场、无损拼接、字幕烧录与音轨复用
└── references/
    └── details.md                # 排版坐标、TTS/FFmpeg 参数与 BGM 响度对照表
```

## 成本
- 全部使用本地脚本、本地 ffmpeg 编码和免费的 edge-tts 接口，**API 成本为 0 元**。
- 时间成本参考：20 页卡片（约 4 分钟成片）全流程约 3–5 分钟；只调 BGM 音量重封装约 5–10 秒。

特别致谢 https://linux.do 社区支持

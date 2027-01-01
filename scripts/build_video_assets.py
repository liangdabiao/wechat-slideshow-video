#!/usr/bin/env python3
"""生成 1080x1920 国风卡片底图、同步 ASS 字幕、古筝风 BGM 与人声混音。支持仅重混 BGM 音量。"""
import argparse, json, math, os, subprocess, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SR = 44100
T_XFADE = 0.5
LEAD = 0.55

def pick_font(candidates):
    for c in candidates:
        if os.path.exists(c):
            return c
    return None

FONT_KAI = pick_font(["C:/Windows/Fonts/STKAITI.TTF", "C:/Windows/Fonts/simkai.ttf"])
FONT_KAI2 = pick_font(["C:/Windows/Fonts/simkai.ttf", "C:/Windows/Fonts/STKAITI.TTF"])
FONT_SONG = pick_font(["C:/Windows/Fonts/simsun.ttc", "C:/Windows/Fonts/msyh.ttc"])
FONT_YAHEI = pick_font(["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"])

def F(path, size):
    if not path:
        return ImageFont.load_default()
    return ImageFont.truetype(path, size)

def synth_bgm(total_dur):
    """向量化拨弦泛音合成（高频泛音更快衰减，自带高音柔化）+ 多抽头延迟混响，低内存秒级完成。"""
    rng = np.random.default_rng(42)
    n_total = int(total_dur * SR)
    buf_len = int((total_dur + 3) * SR)
    bgm_L = np.zeros(buf_len, dtype=np.float32)
    bgm_R = np.zeros(buf_len, dtype=np.float32)
    notes = {
        "D2": 73.42, "A2": 110.0,
        "D4": 293.66, "E4": 329.63, "Fs4": 369.99, "A4": 440.00, "B4": 493.88,
        "D5": 587.33, "E5": 659.25, "A5": 880.0,
    }
    scale_seq = ["D4", "E4", "Fs4", "A4", "B4", "D5", "B4", "A4", "Fs4", "E4", "D4", "D4", "B4", "D4", "Fs4", "E4"]

    # 预生成每个音色的采样片段（少量音高，复用提高效率）
    wave_cache = {}
    for name, f0 in notes.items():
        dur = 5.5 if f0 < 150 else 4.5
        n = int(dur * SR)
        t = np.arange(n, dtype=np.float32) / SR
        sig = np.zeros(n, dtype=np.float32)
        # 12 个泛音；越高衰减越快；1.2kHz 以上强滚降，消除尖锐感
        for k in range(1, 13):
            fk = f0 * k
            if fk > 9000:
                break
            amp = (1.0 / (k ** 1.35)) * np.exp(-max(0.0, k - 3) * 0.22)
            if fk > 1200:
                amp *= max(0.0, 1.0 - (fk - 1200.0) / 1200.0)
            if amp < 1e-4:
                continue
            decay = np.exp(-t * (0.55 + 0.32 * k))
            # 轻微二次相位调制让拨弦更自然
            phase = (k * 0.7) % (2 * math.pi)
            sig += amp * np.sin(2 * math.pi * fk * t + phase) * decay
        env = np.minimum(1.0, t / 0.005) * np.minimum(1.0, np.maximum(0.0, (dur - t) / 0.3))
        sig *= env
        sig /= (np.max(np.abs(sig)) or 1.0)
        wave_cache[name] = sig.astype(np.float32)

    def add_note(name, t, amp=0.3, pan=0.0):
        if t >= total_dur + 0.5:
            return
        sig = wave_cache[name]
        st = int(t * SR)
        end = min(buf_len, st + len(sig))
        seg = sig[:end - st] * amp
        bgm_L[st:end] += seg * math.sqrt(0.5 * (1 - pan))
        bgm_R[st:end] += seg * math.sqrt(0.5 * (1 + pan))

    beat = 1.07
    t, bar = 0.3, 0
    while t < total_dur - 2.0:
        root = "D2" if (bar % 4) < 2 else "A2"
        add_note(root, t, amp=0.34, pan=-0.15)
        add_note("A2" if root == "D2" else "D2", t + beat * 0.5, amp=0.20, pan=0.15)
        pat = (bar * 3) % len(scale_seq)
        for k, off in enumerate([0.0, 0.75, 1.5, 2.25, 3.0, 3.5]):
            if rng.random() < 0.18:
                continue
            nm = scale_seq[(pat + k) % len(scale_seq)]
            pan = float(rng.uniform(-0.35, 0.35))
            add_note(nm, t + off * beat + rng.uniform(-0.02, 0.02), amp=float(rng.uniform(0.16, 0.24)), pan=pan)
            if rng.random() < 0.12 and off in (0.0, 2.25):
                sp = {"D4": "D5", "E4": "E5", "Fs4": "D5", "A4": "A5", "B4": "E5", "D5": "D5"}.get(nm)
                if sp:
                    add_note(sp, t + off * beat + 0.16, amp=0.08, pan=-pan)
        t += beat * 4
        bar += 1

    # 多抽头立体声混响：早期反射 + 指数衰减尾音（向量移位相加，零大 FFT）
    dry_L = bgm_L[:n_total].copy()
    dry_R = bgm_R[:n_total].copy()
    wet_L = np.zeros(n_total, dtype=np.float32)
    wet_R = np.zeros(n_total, dtype=np.float32)
    for tap_ms in range(41, 2600, 53):
        dt = tap_ms / 1000.0
        gain = 0.42 * math.exp(-dt / 0.85)
        off = int(tap_ms * SR / 1000)
        jitter = int(rng.integers(0, 180))
        src = dry_R if (tap_ms // 53) % 2 == 0 else dry_L
        dst = wet_L if jitter % 2 == 0 else wet_R
        other = wet_R if dst is wet_L else wet_L
        dst[off:] += src[:n_total - off] * gain
        other[max(0, off - 900):n_total] += src[:n_total - max(0, off - 900)] * (gain * 0.45)

    bgm_L_out = dry_L + wet_L * 0.85
    bgm_R_out = dry_R + wet_R * 0.85
    return bgm_L_out, bgm_R_out

def ass_time(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int((t % 3600) // 60):02d}:{t % 60:05.2f}"

def build_cues(text, b):
    chars, cursor = [], 0
    for tok in b:
        w = tok["text"]
        pos = text.find(w, cursor)
        if pos == -1:
            pos = cursor
        tok_s, tok_d = tok["offset"], tok["duration"]
        per = tok_d / max(1, len(w))
        for k in range(cursor, pos):
            chars.append((text[k], tok_s, tok_s))
        for k, ch in enumerate(w):
            chars.append((ch, tok_s + k * per, tok_s + (k + 1) * per))
        cursor = pos + len(w)

    clauses, cur = [], []
    for item in chars:
        cur.append(item)
        if item[0] in "，。；？！：”」":
            clauses.append(cur)
            cur = []
    if cur:
        clauses.append(cur)

    groups, g = [], []
    for c in clauses:
        glen = sum(1 for ch, _, _ in g if ch not in "“”")
        clen = sum(1 for ch, _, _ in c if ch not in "“”")
        if g and glen + clen > 22:
            groups.append(g)
            g = list(c)
        else:
            g.extend(c)
    if g:
        groups.append(g)

    out = []
    for g in groups:
        clean_len = sum(1 for ch, _, _ in g if ch not in "“”")
        line_str = "".join(ch for ch, _, _ in g).strip("“”")
        if clean_len > 14:
            mid = len(line_str) // 2
            best = None
            for idx, ch in enumerate(line_str):
                if ch in "，；：、" and 5 <= idx <= len(line_str) - 4:
                    best = idx if best is None or abs(idx - mid) < abs(best - mid) else best
            cut = best + 1 if best is not None else mid
            txt = line_str[:cut] + r"\N" + line_str[cut:]
        else:
            txt = line_str
        out.append([g[0][1] - 0.06, g[-1][2] + 0.22, txt])
    for k in range(len(out) - 1):
        if out[k][1] > out[k + 1][0] - 0.04:
            out[k][1] = max(out[k][0] + 0.3, out[k + 1][0] - 0.04)
    return out

def remix_from_stems(workdir, bgm_gain, voice_target=0.88):
    voice = np.load(os.path.join(workdir, "voice_stem.npy"))
    bgm_base = np.load(os.path.join(workdir, "bgm_ducked_stem.npy"))  # shape (N, 2), 未乘 bgm_gain
    v_gain = voice_target / (np.max(np.abs(voice)) or 1.0)
    mix_L = voice * v_gain + bgm_base[:, 0] * bgm_gain
    mix_R = voice * v_gain + bgm_base[:, 1] * bgm_gain
    mix_L = np.tanh(mix_L * 1.05) * 0.92
    mix_R = np.tanh(mix_R * 1.05) * 0.92
    pcm = (np.clip(np.stack([mix_L, mix_R], axis=1), -1, 1) * 32767).astype(np.int16)
    with wave.open(os.path.join(workdir, "mix.wav"), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    print(f"mix.wav 已重混，bgm_gain={bgm_gain}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--script", help="narration.json 路径（非 remix-only 模式必填）")
    ap.add_argument("--title", default="黄生借书说")
    ap.add_argument("--meta-line", default="国学经典 ｜ 知识卡片精读")
    ap.add_argument("--seal", default="观物", help="印章文字（取前2字）")
    ap.add_argument("--footer-left", default="原文诵读  ·  白话精讲")
    ap.add_argument("--bgm-gain", type=float, default=0.04, help="BGM 幅度系数，默认 0.04（极轻衬底，不盖人声）")
    ap.add_argument("--remix-only", action="store_true", help="只按现有 stems 重混 BGM 音量，生成新 mix.wav")
    args = ap.parse_args()

    if args.remix_only:
        remix_from_stems(args.workdir, args.bgm_gain)
        return

    items = json.load(open(args.script, encoding="utf-8"))
    os.makedirs(os.path.join(args.workdir, "slides"), exist_ok=True)
    wav_dir = os.path.join(args.workdir, "wav")
    os.makedirs(wav_dir, exist_ok=True)

    slides = []
    for i, it in enumerate(items, 1):
        mp3 = os.path.join(args.workdir, "tts", f"{i:02d}.mp3")
        wav_p = os.path.join(wav_dir, f"{i:02d}.wav")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", mp3, "-ar", str(SR), "-ac", "1", wav_p], check=True)
        with wave.open(wav_p, "rb") as wf:
            samples = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        dur = len(samples) / SR
        j = json.load(open(os.path.join(args.workdir, "tts", f"{i:02d}.json"), encoding="utf-8"))
        tail = 2.8 if i == len(items) else 1.0
        D = round((LEAD + dur + tail) * 30) / 30.0
        slides.append({"idx": i, "img": it.get("img"), "chapter": it.get("chapter", ""), "text": it["text"],
                       "heading": it.get("heading", ""), "bullets": it.get("bullets", []), "caption": it.get("caption", ""),
                       "b": j["boundaries"], "samples": samples, "D": D})

    start = 0.0
    for s in slides:
        s["start"] = start
        start += s["D"] - T_XFADE
    total_dur = slides[-1]["start"] + slides[-1]["D"]
    print(f"总时长: {total_dur:.2f}s ({int(total_dur//60)}分{total_dur%60:.0f}秒), 共 {len(slides)} 页")

    # ASS 字幕
    ass_lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Sub,Microsoft YaHei,40,&H00E2F1F5,&H000000FF,&H00201E1B,&H00000000,-1,0,0,0,100,100,1,0,1,2,0,5,40,40,0,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for s in slides:
        base = s["start"] + LEAD
        for st, en, txt in build_cues(s["text"], s["b"]):
            ass_lines.append(f"Dialogue: 0,{ass_time(base+st)},{ass_time(base+en)},Sub,,0,0,0,,{{\\pos(540,1758)}}{txt}")
    open(os.path.join(args.workdir, "subs.ass"), "w", encoding="utf-8-sig").write("\n".join(ass_lines))

    # 底图
    INK, CREAM, VERM, GOLD = (38, 36, 32), (240, 235, 224), (169, 59, 43), (184, 155, 94)
    chapters_order = []
    for s in slides:
        if s["chapter"] and s["chapter"] not in chapters_order:
            chapters_order.append(s["chapter"])
    n_ch = max(1, len(chapters_order))
    gap = 10
    seg_w = int((600 - (n_ch - 1) * gap) / n_ch)  # 限制在 x=62..662 内，给右侧章节标签留空
    seal_txt = (args.seal + "物")[:2]

    for s in slides:
        idx = s["idx"]
        card_file = s["img"] or f"{idx:02d}.jpg"
        card = Image.open(os.path.join(args.workdir, "imgs", card_file)).convert("RGB")

        bg = card.resize((1440, 1920), Image.LANCZOS).crop((180, 0, 1260, 1920)).filter(ImageFilter.GaussianBlur(60))
        bg = Image.blend(bg, Image.new("RGB", bg.size, CREAM), 0.78)
        arr = np.asarray(bg).astype(np.float32)
        rng = np.random.default_rng(1000 + idx)
        noise = rng.normal(0, 1.8, (1920, 1080, 1)).astype(np.float32)
        yy, xx = np.mgrid[0:1920, 0:1080]
        dist = ((xx - 540) / 620.0) ** 2 + ((yy - 960) / 1050.0) ** 2
        vig = np.clip(1.0 - 0.07 * np.maximum(0, dist - 0.4), 0.88, 1.0)[..., None]
        bg_rgba = Image.fromarray(np.clip((arr + noise) * vig, 0, 255).astype(np.uint8)).convert("RGBA")

        if s["heading"] or s["bullets"]:
            # 配图长文模式：上方大图（限高 750），下方国风要点板
            bw, bh = 960, 750
            scale = min(bw / card.width, bh / card.height)
            cw, ch = int(round(card.width * scale)), int(round(card.height * scale))
            cx, cy = (1080 - cw) // 2, 226 + (bh - ch) // 2
            card_r = card.resize((cw, ch), Image.LANCZOS)
            sh = Image.new("RGBA", (cw + 100, ch + 100), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((50, 56, 50 + cw, 56 + ch), radius=16, fill=(40, 32, 20, 58))
            bg_rgba.alpha_composite(sh.filter(ImageFilter.GaussianBlur(24)), (cx - 50, cy - 40))
            mask = Image.new("L", card_r.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, cw - 1, ch - 1), radius=14, fill=255)
            bg_rgba.paste(card_r, (cx, cy), mask)
            d = ImageDraw.Draw(bg_rgba)
            d.rounded_rectangle((cx, cy, cx + cw - 1, cy + ch - 1), radius=14, outline=(210, 202, 186, 255), width=2)

            # 要点面板 y=1020..1542
            d.rounded_rectangle((60, 1020, 1020, 1542), radius=16, fill=(249, 246, 239, 255), outline=(214, 206, 190, 255), width=2)
            d.rounded_rectangle((60, 1020, 70, 1542), radius=5, fill=VERM)
            if s["heading"]:
                d.text((104, 1048), s["heading"], font=F(FONT_KAI, 52), fill=INK)
                d.line([(104, 1122), (976, 1122)], fill=(226, 219, 204), width=2)
            by = 1146
            for b_txt in s["bullets"][:4]:
                d.polygon([(112, by + 20), (121, by + 29), (112, by + 38), (103, by + 29)], fill=VERM)
                # 自适应字号防止超宽
                fsize = 31
                while fsize > 24 and d.textlength(b_txt, font=F(FONT_YAHEI, fsize)) > 850:
                    fsize -= 1
                d.text((138, by + 7), b_txt, font=F(FONT_YAHEI, fsize), fill=(58, 54, 48))
                by += 96 if len(s["bullets"][:4]) <= 3 else 84
        else:
            # 保持原图宽高比缩放进 960x1280 框内，居中放置，避免不同尺寸卡片被拉伸
            bw, bh = 960, 1280
            scale = min(bw / card.width, bh / card.height)
            cw, ch = int(round(card.width * scale)), int(round(card.height * scale))
            cx, cy = (1080 - cw) // 2, 226 + (bh - ch) // 2
            card_r = card.resize((cw, ch), Image.LANCZOS)
            sh = Image.new("RGBA", (cw + 100, ch + 100), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((50, 56, 50 + cw, 56 + ch), radius=16, fill=(40, 32, 20, 58))
            bg_rgba.alpha_composite(sh.filter(ImageFilter.GaussianBlur(24)), (cx - 50, cy - 40))

            mask = Image.new("L", card_r.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, cw - 1, ch - 1), radius=14, fill=255)
            bg_rgba.paste(card_r, (cx, cy), mask)

            d = ImageDraw.Draw(bg_rgba)
            d.rounded_rectangle((cx, cy, cx + cw - 1, cy + ch - 1), radius=14, outline=(210, 202, 186, 255), width=2)

        d.rounded_rectangle((62, 58, 128, 124), radius=10, fill=VERM)
        d.text((95, 77), seal_txt[0], font=F(FONT_KAI2, 26), fill=(250, 245, 235), anchor="mm")
        d.text((95, 105), seal_txt[1], font=F(FONT_KAI2, 26), fill=(250, 245, 235), anchor="mm")

        d.text((150, 50), args.title, font=F(FONT_KAI, 54), fill=INK)
        d.text((152, 116), args.meta_line, font=F(FONT_SONG, 24), fill=(105, 96, 82))
        d.text((1018, 52), f"{idx:02d}", font=F(FONT_KAI, 46), fill=VERM, anchor="ra")
        d.text((1018, 106), f"/ {len(slides):02d}", font=F(FONT_SONG, 22), fill=(130, 120, 105), anchor="ra")

        ch_idx = chapters_order.index(s["chapter"]) if s["chapter"] in chapters_order else 0
        for k in range(n_ch):
            xk = 62 + k * (seg_w + gap)
            col = VERM if k < ch_idx else (GOLD if k == ch_idx else (214, 206, 190))
            d.rounded_rectangle((xk, 176, xk + seg_w, 182), radius=3, fill=col)
        if s["chapter"]:
            d.text((1018, 166), s["chapter"], font=F(FONT_KAI2, 26), fill=(110, 88, 60), anchor="ra")

        d.rectangle((0, 1568, 1080, 1920), fill=(30, 29, 26))
        d.rectangle((0, 1568, 1080, 1571), fill=GOLD)
        if s["caption"]:
            fcap_size = 28
            while fcap_size > 20 and d.textlength(s["caption"], font=F(FONT_KAI, fcap_size)) > 690:
                fcap_size -= 1
            d.text((64, 1594), s["caption"], font=F(FONT_KAI, fcap_size), fill=(232, 210, 162))
        else:
            d.text((64, 1596), args.footer_left, font=F(FONT_YAHEI, 22), fill=(176, 166, 146))
        if s["chapter"]:
            d.text((1016, 1596), s["chapter"], font=F(FONT_KAI, 25), fill=GOLD, anchor="ra")
        d.polygon([(540, 1634), (548, 1642), (540, 1650), (532, 1642)], fill=(120, 106, 80))

        bg_rgba.convert("RGB").save(os.path.join(args.workdir, "slides", f"slide_{idx:02d}.png"))

    # 人声 + BGM 混音（保存 stems 以便快速重调 BGM）
    n_total = int(total_dur * SR)
    voice_mix = np.zeros(n_total, dtype=np.float32)
    for s in slides:
        pos = int((s["start"] + LEAD) * SR)
        v = s["samples"][:n_total - pos]
        voice_mix[pos:pos + len(v)] += v

    print("合成古筝风 BGM 中...")
    bgm_L, bgm_R = synth_bgm(total_dur)

    abs_v = np.abs(voice_mix)
    hop = int(0.05 * SR)
    env_pts = np.array([float(np.sqrt(np.mean(abs_v[p:p + hop] ** 2))) if len(abs_v[p:p + hop]) else 0.0
                        for p in range(0, n_total, hop)])
    # 2 秒平滑窗口：整段讲述期间保持稳定低音量，句间不跳升
    k = 41
    env_s = np.convolve(np.pad(env_pts, (k // 2, k // 2), mode="edge"), np.ones(k) / k, mode="valid")
    gain_curve = np.interp(np.arange(n_total), np.arange(len(env_s)) * hop + hop // 2, np.clip(1.0 - env_s * 12.0, 0.25, 1.0)).astype(np.float32)

    bgm_gain_curve = np.ones(n_total, dtype=np.float32)
    fi, fo = int(2.0 * SR), int(4.5 * SR)
    bgm_gain_curve[:fi] = np.linspace(0, 1, fi)
    bgm_gain_curve[-fo:] = np.linspace(1, 0, fo)

    bgm_base = np.stack([bgm_L * gain_curve * bgm_gain_curve, bgm_R * gain_curve * bgm_gain_curve], axis=1)
    np.save(os.path.join(args.workdir, "voice_stem.npy"), voice_mix)
    np.save(os.path.join(args.workdir, "bgm_ducked_stem.npy"), bgm_base)
    remix_from_stems(args.workdir, args.bgm_gain)

    json.dump({"total_dur": total_dur, "starts": [s["start"] for s in slides], "Ds": [s["D"] for s in slides],
               "xfade": T_XFADE, "lead": LEAD, "n_slides": len(slides), "bgm_gain": args.bgm_gain},
              open(os.path.join(args.workdir, "render_meta.json"), "w"), indent=2)

if __name__ == "__main__":
    main()

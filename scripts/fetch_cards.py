#!/usr/bin/env python3
"""下载公众号文章图片，按顺序保存卡片，并生成缩略总览图与文字区拼接图供视觉核对。"""
import argparse, json, os, time, urllib.request, concurrent.futures
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", required=True, help="工作目录")
    ap.add_argument("--keep-gif", action="store_true", help="保留下载 GIF（默认跳过装饰动图）")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    imgs_dir = os.path.join(args.out, "imgs")
    os.makedirs(imgs_dir, exist_ok=True)

    html = None
    for attempt in range(5):
        try:
            req = urllib.request.Request(args.url, headers={"User-Agent": UA})
            html = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", errors="ignore")
            break
        except Exception as e:
            print(f"文章页下载重试 {attempt+1}: {e}")
            time.sleep(2)
    if html is None:
        raise RuntimeError("文章页下载失败")
    soup = BeautifulSoup(html, "html.parser")
    title_tag = soup.find("meta", property="og:title")
    title = title_tag["content"] if title_tag else "公众号文章"
    desc_tag = soup.find("meta", property="og:description")
    desc = desc_tag["content"] if desc_tag else ""
    content = soup.find(id="js_content")
    if not content:
        raise RuntimeError("未找到 #js_content，页面可能需要验证或链接已失效")

    urls, seen = [], set()
    for im in content.find_all("img"):
        u = im.get("data-src") or im.get("src")
        if u and u.startswith("http") and u not in seen:
            seen.add(u)
            urls.append(u)

    raw_dir = os.path.join(args.out, "raw_imgs")
    os.makedirs(raw_dir, exist_ok=True)

    def dl(item):
        i, u = item
        for attempt in range(5):
            try:
                req = urllib.request.Request(u, headers={"User-Agent": UA, "Referer": "https://mp.weixin.qq.com/"})
                data = urllib.request.urlopen(req, timeout=40).read()
                is_gif = "mmbiz_gif" in u or data[:3] == b"GIF"
                ext = "gif" if is_gif else "bin"
                p = os.path.join(raw_dir, f"{i:03d}.{ext}")
                with open(p, "wb") as f:
                    f.write(data)
                return {"orig_index": i, "url": u, "raw_path": p, "is_gif": is_gif}
            except Exception as e:
                if attempt == 4:
                    raise RuntimeError(f"第 {i} 张图片多次下载失败: {e}")
                time.sleep(1.5 * (attempt + 1))

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(dl, enumerate(urls)))

    cards, skipped = [], []
    for r in results:
        if r["is_gif"] and not args.keep_gif:
            skipped.append({"orig_index": r["orig_index"], "reason": "gif", "url": r["url"]})
            continue
        try:
            im = Image.open(r["raw_path"]).convert("RGB")
        except Exception as e:
            skipped.append({"orig_index": r["orig_index"], "reason": str(e), "url": r["url"]})
            continue
        name = f"{len(cards)+1:02d}.jpg"
        im.save(os.path.join(imgs_dir, name), quality=95)
        cards.append({"file": name, "orig_index": r["orig_index"], "width": im.width, "height": im.height, "url": r["url"]})

    text_content = content.get_text("\n", strip=True)
    json.dump({"title": title, "desc": desc, "text": text_content, "cards": cards, "skipped": skipped},
              open(os.path.join(args.out, "article.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    # 缩略总览图（5列）
    cols = 5
    rows = (len(cards) + cols - 1) // cols
    tw, th = 240, 340
    sheet = Image.new("RGB", (cols * tw, max(1, rows) * th), "white")
    d = ImageDraw.Draw(sheet)
    for i, c in enumerate(cards):
        im = Image.open(os.path.join(imgs_dir, c["file"]))
        im.thumbnail((tw - 10, th - 30))
        x, y = (i % cols) * tw + 5, (i // cols) * th + 25
        sheet.paste(im, (x, y))
        d.text(((i % cols) * tw + 10, (i // cols) * th + 5), f'{c["file"]} (原序{c["orig_index"]})', fill="black")
    sheet.save(os.path.join(args.out, "contact_sheet.jpg"), quality=88)

    # 文字区拼接图（每组4张，便于读取卡片正文与注释）
    crops_dir = os.path.join(args.out, "crops")
    os.makedirs(crops_dir, exist_ok=True)
    for g in range(0, len(cards), 4):
        ims = []
        for c in cards[g:g+4]:
            im = Image.open(os.path.join(imgs_dir, c["file"]))
            w, h = im.size
            ims.append(im.crop((0, int(h * 0.38), w, int(h * 0.94))))
        out_im = Image.new("RGB", (sum(i.width for i in ims), max(i.height for i in ims)), "white")
        x = 0
        for i in ims:
            out_im.paste(i, (x, 0))
            x += i.width
        out_im.save(os.path.join(crops_dir, f"crop_g{g//4}.jpg"), quality=90)

    print(f"标题: {title}")
    print(f"保留卡片 {len(cards)} 张，跳过 {len(skipped)} 张（gif 等装饰图）")
    for s in skipped:
        print("  跳过:", s["orig_index"], s["reason"])

if __name__ == "__main__":
    main()

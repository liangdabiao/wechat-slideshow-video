#!/usr/bin/env python3
"""按 narration.json 批量生成 edge-tts 配音与词级时间戳。"""
import argparse, asyncio, json, os
import edge_tts

async def gen_one(i, item, voice, rate, tts_dir):
    out_mp3 = os.path.join(tts_dir, f"{i:02d}.mp3")
    out_json = os.path.join(tts_dir, f"{i:02d}.json")
    communicate = edge_tts.Communicate(item["text"], voice, rate=rate, boundary="WordBoundary")
    boundaries = []
    with open(out_mp3, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                boundaries.append({
                    "text": chunk["text"],
                    "offset": chunk["offset"] / 10_000_000.0,
                    "duration": chunk["duration"] / 10_000_000.0,
                })
    json.dump({"idx": i, "chapter": item.get("chapter", ""), "text": item["text"], "boundaries": boundaries},
              open(out_json, "w", encoding="utf-8"), ensure_ascii=False)

async def main_async(args):
    items = json.load(open(args.script, encoding="utf-8"))
    tts_dir = os.path.join(args.workdir, "tts")
    os.makedirs(tts_dir, exist_ok=True)
    sem = asyncio.Semaphore(4)

    async def wrapped(i, item):
        async with sem:
            for attempt in range(3):
                try:
                    await gen_one(i, item, args.voice, args.rate, tts_dir)
                    print(f"TTS 完成 {i:02d}/{len(items)}")
                    return
                except Exception as e:
                    print(f"TTS 重试 {i:02d}: {e}")
                    await asyncio.sleep(2)
            raise RuntimeError(f"TTS 第 {i} 页失败")

    await asyncio.gather(*[wrapped(i, it) for i, it in enumerate(items, 1)])

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--script", required=True, help="narration.json 路径")
    ap.add_argument("--voice", default="zh-CN-YunjianNeural")
    ap.add_argument("--rate", default="+22%")
    args = ap.parse_args()
    asyncio.run(main_async(args))

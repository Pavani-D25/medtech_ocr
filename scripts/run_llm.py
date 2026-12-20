"""OCR with the vision LLM (Ollama on Kaggle, settings in config [llm]).

Each page image is cut into horizontal strips at blank rows (so no text line is split),
each strip is resized to strip_width and sent with streaming on (Cloudflare quick tunnels
drop requests that are silent for 100 s). Strip outputs are joined in order.

Output: work/ocr/llm/{variant}/{id}.raw.txt|.norm.txt       (real set)
        work/ocr_synth/llm/{variant}/{id}.raw.txt|.norm.txt (synthetic set)
        data/ocr_timings.csv, data/llm_requests.csv (per strip: seconds, tokens)
Finished pages are skipped, so the run can simply be restarted.

Usage: python run_llm.py --set real|synthetic [--only ID ...] [--variant NAME]
"""
import argparse
import base64
import csv
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from common import load_config
from run_engines import DATA, images, log_resources, out_dir, save

CFG = load_config()
L = CFG["llm"]


def split_strips(gray):
    """Cut the page into strips no taller than max_strip_h (after resizing), at the blankest rows."""
    scale = L["strip_width"] / gray.shape[1]
    max_h = int(L["max_strip_h"] / scale)
    ink = (gray < 128).sum(axis=1)
    rows = np.nonzero(ink > 0)[0]
    if len(rows) == 0:
        return [gray]
    top, bottom = max(rows[0] - 20, 0), min(rows[-1] + 20, gray.shape[0])
    cuts, start = [], top
    while bottom - start > max_h:
        lo, hi = start + int(max_h * 0.6), start + max_h
        window = ink[lo:hi]
        cut = lo + int(np.argmin(np.convolve(window, np.ones(15), mode="same")))
        cuts.append((start, cut))
        start = cut
    cuts.append((start, bottom))
    return [gray[a:b] for a, b in cuts]


def ask(img_png, url=None):
    body = {"model": L["model"], "stream": True, "think": False, "keep_alive": "60m",
            "options": {"temperature": L["temperature"], "num_ctx": L["num_ctx"]},
            "messages": [{"role": "user", "content": L["prompt"],
                          "images": [base64.b64encode(img_png).decode()]}]}
    req = urllib.request.Request((url or L["url"]).rstrip("/") + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    parts, last = [], {}
    with urllib.request.urlopen(req, timeout=L["timeout_s"]) as resp:
        for line in resp:
            if line.strip():
                chunk = json.loads(line)
                parts.append(chunk.get("message", {}).get("content", ""))
                if chunk.get("done"):
                    last = chunk
    if not last:
        raise RuntimeError("stream ended without done=true")
    return "".join(parts), last


RETRYABLE = (urllib.error.URLError, TimeoutError, RuntimeError, ConnectionError)


def ocr_page(gray, url=None, label="", on_strip=None, log=print):
    """OCR one grayscale page image: split into strips, send each with retries, join the texts."""
    texts = []
    for i, strip in enumerate(split_strips(gray)):
        scale = L["strip_width"] / strip.shape[1]
        strip = cv2.resize(strip, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        png_bytes = cv2.imencode(".png", strip)[1].tobytes()
        for attempt in range(1, L["retries"] + 1):
            t = time.perf_counter()
            try:
                text, meta = ask(png_bytes, url)
                break
            except RETRYABLE as e:
                log(f"  {label} strip {i} attempt {attempt} failed: {e}")
                if attempt == L["retries"]:
                    raise
                time.sleep(20 * attempt)
        texts.append(text.strip())
        if on_strip:
            on_strip(strip=i, strip_px=f"{strip.shape[1]}x{strip.shape[0]}",
                     seconds=round(time.perf_counter() - t, 1), prompt_tokens=meta.get("prompt_eval_count"),
                     output_tokens=meta.get("eval_count"), done_reason=meta.get("done_reason"))
    return "\n".join(texts) + "\n"


def log_request(**row):
    log = DATA / "llm_requests.csv"
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def main(set_name, only, variant):
    variant = variant or "qwen3_8_27b_q4"
    todo = [it for it in images(set_name, only)
            if not (out_dir(set_name, "llm", variant) / f"{it[0]}.raw.txt").exists()]
    print(f"{len(todo)} images to do", flush=True)
    times = []
    for image_id, png, _ in todo:
        start = time.perf_counter()
        text = ocr_page(cv2.imread(str(png), cv2.IMREAD_GRAYSCALE), label=image_id,
                        on_strip=lambda **r: log_request(set=set_name, image_id=image_id, **r))
        secs = time.perf_counter() - start
        save(set_name, "llm", variant, image_id, text, secs)
        times.append(secs)
        print(f"llm {variant} {image_id} {secs:.1f}s", flush=True)
    if times:
        log_resources(engine="llm", variant=variant, set=set_name,
                      device=f"Kaggle GPU via tunnel ({L['model']})", pages=len(times), load_s="",
                      median_s_per_page=round(sorted(times)[len(times) // 2], 2), wall_s=round(sum(times), 1),
                      peak_mem_gb="remote", gpu_mem_gb="18.7 (model, remote)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["real", "synthetic"], required=True)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--variant")
    a = ap.parse_args()
    main(a.set, a.only, a.variant)

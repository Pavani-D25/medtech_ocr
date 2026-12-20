"""OCR with the vision LLM (Ollama or an OpenAI-compatible server such as LM Studio; config [llm]).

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


HEADERS = {"Content-Type": "application/json", "ngrok-skip-browser-warning": "1"}


class AnswerCutOff(Exception):
    """The answer hit the token limit; retrying the same request would not help."""


class ModelServerError(RuntimeError):
    """The server answered with an error (e.g. the model crashed). Retryable: it may recover."""


def _open(req):
    """urlopen that turns an HTTP error into a ModelServerError carrying the server's own explanation."""
    try:
        return urllib.request.urlopen(req, timeout=L["timeout_s"])
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            err = json.loads(body).get("error", body)
            detail = err.get("message", str(err)) if isinstance(err, dict) else str(err)
        except ValueError:
            detail = body.strip()[:300] or e.reason
        raise ModelServerError(f"the model server answered {e.code}: {detail}") from None


def stream_chat(prompt, img_png=None, fmt=None, url=None):
    """One streamed chat request to the configured server; thinking off, temperature 0.

    api = "ollama": Ollama /api/chat (fmt = JSON schema for structured output).
    api = "openai": OpenAI-compatible /v1/chat/completions, e.g. LM Studio (fmt -> response_format json_schema).
    Returns (text, meta) with meta = {prompt_eval_count, eval_count, done_reason}.
    """
    base = (url or L["url"]).rstrip("/")
    if L.get("api", "ollama") == "openai":
        content = [{"type": "text", "text": prompt}]
        if img_png is not None:
            content.append({"type": "image_url",
                            "image_url": {"url": "data:image/png;base64," + base64.b64encode(img_png).decode()}})
        body = {"model": L["model"], "stream": True, "temperature": L["temperature"], "max_tokens": L["max_tokens"],
                "reasoning_effort": "none", "stream_options": {"include_usage": True},
                "messages": [{"role": "user", "content": content}]}
        if fmt is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "result", "strict": True, "schema": fmt}}
        req = urllib.request.Request(base + "/v1/chat/completions", data=json.dumps(body).encode(), headers=HEADERS)
        parts, meta, finished = [], {}, False
        with _open(req) as resp:
            for line in resp:
                line = line.decode("utf-8").strip()
                if line == "data: [DONE]":
                    finished = True
                    continue
                if not line.startswith("data:"):
                    continue
                chunk = json.loads(line[5:])
                if chunk.get("error"):
                    err = chunk["error"]
                    raise ModelServerError(f"The model server reported an error: "
                                           f"{err.get('message') if isinstance(err, dict) else err}. Reload the model and try again.")
                if chunk.get("usage"):
                    meta["prompt_eval_count"] = chunk["usage"].get("prompt_tokens")
                    meta["eval_count"] = chunk["usage"].get("completion_tokens")
                for ch in chunk.get("choices", []):
                    parts.append(ch.get("delta", {}).get("content") or "")
                    if ch.get("finish_reason"):
                        meta["done_reason"] = ch["finish_reason"]
        if not finished and "done_reason" not in meta:
            raise RuntimeError("stream ended before the answer was complete")
        if meta.get("done_reason") == "length":
            raise AnswerCutOff("The model's answer was cut off: raise the context length in LM Studio "
                               "or lower [llm] chunk_chars in the config.")
        return "".join(parts), meta

    msg = {"role": "user", "content": prompt}
    if img_png is not None:
        msg["images"] = [base64.b64encode(img_png).decode()]
    body = {"model": L["model"], "stream": True, "think": False, "keep_alive": "60m",
            "options": {"temperature": L["temperature"], "num_ctx": L["num_ctx"]}, "messages": [msg]}
    if fmt is not None:
        body["format"] = fmt
    req = urllib.request.Request(base + "/api/chat", data=json.dumps(body).encode(), headers=HEADERS)
    parts, last = [], {}
    with _open(req) as resp:
        for line in resp:
            if line.strip():
                chunk = json.loads(line)
                parts.append(chunk.get("message", {}).get("content", ""))
                if chunk.get("done"):
                    last = chunk
    if not last:
        raise RuntimeError("stream ended without done=true")
    return "".join(parts), last


def ask(img_png, url=None):
    """OCR one image strip."""
    return stream_chat(L["prompt"], img_png=img_png, url=url)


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

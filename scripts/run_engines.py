"""Run the three engines on the real and synthetic test sets, measuring time and memory.

Images
  real:      testset/real/{S..|T..}.png               (300 dpi renders)
  synthetic: testset/synthetic/{Y..}_{clean|degraded}.png
Output
  work/ocr/{engine}/{variant}/{image_id}.raw.txt and .norm.txt   (real set)
  work/ocr_synth/{engine}/{variant}/{image_id}.raw.txt and .norm.txt
  data/ocr_timings.csv          per page seconds (appended)
  data/engine_resources.csv     per run: pages, median s/page, peak memory (appended)

Engine settings
  tesseract  -l from config (default eng+hin), oem 1, psm 3; one thread per page process
  paddle     PP-OCRv5 mobile detector; recogniser routed by page script:
             devanagari_PP-OCRv5_mobile_rec for Hindi/bilingual pages, en_PP-OCRv5_mobile_rec otherwise
  easyocr    Reader(["hi", "en"])

Usage: python run_engines.py ENGINE --set real|synthetic [--device cpu|gpu] [--only ID ...]
       [--variant NAME] [--workers N]
"""
import argparse
import csv
import os
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil

from common import load_config, normalise_digits

CFG = load_config()
ROOT = Path(__file__).resolve().parent.parent
DATA = Path(CFG["paths"]["data_dir"])
WORK = Path(CFG["paths"]["work_dir"])


def images(set_name, only):
    """Yield (image_id, png_path, is_hindi_page)."""
    if set_name == "real":
        with open(DATA / "test_set.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        hindi = {"S01", "S02", "S03", "T01", "T02", "T03", "T04"}
        items = [(r["page_id"], ROOT / "testset" / "real" / f"{r['page_id']}.png", r["page_id"] in hindi) for r in rows]
    else:
        with open(DATA / "synthetic_set.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        items = [(f"{r['page_id']}_{kind}", ROOT / "testset" / "synthetic" / f"{r['page_id']}_{kind}.png",
                  r["script"] == "hindi_bilingual") for r in rows for kind in ("clean", "degraded")]
    return [it for it in items if not only or it[0] in only]


def out_dir(set_name, engine, variant):
    return WORK / ("ocr" if set_name == "real" else "ocr_synth") / engine / variant


def save(set_name, engine, variant, image_id, text, seconds):
    d = out_dir(set_name, engine, variant)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{image_id}.raw.txt").write_text(text, encoding="utf-8")
    (d / f"{image_id}.norm.txt").write_text(normalise_digits(text), encoding="utf-8")
    log = DATA / "ocr_timings.csv"
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["engine", "variant", "page_id", "seconds"])
        w.writerow([engine, variant, image_id, f"{seconds:.2f}"])


def log_resources(**row):
    log = DATA / "engine_resources.csv"
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
    print(row)


def lines_from_boxes(items):
    """items: (box_points, text). Group into lines by vertical centre, then sort left->right."""
    items = sorted(items, key=lambda it: sum(pt[1] for pt in it[0]) / len(it[0]))
    lines, current, line_y = [], [], None
    for box, text in items:
        ys = [pt[1] for pt in box]
        y, h = sum(ys) / len(ys), max(ys) - min(ys)
        if line_y is not None and abs(y - line_y) > max(h, 1) * 0.6:
            lines.append(current)
            current = []
        current.append((min(pt[0] for pt in box), text))
        line_y = y
    if current:
        lines.append(current)
    return "\n".join(" ".join(t for _, t in sorted(line)) for line in lines) + "\n"


def run_tesseract(set_name, items, variant, workers):
    t = CFG["tesseract"]
    lang = t["default_lang"]
    variant = variant or f"{lang.replace('+', '_')}_300_raw"
    peaks, times = [], []

    def job(item):
        image_id, png, _ = item
        # Output to a file, not a pipe: polling memory while a full pipe blocks would deadlock.
        base = out_dir(set_name, "tesseract", variant) / f"{image_id}.tess"
        base.parent.mkdir(parents=True, exist_ok=True)
        cmd = [t["exe"], str(png), str(base), "--tessdata-dir", t["tessdata_dir"], "-l", lang,
               "--oem", str(t["oem"]), "--psm", str(t["psm"])]
        start = time.perf_counter()
        proc = psutil.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env=dict(os.environ, OMP_THREAD_LIMIT="1"))
        peak = 0
        while proc.poll() is None:
            try:
                peak = max(peak, proc.memory_info().peak_wset)
            except psutil.Error:
                pass
            time.sleep(0.05)
        secs = time.perf_counter() - start
        txt = Path(f"{base}.txt")
        out = txt.read_text(encoding="utf-8")
        txt.unlink()
        save(set_name, "tesseract", variant, image_id, out, secs)
        peaks.append(peak)
        times.append(secs)
        print(f"tesseract {variant} {image_id} {secs:.1f}s")

    wall = time.perf_counter()
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(job, items))
    log_resources(engine="tesseract", variant=variant, set=set_name, device=f"cpu ({workers} parallel pages, 1 thread each)",
                  pages=len(items), load_s=0, median_s_per_page=round(statistics.median(times), 2),
                  wall_s=round(time.perf_counter() - wall, 1), peak_mem_gb=round(max(peaks) / 1e9, 2), gpu_mem_gb="")


def run_paddle(set_name, items, variant):
    from paddleocr import PaddleOCR
    variant = variant or "routed_300_raw"
    start = time.perf_counter()
    pipes = {}
    for key, rec in (("hi", "devanagari_PP-OCRv5_mobile_rec"), ("en", "en_PP-OCRv5_mobile_rec")):
        pipes[key] = PaddleOCR(text_detection_model_name="PP-OCRv5_mobile_det", text_recognition_model_name=rec,
                               use_doc_orientation_classify=False, use_doc_unwarping=False,
                               use_textline_orientation=False, enable_mkldnn=False)
    load_s = time.perf_counter() - start
    times = []
    for image_id, png, is_hindi in items:
        start = time.perf_counter()
        res = pipes["hi" if is_hindi else "en"].predict(str(png))[0]
        boxes = [(poly.tolist(), txt) for poly, txt in zip(res["rec_polys"], res["rec_texts"])]
        secs = time.perf_counter() - start
        save(set_name, "paddle", variant, image_id, lines_from_boxes(boxes), secs)
        times.append(secs)
        print(f"paddle {variant} {image_id} {secs:.1f}s", flush=True)
    log_resources(engine="paddle", variant=variant, set=set_name, device="cpu", pages=len(items),
                  load_s=round(load_s, 1), median_s_per_page=round(statistics.median(times), 2),
                  wall_s=round(sum(times), 1), peak_mem_gb=round(psutil.Process().memory_info().peak_wset / 1e9, 2),
                  gpu_mem_gb="")


def run_easyocr(set_name, items, variant, device):
    import easyocr
    import torch
    gpu = device == "gpu"
    variant = variant or "hi_en_300_raw"
    start = time.perf_counter()
    reader = easyocr.Reader(CFG["easyocr"]["langs"], gpu=gpu,
                            model_storage_directory=CFG["model_cache_env"]["EASYOCR_MODULE_PATH"])
    load_s = time.perf_counter() - start
    times = []
    for image_id, png, _ in items:
        start = time.perf_counter()
        res = reader.readtext(str(png))
        boxes = [([list(map(float, pt)) for pt in box], txt) for box, txt, _ in res]
        secs = time.perf_counter() - start
        save(set_name, "easyocr", variant, image_id, lines_from_boxes(boxes), secs)
        times.append(secs)
        print(f"easyocr {variant} {image_id} {secs:.1f}s", flush=True)
    log_resources(engine="easyocr", variant=variant, set=set_name,
                  device=f"gpu ({torch.cuda.get_device_name(0)})" if gpu else "cpu", pages=len(items),
                  load_s=round(load_s, 1), median_s_per_page=round(statistics.median(times), 2),
                  wall_s=round(sum(times), 1), peak_mem_gb=round(psutil.Process().memory_info().peak_wset / 1e9, 2),
                  gpu_mem_gb=round(torch.cuda.max_memory_allocated() / 1e9, 2) if gpu else "")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("engine", choices=["tesseract", "paddle", "easyocr"])
    ap.add_argument("--set", choices=["real", "synthetic"], required=True)
    ap.add_argument("--device", choices=["cpu", "gpu"], default="cpu")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--variant")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    todo = images(a.set, a.only)
    if a.engine == "tesseract":
        run_tesseract(a.set, todo, a.variant, a.workers)
    elif a.engine == "paddle":
        run_paddle(a.set, todo, a.variant)
    else:
        run_easyocr(a.set, todo, a.variant, a.device)

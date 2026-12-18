"""Tesseract parameter grid (languages x dpi x cleaning) over the 19-page real test set.

Images:  work/pages/{dpi}_{prep}/{page_id}.png   prep = raw | clean
Output:  work/ocr/{engine}/{variant}/{page_id}.raw.txt   (engine output, untouched)
         work/ocr/{engine}/{variant}/{page_id}.norm.txt  (Devanagari digits -> Latin)
Timings: data/ocr_timings.csv (appended)

Usage: python run_ocr.py prepare
       python run_ocr.py tesseract [--workers N]
(PaddleOCR / EasyOCR and the timed engine comparison: scripts/run_engines.py)
"""
import argparse
import csv
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import load_config, normalise_digits, render_page
from preprocess import clean

CFG = load_config()
WORK = Path(CFG["paths"]["work_dir"])
DATA = Path(CFG["paths"]["data_dir"])
INPUT = Path(CFG["paths"]["input_dir"])
TESS_LANGS = ["eng", "hin", "hin+eng", "eng+hin"]
PREPS = ["raw", "clean"]


def test_pages():
    with open(DATA / "test_set.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def image_path(page_id, dpi, prep):
    return WORK / "pages" / f"{dpi}_{prep}" / f"{page_id}.png"


def write_outputs(engine, variant, page_id, text, seconds):
    out = WORK / "ocr" / engine / variant
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{page_id}.raw.txt").write_text(text, encoding="utf-8")
    (out / f"{page_id}.norm.txt").write_text(normalise_digits(text), encoding="utf-8")
    log = DATA / "ocr_timings.csv"
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["engine", "variant", "page_id", "seconds"])
        w.writerow([engine, variant, page_id, f"{seconds:.2f}"])


def prepare():
    rows = []
    for p in test_pages():
        pdf = INPUT / p["folder"] / p["file"]
        for dpi in CFG["render"]["dpis"]:
            raw = render_page(pdf, int(p["page"]), dpi, image_path(p["page_id"], dpi, "raw"))
            cleaned = image_path(p["page_id"], dpi, "clean")
            cleaned.parent.mkdir(parents=True, exist_ok=True)
            angle = clean(raw, cleaned)
            rows.append({"page_id": p["page_id"], "dpi": dpi, "deskew_deg": f"{angle:.2f}"})
            print(p["page_id"], dpi, f"deskew {angle:.2f}")
    with open(DATA / "preprocess_log.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def tesseract_job(page_id, dpi, prep, lang):
    t = CFG["tesseract"]
    variant = f"{lang.replace('+', '_')}_{dpi}_{prep}"
    if (WORK / "ocr" / "tesseract" / variant / f"{page_id}.raw.txt").exists():
        return
    cmd = [t["exe"], str(image_path(page_id, dpi, prep)), "stdout",
           "--tessdata-dir", t["tessdata_dir"], "-l", lang,
           "--oem", str(t["oem"]), "--psm", str(t["psm"])]
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    start = time.perf_counter()
    res = subprocess.run(cmd, capture_output=True, timeout=t["timeout_s"], env=env)
    secs = time.perf_counter() - start
    if res.returncode != 0:
        print("FAIL", variant, page_id, res.stderr.decode("utf-8", "replace")[:200])
        return
    write_outputs("tesseract", variant, page_id, res.stdout.decode("utf-8"), secs)
    print(f"tesseract {variant} {page_id} {secs:.1f}s")


def run_tesseract(workers):
    jobs = [(p["page_id"], dpi, prep, lang)
            for p in test_pages() for dpi in CFG["render"]["dpis"] for prep in PREPS for lang in TESS_LANGS]
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(lambda j: tesseract_job(*j), jobs))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["prepare", "tesseract"])
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    if a.step == "prepare":
        prepare()
    else:
        run_tesseract(a.workers)

"""Build the synthetic test set from born-digital PDFs (input/text_pdfs).

For each selected page:
  testset/synthetic/{id}_clean.png     300 dpi grayscale render
  testset/synthetic/{id}_degraded.png  150 dpi render + blur + slight rotation + noise
  testset/synthetic/{id}.gt.txt        the PDF's own text layer (ground truth)
and data/synthetic_set.csv describing the set and the degradation applied.

Selection (30 pages): every gazette page (Hindi/bilingual and their English parts) plus
English CDSCO pages spread across the other documents. Only pages whose text is visible
born-digital text (no invisible render-type-3 text, no full-page image) are used.
"""
import csv
from pathlib import Path

import cv2
import fitz
import numpy as np

from common import load_config

CFG = load_config()
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "testset" / "synthetic"
INPUT = Path(CFG["paths"]["input_dir"]) / "text_pdfs"

SELECTION = [
    # bilingual gazettes (15 pages)
    ("2019_gazette_hindi_english.pdf", [1, 2, 3, 4]),
    ("2022_gazette_hindi_english_device.pdf", [1, 2]),
    ("2025_gazette_hindi_english.pdf", [1, 2]),
    ("2025_gazette_hindi_english_device.pdf", [1, 2, 3]),
    ("2026_gazette_hindi_english.pdf", [1, 2, 3, 4]),
    # English CDSCO documents (15 pages)
    ("2017_cdsco_device_document.pdf", [1, 3, 4]),
    ("2020_cdsco_device_document.pdf", [2, 3, 4]),
    ("2023_cdsco_device_document.pdf", [1, 5]),
    ("2025_cdsco_document.pdf", [1, 3]),
    ("cdsco_device_guidance_12p.pdf", [2, 5, 8, 11, 12]),
]

DEGRADE = {"dpi": 150, "blur_sigma": 0.9, "max_rotation_deg": 1.5, "noise_sigma": 12}


def degrade(gray, seed):
    rng = np.random.default_rng(seed)
    img = cv2.GaussianBlur(gray, (0, 0), DEGRADE["blur_sigma"])
    angle = float(rng.uniform(-DEGRADE["max_rotation_deg"], DEGRADE["max_rotation_deg"]))
    h, w = img.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    img = cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
    noise = rng.normal(0, DEGRADE["noise_sigma"], img.shape)
    img = np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    return img, angle


def render_gray(page, dpi):
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows, n = [], 0
    for fname, pages in SELECTION:
        with fitz.open(INPUT / fname) as doc:
            for pno in pages:
                page = doc[pno - 1]
                types = {t["type"] for t in page.get_texttrace()}
                assert 3 not in types, f"{fname} p{pno}: has invisible (OCR-layer) text ({types})"
                n += 1
                sid = f"Y{n:02d}"
                text = page.get_text(sort=True)
                (OUT / f"{sid}.gt.txt").write_text(text, encoding="utf-8")
                cv2.imwrite(str(OUT / f"{sid}_clean.png"), render_gray(page, 300))
                img, angle = degrade(render_gray(page, DEGRADE["dpi"]), seed=n)
                cv2.imwrite(str(OUT / f"{sid}_degraded.png"), img)
                dev = sum("ऀ" <= c <= "ॿ" for c in text)
                rows.append({"page_id": sid, "file": fname, "page": pno,
                             "script": "hindi_bilingual" if dev > 20 else "english",
                             "gt_chars": len(text.strip()), "devanagari_chars": dev,
                             "degraded_rotation_deg": f"{angle:.2f}",
                             "degraded": f"{DEGRADE['dpi']} dpi, gaussian blur sigma {DEGRADE['blur_sigma']}, "
                                         f"rotation {angle:.2f} deg, gaussian noise sigma {DEGRADE['noise_sigma']}"})
                print(sid, fname, pno, rows[-1]["script"], f"rot {angle:.2f}")
    with open(Path(CFG["paths"]["data_dir"]) / "synthetic_set.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()

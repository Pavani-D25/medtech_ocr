"""Inventory every input PDF: checksum vs manifest, pages, text layer, scan resolution.

Writes data/inventory_files.csv (one row per file) and data/inventory_pages.csv (one row per page).
"""
import csv
import hashlib
import re
from pathlib import Path

import fitz

from common import load_config

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
LATIN = re.compile(r"[A-Za-z]")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def page_info(page):
    text = page.get_text()
    chars = len(text.strip())
    images = page.get_images(full=True)
    # effective DPI of the largest image on the page
    dpi = ""
    if images:
        best = max(images, key=lambda im: im[2] * im[3])
        rects = page.get_image_rects(best[0])
        if rects and rects[0].width > 0:
            dpi = round(best[2] / (rects[0].width / 72))
    return {
        "width_pt": round(page.rect.width),
        "height_pt": round(page.rect.height),
        "text_chars": chars,
        "devanagari_chars": len(DEVANAGARI.findall(text)),
        "latin_chars": len(LATIN.findall(text)),
        "images": len(images),
        "image_dpi": dpi,
        "rotation": page.rotation,
    }


def main():
    cfg = load_config()
    input_dir = Path(cfg["paths"]["input_dir"])
    data_dir = Path(cfg["paths"]["data_dir"])
    manifest = {}
    with open(cfg["paths"]["manifest"], encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            manifest[(row["folder"], row["file"])] = row

    file_rows, page_rows = [], []
    pdfs = sorted(input_dir.glob("*/*.pdf"))
    for pdf in pdfs:
        folder = pdf.parent.name
        m = manifest.get((folder, pdf.name))
        digest = sha256(pdf)
        with fitz.open(pdf) as doc:
            pages = [page_info(p) for p in doc]
            producer = (doc.metadata or {}).get("producer", "")
        for i, p in enumerate(pages, 1):
            page_rows.append({"folder": folder, "file": pdf.name, "page": i, **p})
        text_pages = sum(1 for p in pages if p["text_chars"] > 50)
        dpis = [p["image_dpi"] for p in pages if p["image_dpi"]]
        file_rows.append({
            "folder": folder,
            "file": pdf.name,
            "pages": len(pages),
            "manifest_pages": m["pages"] if m else "",
            "bytes": pdf.stat().st_size,
            "sha256_ok": (m is not None and m["source_sha256"] == digest),
            "pages_with_text_layer": text_pages,
            "devanagari_chars": sum(p["devanagari_chars"] for p in pages),
            "latin_chars": sum(p["latin_chars"] for p in pages),
            "median_image_dpi": sorted(dpis)[len(dpis) // 2] if dpis else "",
            "producer": producer,
        })
    missing = set(manifest) - {(r["folder"], r["file"]) for r in file_rows}

    for name, rows in (("inventory_files.csv", file_rows), ("inventory_pages.csv", page_rows)):
        with open(data_dir / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    print(f"{len(file_rows)} files, {len(page_rows)} pages; missing from disk: {sorted(missing) or 'none'}")
    for r in file_rows:
        print(f"{r['folder']:9} {r['file'][:48]:48} p={r['pages']:>3} sha_ok={r['sha256_ok']!s:5} "
              f"txt={r['pages_with_text_layer']:>3} dev={r['devanagari_chars']:>6} lat={r['latin_chars']:>6} dpi={r['median_image_dpi']}")


if __name__ == "__main__":
    main()

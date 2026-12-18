"""Survey which digit script the scanned Hindi gazettes actually print.

OCRs every page of the given PDFs with Tesseract eng+hin at 300 dpi (the setting that,
in the test set, almost never invents Devanagari digits) and counts Latin vs Devanagari
digits per page. Pages with many Devanagari digits are candidates for a visual check.
Writes data/results/digit_script_survey.csv.
"""
import csv
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import load_config, render_page

CFG = load_config()
WORK = Path(CFG["paths"]["work_dir"])
FILES = ["scanned/2010_gazette_hindi.pdf", "scanned/2012_gazette_hindi.pdf"]


def ocr_page(pdf, page_no):
    png = render_page(pdf, page_no, 300, WORK / "survey" / f"{pdf.stem}_p{page_no:03d}.png")
    t = CFG["tesseract"]
    out = subprocess.run([t["exe"], str(png), "stdout", "--tessdata-dir", t["tessdata_dir"], "-l", "eng+hin",
                          "--oem", str(t["oem"]), "--psm", str(t["psm"])],
                         capture_output=True, timeout=t["timeout_s"], env=dict(os.environ, OMP_THREAD_LIMIT="1"))
    text = out.stdout.decode("utf-8")
    (png.with_suffix(".txt")).write_text(text, encoding="utf-8")
    return {"file": pdf.name, "page": page_no,
            "latin_digits": sum(c in "0123456789" for c in text),
            "devanagari_digits": sum("०" <= c <= "९" for c in text)}


def main():
    import fitz
    jobs = []
    for rel in FILES:
        pdf = Path(CFG["paths"]["input_dir"]) / rel
        with fitz.open(pdf) as d:
            jobs += [(pdf, i) for i in range(1, len(d) + 1)]
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(lambda j: ocr_page(*j), jobs))
    out = Path(CFG["paths"]["data_dir"]) / "results" / "digit_script_survey.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()

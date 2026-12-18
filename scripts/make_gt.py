"""Create ground-truth files data/ground_truth/{page_id}.json for the 19-page real test set.

The editable source is testset/real/{page_id}.txt: number/date-bearing lines for each page
(S pages transcribed by Claude from the image; T pages taken from the PDF text layer with
Hindi month names repaired). Lines starting with # are comments. Numbers and dates are
extracted with the same rules (scripts/numtok.py) that score the OCR output.

STATUS: written by Claude, unverified. Correct the .txt files and re-run this script.
"""
import csv
import json
from pathlib import Path

from common import load_config
from numtok import extract_dates, extract_numbers

CFG = load_config()
ROOT = Path(__file__).resolve().parent.parent
DATA = Path(CFG["paths"]["data_dir"])
GT = DATA / "ground_truth"
REAL = ROOT / "testset" / "real"

# Legacy-font text layers garble some Hindi month names; the digits beside them are intact.
# Checked against the rendered pages (T01-T04). Also used by synthetic-set scoring.
TEXT_LAYER_MONTH_REPAIRS = {
    "िनवरी": "जनवरी",
    "जसतम् बर": "सितम्बर",
    "जसतंबर": "सितंबर",
    "अगस्ट्त": "अगस्त",
}


def main():
    GT.mkdir(exist_ok=True)
    with open(DATA / "test_set.csv", encoding="utf-8") as f:
        pages = list(csv.DictReader(f))
    for p in pages:
        src = REAL / f"{p['page_id']}.txt"
        lines = src.read_text(encoding="utf-8").splitlines()
        text = "\n".join(l for l in lines if not l.startswith("#"))
        gt = {"page_id": p["page_id"], "file": p["file"], "page": int(p["page"]),
              "status": "written by Claude, unverified",
              "source": f"testset/real/{src.name}",
              "numbers": extract_numbers(text), "dates": extract_dates(text)}
        (GT / f"{p['page_id']}.json").write_text(json.dumps(gt, ensure_ascii=False, indent=1), encoding="utf-8")
        print(p["page_id"], len(gt["numbers"]), "numbers", len(gt["dates"]), "dates")


if __name__ == "__main__":
    main()

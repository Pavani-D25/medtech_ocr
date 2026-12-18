"""Score OCR output on the synthetic set against the PDFs' own text layers.

Per image (Yxx_clean / Yxx_degraded) and engine/variant:
  cer, wer            edit distance / ground-truth length, on whitespace-normalised text
                      (reading-order sensitive: column/table order differences count as errors)
  word_recall         order-free: share of ground-truth words found anywhere in the output
  latin_cer           CER over the Latin-script words only (letters/digits/punctuation)
  devanagari_cer      CER over the Devanagari words only. CAUTION: the gazettes' text layers
                      encode Hindi with a legacy font mapping, so the Hindi ground truth itself
                      is partly wrong (e.g. "प्रकाजित" for "प्रकाशित"); this is an upper bound
                      on the true error, useful for comparing engines, not as an absolute figure.
  numbers / dates     same extraction and matching as the real set
  digit runs          every maximal run of digits (e.g. "22042021-226709" -> 22042021, 226709),
                      matched as a multiset. Insensitive to how separators/line breaks split a
                      number in the text layer, still sensitive to any wrong or missing digit.
Writes data/results/synthetic_page_scores.csv and synthetic_summary.csv.
"""
import csv
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from common import load_config, normalise_digits
from make_gt import TEXT_LAYER_MONTH_REPAIRS
from numtok import extract_dates, extract_numbers, match_score

CFG = load_config()
ROOT = Path(__file__).resolve().parent.parent
DATA = Path(CFG["paths"]["data_dir"])
SYN = ROOT / "testset" / "synthetic"
OCR = Path(CFG["paths"]["work_dir"]) / "ocr_synth"
OUT = DATA / "results"
DEV = re.compile(r"[ऀ-ॿ]")
LATIN = re.compile(r"[A-Za-z0-9]")
DIGITS = re.compile(r"[0-9]+")


def norm_text(t):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", normalise_digits(t))).strip()


def words(t):
    return t.split()


def script_stream(ws, pattern, exclude=None):
    return " ".join(w for w in ws if pattern.search(w) and not (exclude and exclude.search(w)))


def score(gt_raw, ocr_raw):
    gt, oc = norm_text(gt_raw), norm_text(ocr_raw)
    gw, ow = words(gt), words(oc)
    lat_g, lat_o = script_stream(gw, LATIN, DEV), script_stream(ow, LATIN, DEV)
    dev_g, dev_o = script_stream(gw, DEV), script_stream(ow, DEV)
    gt_dates_text = gt_raw
    for garbled, month in TEXT_LAYER_MONTH_REPAIRS.items():
        gt_dates_text = gt_dates_text.replace(garbled, month)
    nm, ng, npred, _, _ = match_score(extract_numbers(gt_raw), extract_numbers(ocr_raw))
    dm, dg, dpred, _, _ = match_score(extract_dates(gt_dates_text), extract_dates(ocr_raw))
    rm, rg, rpred, _, _ = match_score(DIGITS.findall(normalise_digits(gt_raw)), DIGITS.findall(normalise_digits(ocr_raw)))
    return {
        "gt_chars": len(gt), "char_dist": Levenshtein.distance(gt, oc),
        "gt_words": len(gw), "word_dist": Levenshtein.distance(gw, ow),
        "word_found": sum((Counter(gw) & Counter(ow)).values()),
        "lat_chars": len(lat_g), "lat_dist": Levenshtein.distance(lat_g, lat_o),
        "dev_chars": len(dev_g), "dev_dist": Levenshtein.distance(dev_g, dev_o),
        "num_gt": ng, "num_pred": npred, "num_match": nm,
        "date_gt": dg, "date_pred": dpred, "date_match": dm,
        "run_gt": rg, "run_pred": rpred, "run_match": rm,
    }


def main():
    with open(DATA / "synthetic_set.csv", encoding="utf-8") as f:
        meta = {r["page_id"]: r for r in csv.DictReader(f)}
    rows = []
    for norm_file in sorted(OCR.glob("*/*/*.norm.txt")):
        engine, variant = norm_file.parent.parent.name, norm_file.parent.name
        image_id = norm_file.name.split(".")[0]
        pid, condition = image_id.split("_")
        gt = (SYN / f"{pid}.gt.txt").read_text(encoding="utf-8")
        rows.append({"engine": engine, "variant": variant, "image_id": image_id, "page_id": pid,
                     "condition": condition, "script": meta[pid]["script"],
                     **score(gt, norm_file.read_text(encoding="utf-8"))})

    # Summaries compare engines on the same images only: those every engine has an output for.
    per_engine = defaultdict(set)
    for r in rows:
        per_engine[(r["engine"], r["variant"])].add(r["image_id"])
    common = set.intersection(*per_engine.values()) if per_engine else set()
    print(f"summary over {len(common)} images common to all {len(per_engine)} engine runs")
    agg = defaultdict(lambda: defaultdict(int))
    for r in (r for r in rows if r["image_id"] in common):
        for script in ("all", r["script"]):
            a = agg[(r["engine"], r["variant"], r["condition"], script)]
            a["pages"] += 1
            for k, v in r.items():
                if isinstance(v, int):
                    a[k] += v

    def ratio(x, y):
        return round(x / y, 4) if y else ""

    summary = [{"engine": e, "variant": v, "condition": c, "script": s, "pages": a["pages"],
                "cer": ratio(a["char_dist"], a["gt_chars"]), "wer": ratio(a["word_dist"], a["gt_words"]),
                "word_recall": ratio(a["word_found"], a["gt_words"]),
                "latin_cer": ratio(a["lat_dist"], a["lat_chars"]),
                "devanagari_cer": ratio(a["dev_dist"], a["dev_chars"]),
                "num_recall": ratio(a["num_match"], a["num_gt"]), "num_precision": ratio(a["num_match"], a["num_pred"]),
                "date_recall": ratio(a["date_match"], a["date_gt"]), "date_precision": ratio(a["date_match"], a["date_pred"]),
                "digitrun_recall": ratio(a["run_match"], a["run_gt"]), "digitrun_precision": ratio(a["run_match"], a["run_pred"]),
                "num_match": a["num_match"], "num_gt": a["num_gt"], "date_match": a["date_match"], "date_gt": a["date_gt"]}
               for (e, v, c, s), a in sorted(agg.items())]
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in (("synthetic_page_scores.csv", rows), ("synthetic_summary.csv", summary)):
        with open(OUT / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
    print(f"{len(rows)} image scores, {len(summary)} summary rows")


if __name__ == "__main__":
    main()

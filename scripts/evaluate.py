"""Score every OCR output against the number/date ground truth.

Outputs (data/results/):
  page_scores.csv     one row per engine/variant/page/text_kind (raw | norm)
  summary.csv         aggregated per engine/variant/text_kind and page group
  errors.csv          every number/date mismatch, with substitutions paired up
                      (e.g. expected 2010, got 2070)
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

from common import load_config
from numtok import extract_dates, extract_numbers, match_score

CFG = load_config()
DATA = Path(CFG["paths"]["data_dir"])
OCR = Path(CFG["paths"]["work_dir"]) / "ocr"
OUT = DATA / "results"
HINDI_PAGES = {"S01", "S02", "S03", "T01", "T02", "T03", "T04"}


def groups_for(page_id):
    g = ["all", "scanned" if page_id.startswith("S") else "text_pdf_render"]
    g.append("hindi_bilingual" if page_id in HINDI_PAGES else "english_only")
    return g


def levenshtein(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def pair_errors(missing, extra):
    """Pair each missing GT value with the closest wrong OCR value (substitution) when similar."""
    missing, extra = list(missing.elements()), list(extra.elements())
    pairs = []
    for m in sorted(missing, key=len, reverse=True):
        best = min(extra, key=lambda e: levenshtein(m, e), default=None)
        if best is not None and levenshtein(m, best) <= max(1, len(m) // 2):
            pairs.append(("substituted", m, best))
            extra.remove(best)
        else:
            pairs.append(("missed", m, ""))
    pairs += [("spurious", "", e) for e in extra]
    return pairs


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    gt = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (DATA / "ground_truth").glob("*.json")}
    page_rows, error_rows = [], []
    for raw_file in sorted(OCR.glob("*/*/*.raw.txt")):
        engine, variant, page_id = raw_file.parent.parent.name, raw_file.parent.name, raw_file.name.split(".")[0]
        if page_id not in gt:
            continue
        g = gt[page_id]
        texts = {"raw": raw_file.read_text(encoding="utf-8"),
                 "norm": raw_file.with_name(f"{page_id}.norm.txt").read_text(encoding="utf-8")}
        for kind, text in texts.items():
            normalise = kind == "norm"
            nums = extract_numbers(text, normalise=normalise)
            dates = extract_dates(text, normalise=normalise)
            nm, ng, npred, nmiss, nextra = match_score(g["numbers"], nums)
            dm, dg, dpred, dmiss, dextra = match_score(g["dates"], dates)
            page_rows.append({"engine": engine, "variant": variant, "page_id": page_id, "text_kind": kind,
                              "num_gt": ng, "num_pred": npred, "num_match": nm,
                              "date_gt": dg, "date_pred": dpred, "date_match": dm})
            if kind == "norm":
                for etype, exp, got in pair_errors(nmiss, nextra):
                    error_rows.append({"engine": engine, "variant": variant, "page_id": page_id, "file": g["file"],
                                       "page": g["page"], "field": "number", "error": etype, "expected": exp, "got": got})
                for etype, exp, got in pair_errors(dmiss, dextra):
                    error_rows.append({"engine": engine, "variant": variant, "page_id": page_id, "file": g["file"],
                                       "page": g["page"], "field": "date", "error": etype, "expected": exp, "got": got})

    agg = defaultdict(lambda: defaultdict(int))
    for r in page_rows:
        for grp in groups_for(r["page_id"]):
            a = agg[(r["engine"], r["variant"], r["text_kind"], grp)]
            a["pages"] += 1
            for k in ("num_gt", "num_pred", "num_match", "date_gt", "date_pred", "date_match"):
                a[k] += r[k]
    summary = []
    for (engine, variant, kind, grp), a in sorted(agg.items()):
        def ratio(x, y):
            return round(x / y, 4) if y else ""
        summary.append({"engine": engine, "variant": variant, "text_kind": kind, "group": grp, "pages": a["pages"],
                        "num_recall": ratio(a["num_match"], a["num_gt"]),
                        "num_precision": ratio(a["num_match"], a["num_pred"]),
                        "date_recall": ratio(a["date_match"], a["date_gt"]),
                        "date_precision": ratio(a["date_match"], a["date_pred"]),
                        **{k: a[k] for k in ("num_gt", "num_pred", "num_match", "date_gt", "date_pred", "date_match")}})

    for name, rows in (("page_scores.csv", page_rows), ("summary.csv", summary), ("errors.csv", error_rows)):
        with open(OUT / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    print(f"{len(page_rows)} page scores, {len(summary)} summary rows, {len(error_rows)} errors")


if __name__ == "__main__":
    main()

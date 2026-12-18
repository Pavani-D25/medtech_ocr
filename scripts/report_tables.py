"""Build markdown tables for docs/step1_report.md and the full error appendix.

Writes docs/step1_tables.md (every table quoted in the report) and docs/step1_errors.md
(every number/date error on the real set for the configurations in ERROR_CONFIGS).
"""
import csv
from collections import defaultdict
from pathlib import Path

from common import load_config

CFG = load_config()
DATA = Path(CFG["paths"]["data_dir"])
RESULTS = DATA / "results"
DOCS = Path(CFG["paths"]["docs_dir"])
OCR = Path(CFG["paths"]["work_dir"]) / "ocr"

ENGINES = [("llm", "qwen3_8_27b_q4", "LLM: Qwen3.8-27B Q4 (Kaggle)"),
           ("tesseract", "eng_hin_300_raw", "Tesseract 5.5.3 eng+hin"),
           ("paddle", "routed_300_raw", "PaddleOCR 3.8 PP-OCRv5 mobile"),
           ("easyocr", "hi_en_300_raw", "EasyOCR 1.7.2 hi+en")]
ERROR_CONFIGS = [("llm", "qwen3_8_27b_q4"), ("tesseract", "eng_hin_300_raw"), ("tesseract", "hin_eng_300_raw"),
                 ("paddle", "routed_300_raw"), ("easyocr", "hi_en_300_raw")]
LANGS = ("eng", "hin", "hin_eng", "eng_hin")


def load(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def pct(x):
    return f"{float(x) * 100:.1f}%" if x not in ("", None) else "–"


def lang_label(lang):
    return f"`{lang.replace('_', '+')}`"


def devanagari_digit_count(engine, variant):
    return sum(sum("०" <= c <= "९" for c in p.read_text(encoding="utf-8"))
               for p in (OCR / engine / variant).glob("*.raw.txt"))


def confusion_1_7():
    c = defaultdict(int)
    for r in load(RESULTS / "digit_confusions.csv"):
        if r["expected_digit"] == "1" and r["got_digit"] == "7":
            c[(r["engine"], r["variant"])] += int(r["count"])
    return c


def real_row(s, engine, variant, group, kind="norm"):
    r = s.get((engine, variant, kind, group))
    if not r:
        return "– | – | – | –"
    return (f"{pct(r['num_recall'])} ({r['num_match']}/{r['num_gt']}) | {pct(r['num_precision'])} | "
            f"{pct(r['date_recall'])} ({r['date_match']}/{r['date_gt']}) | {pct(r['date_precision'])}")


REAL_GROUPS = (("all", "All 19 pages"), ("hindi_bilingual", "Hindi / bilingual pages (S01–S03, T01–T04)"),
               ("english_only", "English-only pages (12)"), ("scanned", "Scanned pages only (S01–S14)"))


def main():
    s = {(r["engine"], r["variant"], r["text_kind"], r["group"]): r for r in load(RESULTS / "summary.csv")}
    c17 = confusion_1_7()
    engines = [e for e in ENGINES if (e[0], e[1], "norm", "all") in s]
    out = []

    out.append("## Table A – Tesseract language settings (real set, 300 dpi, no cleaning, normalised text)\n")
    for group, title in REAL_GROUPS[:3]:
        out += [f"\n**{title}**\n", "| -l | numbers found | number precision | dates found | date precision |",
                "|---|---|---|---|---|"]
        out += [f"| {lang_label(l)} | {real_row(s, 'tesseract', f'{l}_300_raw', group)} |" for l in LANGS]

    out.append("\n## Table B – Digit normalisation (real set, all 19 pages)\n")
    out += ["| engine / -l | Devanagari digits in output | numbers found: raw → normalised | dates found: raw → normalised |",
            "|---|---|---|---|"]
    rows = [("tesseract", f"{l}_300_raw", f"Tesseract {lang_label(l)}") for l in LANGS] + \
           [(e, v, lab) for e, v, lab in engines if e != "tesseract"]
    for engine, variant, label in rows:
        raw, norm = s.get((engine, variant, "raw", "all")), s.get((engine, variant, "norm", "all"))
        if raw and norm:
            out.append(f"| {label} | {devanagari_digit_count(engine, variant)} | {pct(raw['num_recall'])} → "
                       f"{pct(norm['num_recall'])} | {pct(raw['date_recall'])} → {pct(norm['date_recall'])} |")

    out.append("\n## Table C – Resolution and cleaning (Tesseract, real set, normalised text, all pages)\n")
    out += ["| -l | dpi | cleaning | numbers found | dates found | Latin 1 read as 7 |", "|---|---|---|---|---|---|"]
    for l in ("eng", "eng_hin", "hin_eng", "hin"):
        for dpi in (300, 400):
            for prep in ("raw", "clean"):
                v = f"{l}_{dpi}_{prep}"
                r = s[("tesseract", v, "norm", "all")]
                out.append(f"| {lang_label(l)} | {dpi} | {'deskew+CLAHE+Otsu' if prep == 'clean' else 'none'} | "
                           f"{pct(r['num_recall'])} | {pct(r['date_recall'])} | {c17.get(('tesseract', v), 0)} |")

    out.append("\n## Table D – Engine comparison on the real set (300 dpi, normalised text)\n")
    for group, title in REAL_GROUPS:
        out += [f"\n**{title}**\n", "| engine | numbers found | number precision | dates found | date precision |",
                "|---|---|---|---|---|"]
        out += [f"| {label} | {real_row(s, e, v, group)} |" for e, v, label in engines]
    out.append("\n**Latin 1 read as 7 (real set):** " +
               ", ".join(f"{label}: {c17.get((e, v), 0)}" for e, v, label in engines) + "\n")

    syn = {(r["engine"], r["variant"], r["condition"], r["script"]): r for r in load(RESULTS / "synthetic_summary.csv")}
    out.append("\n## Table E – Synthetic set (born-digital pages; the PDF text layer is the ground truth)\n")
    out.append("Engines are compared on the same images only: those every engine finished (column n).\n")
    out.append("CER/WER are reading-order sensitive; word recall is order-free. Devanagari CER is measured "
               "against a legacy-encoded text layer and is an upper bound (see report).\n")
    for script, title in (("all", "All pages"), ("english", "English pages"),
                          ("hindi_bilingual", "Hindi / bilingual pages")):
        out += [f"\n**{title}**\n",
                "| engine | image | n | CER | WER | word recall | Latin CER | Devanagari CER | numbers found | digit runs found / precision | dates found |",
                "|---|---|---|---|---|---|---|---|---|---|---|"]
        for engine, variant, label in ENGINES:
            for cond in ("clean", "degraded"):
                r = syn.get((engine, variant, cond, script))
                if r:
                    out.append(f"| {label} | {cond} | {r['pages']} | {pct(r['cer'])} | {pct(r['wer'])} | {pct(r['word_recall'])} | "
                               f"{pct(r['latin_cer'])} | {pct(r['devanagari_cer'])} | "
                               f"{pct(r['num_recall'])} ({r['num_match']}/{r['num_gt']}) | "
                               f"{pct(r['digitrun_recall'])} / {pct(r['digitrun_precision'])} | "
                               f"{pct(r['date_recall'])} ({r['date_match']}/{r['date_gt']}) |")

    out.append("\n## Table G – All four engines on the 5 benchmark pages (S01, S03, S07, S08, S09)\n")
    out.append("PaddleOCR and EasyOCR were only run on these 5 pages (see report). raw = engine output as is; "
               "norm = Devanagari digits converted to Latin.\n")
    out += ["| engine | text | numbers found | number precision | dates found | date precision |",
            "|---|---|---|---|---|---|"]
    bench = [("tesseract", "bench_eng_hin_cpu", "Tesseract eng+hin"),
             ("paddle", "bench_routed_cpu", "PaddleOCR PP-OCRv5 mobile"),
             ("easyocr", "bench_hi_en_cpu", "EasyOCR hi+en"),
             ("llm", "qwen3_8_27b_q4", "LLM Qwen3.8-27B Q4")]
    bench_pages = {"S01", "S03", "S07", "S08", "S09"}
    tot = defaultdict(lambda: [0] * 6)
    for r in load(RESULTS / "page_scores.csv"):
        if (r["engine"], r["variant"]) in {(e, v) for e, v, _ in bench} and r["page_id"] in bench_pages:
            t = tot[(r["engine"], r["variant"], r["text_kind"])]
            for i, f in enumerate(("num_match", "num_gt", "num_pred", "date_match", "date_gt", "date_pred")):
                t[i] += int(r[f])
    for e, v, label in bench:
        for kind in ("raw", "norm"):
            t = tot.get((e, v, kind))
            if t and t[1]:
                out.append(f"| {label} | {kind} | {pct(t[0] / t[1])} ({t[0]}/{t[1]}) | {pct(t[0] / t[2] if t[2] else '')} | "
                           f"{pct(t[3] / t[4])} ({t[3]}/{t[4]}) | {pct(t[3] / t[5] if t[5] else '')} |")

    out.append("\n## Table F – Speed and memory\n")
    out += ["| engine run | device | pages | median s/page | model load s | peak RAM GB | GPU mem GB |",
            "|---|---|---|---|---|---|---|"]
    for r in load(DATA / "engine_resources.csv"):
        if r["engine"] == "llm":
            continue  # per-run rows depend on restarts; LLM speed is summarised from all pages below
        out.append(f"| {r['engine']} `{r['variant']}` ({r['set']}) | {r['device']} | {r['pages']} | "
                   f"{r['median_s_per_page']} | {r['load_s']} | {r['peak_mem_gb']} | {r['gpu_mem_gb'] or '–'} |")
    page_s = defaultdict(list)
    for r in load(DATA / "ocr_timings.csv"):
        if r["engine"] == "llm":
            page_s["synthetic" if r["page_id"].startswith("Y") else "real"].append(float(r["seconds"]))
    reqs = [r for r in load(DATA / "llm_requests.csv")]
    for set_name, secs in sorted(page_s.items()):
        secs.sort()
        strip_s = sorted(float(r["seconds"]) for r in reqs if r["set"] == set_name)
        out.append(f"| llm `qwen3_8_27b_q4` ({set_name}) | Kaggle GPU via Cloudflare tunnel | {len(secs)} | "
                   f"{secs[len(secs) // 2]:.1f} (incl. retries; median strip {strip_s[len(strip_s) // 2]:.1f} s) | "
                   f"– | remote (local client < 0.1) | 18.7 (on Kaggle) |")
    (DOCS / "step1_tables.md").write_text("\n".join(out) + "\n", encoding="utf-8")

    errors = load(RESULTS / "errors.csv")
    e_out = ["# Step 1 – every number and date error on the real test set\n",
             "Generated by `scripts/report_tables.py` from `data/results/errors.csv`, which holds the errors "
             "for every tested setting (including all 16 Tesseract grid variants).\n",
             "**Ground truth status: written by Claude, unverified** (`testset/real/*.txt`). "
             "A listed error can therefore also be a ground-truth mistake.\n",
             "Error kinds: **substituted** = a wrong value in place of the correct one; "
             "**missed** = correct value absent from the output; **spurious** = a value not on the page "
             "(or output more often than it appears). Dates are ISO yyyy-mm-dd. Page = page inside the PDF.\n"]
    for engine, variant in ERROR_CONFIGS:
        rows = [r for r in errors if r["engine"] == engine and r["variant"] == variant]
        if not rows:
            continue
        e_out += [f"\n## {engine} `{variant}` – {len(rows)} errors\n",
                  "| page_id | file | page | field | error | correct value | OCR value |", "|---|---|---|---|---|---|---|"]
        e_out += [f"| {r['page_id']} | {r['file']} | {r['page']} | {r['field']} | {r['error']} | "
                  f"{r['expected'] or '–'} | {r['got'] or '–'} |" for r in rows]
    (DOCS / "step1_errors.md").write_text("\n".join(e_out) + "\n", encoding="utf-8")
    print("wrote", DOCS / "step1_tables.md", "and", DOCS / "step1_errors.md")


if __name__ == "__main__":
    main()

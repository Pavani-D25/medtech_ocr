"""Build app/ocr_viewer.html: a self-contained viewer for the OCR results on the real test set.

For each page: the page image (downscaled JPEG, embedded), the LLM text with numbers and dates
marked, extracted fields (document type, file no., notification no., dates, Acts/Rules, PIN codes,
phones, e-mails), and a number-by-number comparison with Tesseract eng+hin.

Usage: python build_viewer.py   (reads config, testset/real, work/ocr; writes app/ocr_viewer.html)
"""
import base64
import csv
import json
import re
from collections import Counter
from pathlib import Path

import cv2

from common import load_config, normalise_digits
from numtok import DAY_MONTH_YEAR, MONTH_DAY_YEAR, MONTHS, NUMBER, NUMERIC_DATE, _iso, extract_numbers

CFG = load_config()
ROOT = Path(__file__).resolve().parent.parent
DATA = Path(CFG["paths"]["data_dir"])
OCR = Path(CFG["paths"]["work_dir"]) / "ocr"
LLM_DIR = OCR / "llm" / "qwen3_8_27b_q4"
TESS_DIR = OCR / "tesseract" / "eng_hin_300_raw"
TEMPLATE = ROOT / "app" / "viewer_template.html"
OUT = ROOT / "app" / "ocr_viewer.html"

DOC_TYPES = [("Suspension order", r"suspension\s+order"), ("Public notice", r"public\s+notice"),
             ("Circular", r"\bcircular\b"), ("Notification", r"\bnotification\b|अधिसूचना"),
             ("Notice", r"\bnotice\b"), ("Order", r"\border\b"), ("Feedback form", r"feedback\s+form"),
             ("Seminar brochure", r"\bseminar\b"), ("Letter", r"^\s*to,?\s*$|yours\s+faithfully")]
FILE_NO = re.compile(r"(?:F\.\s?No\.?|File\.?\s?No\.?|फा\.\s?सं\.)\s*[:.]?\s*([^\n\]]{4,60})|\bNo\.\s?(DCGI/\S+)", re.I)
NOTIF_NO = re.compile(r"(G\.\s?S\.\s?R\.\s?\d+\s?\((?:E|अ)\)|S\.\s?O\.\s?\d+\s?\((?:E|अ)\)|सा\.\s?का\.\s?नि\.\s?\d+\s?\((?:अ|E)\)|का\.\s?आ\.\s?\d+\s?\((?:अ|E)\))")
# Capitalised name (may wrap lines) ending in Act/Rules, then the year: "Drugs and Cosmetics Act, 1940".
ACTS = re.compile(r"((?:[A-Z][A-Za-z&]+\s+)(?:(?:and|of|the|&|\(?[0-9A-Z][\w&]*\)?)\s+){0,6}(?:Act|Rules))\s*,?[ \t]*(\d{4})")
# 6-digit PIN code; not part of a longer number or of an ID like "25042025-262688".
PIN = re.compile(r"(?<![\d./])(?<!\d-)[1-8]\d{5}(?![\d./])")
PHONE = re.compile(r"(?<!\d)(0\d{2,4}-\d{6,8}|[6-9]\d{9})(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Header-style date labels: "Date:", "Dated :", or "Dated" alone on its line (stamps often follow a heading).
DATE_LABEL = re.compile(r"\bdated?\s*:|^\s*dated?\s*$", re.I | re.M)
PLACE_LABEL = re.compile(r"(new delhi,?\s*(?:the)?|नई दिल्ली,)\s*$", re.I)


def date_spans(norm):
    spans = []
    for rx, order in ((NUMERIC_DATE, "dmy"), (DAY_MONTH_YEAR, "dmy_name"), (MONTH_DAY_YEAR, "mdy_name")):
        for m in rx.finditer(norm):
            if order == "dmy":
                seps = re.findall(r"[./-]", m.group(0))
                iso = _iso(m.group(1), m.group(2), m.group(3)) if len(set(seps)) == 1 else None
            elif order == "dmy_name":
                iso = _iso(m.group(1), MONTHS[m.group(2).lower()], m.group(3))
            else:
                iso = _iso(m.group(2), MONTHS[m.group(1).lower()], m.group(3))
            if iso:
                spans.append((m.start(), m.end(), iso))
    spans.sort()
    kept, last_end = [], -1
    for s in spans:
        if s[0] >= last_end:
            kept.append(s)
            last_end = s[1]
    return kept


def segments(raw, flag_counter):
    """Split raw text into [text, kind] pieces: kind '' | 'date' | 'num' | 'num-diff'."""
    norm = normalise_digits(raw)  # same length as raw: positions line up
    dates = date_spans(norm)
    marks = [(a, b, "date") for a, b, _ in dates]
    in_date = lambda i: any(a <= i < b for a, b, _ in marks)
    remaining = Counter(flag_counter)
    for m in NUMBER.finditer(norm):
        if in_date(m.start()):
            continue
        tok = m.group(0).rstrip(".,-/")
        kind = "num"
        if remaining[tok] > 0:
            kind = "num-diff"
            remaining[tok] -= 1
        marks.append((m.start(), m.start() + len(tok), kind))
    marks.sort()
    out, pos = [], 0
    for a, b, kind in marks:
        if a < pos:
            continue
        if a > pos:
            out.append([raw[pos:a], ""])
        out.append([raw[a:b], kind])
        pos = b
    out.append([raw[pos:], ""])
    return out, dates


def fields(raw, dates):
    norm = normalise_digits(raw)
    low = norm.lower()
    doc_type = next((name for name, rx in DOC_TYPES if re.search(rx, low, re.M)), "Document")
    file_no = next(((m.group(1) or m.group(2)).strip(" .,") for m in FILE_NO.finditer(norm)), "")
    notif = list(dict.fromkeys(re.sub(r"\s+", "", m.group(1)) for m in NOTIF_NO.finditer(norm)))
    acts = list(dict.fromkeys(f"{' '.join(m.group(1).split())}, {m.group(2)}" for m in ACTS.finditer(norm)))
    date_texts = [{"iso": iso, "text": raw[a:b]} for a, b, iso in dates]
    # Issue date: first date shortly after a "Date:" label; else after "New Delhi, (the)"; else the first date.
    issue = ""
    for m in DATE_LABEL.finditer(norm):
        nxt = next((iso for a, _, iso in dates if 0 <= a - m.end() <= 80), "")
        if nxt:
            issue = nxt
            break
    if not issue:
        issue = next((iso for a, _, iso in dates if PLACE_LABEL.search(norm[max(0, a - 30):a])), "")
    if not issue and dates:
        issue = dates[0][2]
    in_dates = lambda i: any(a <= i < b for a, b, _ in dates)
    pins = list(dict.fromkeys(m.group(0) for m in PIN.finditer(norm) if not in_dates(m.start())))
    phones = list(dict.fromkeys(m.group(1) for m in PHONE.finditer(norm)))
    emails = list(dict.fromkeys(EMAIL.findall(norm)))
    return {"doc_type": doc_type, "file_no": file_no, "notification_no": notif, "issue_date": issue,
            "dates": date_texts, "acts": acts, "pin_codes": pins, "phones": phones, "emails": emails}


def image_data_uri(png):
    img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    scale = 1150 / img.shape[1]
    img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()


def main():
    with open(DATA / "test_set.csv", encoding="utf-8") as f:
        pages = list(csv.DictReader(f))
    timing = {}
    with open(DATA / "ocr_timings.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["engine"] == "llm" and r["variant"] == "qwen3_8_27b_q4":
                timing[r["page_id"]] = float(r["seconds"])
    out = []
    for p in pages:
        pid = p["page_id"]
        llm_raw = (LLM_DIR / f"{pid}.raw.txt").read_text(encoding="utf-8")
        tess_raw = (TESS_DIR / f"{pid}.raw.txt").read_text(encoding="utf-8")
        llm_nums = Counter(extract_numbers(llm_raw))
        tess_nums = Counter(extract_numbers(tess_raw))
        only_llm, only_tess, both = llm_nums - tess_nums, tess_nums - llm_nums, llm_nums & tess_nums
        segs, dates = segments(llm_raw, only_llm)
        gt = json.loads((DATA / "ground_truth" / f"{pid}.json").read_text(encoding="utf-8"))
        out.append({
            "id": pid, "file": p["file"], "page": int(p["page"]), "folder": p["folder"],
            "challenge": p["challenge"], "seconds": timing.get(pid),
            "image": image_data_uri(ROOT / "testset" / "real" / f"{pid}.png"),
            "segments": segs, "tesseract_text": tess_raw, "fields": fields(llm_raw, dates),
            "compare": {"agree": sum(both.values()), "only_llm": sorted(only_llm.elements()),
                        "only_tesseract": sorted(only_tess.elements())},
            "check": {"numbers_gt": len(gt["numbers"]),
                      "numbers_found": sum((Counter(gt["numbers"]) & llm_nums).values()),
                      "dates_gt": len(gt["dates"]),
                      "dates_found": sum((Counter(gt["dates"]) & Counter(d[2] for d in dates)).values())},
        })
    meta = {"model": CFG["llm"]["model"], "tesseract": "Tesseract 5.5.3 eng+hin, 300 dpi",
            "built": __import__("datetime").date.today().isoformat()}
    payload = json.dumps({"meta": meta, "pages": out}, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", payload)
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB, {len(out)} pages)")


if __name__ == "__main__":
    main()

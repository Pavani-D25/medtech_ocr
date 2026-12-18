"""Number and date extraction used for both ground truth and OCR output.

A "number" is a run of digits with optional internal separators . / - , (e.g. 2010, 33004/99,
11.02.2020, 011-23216367, 1,00,000). Text is digit-normalised first, so Devanagari digits
count as their Latin values.
A "date" is a day-month-year expression, returned as ISO yyyy-mm-dd.
"""
import re
from collections import Counter

from common import normalise_digits

DEVANAGARI_DIGIT = re.compile("[०-९]")
NUMBER = re.compile(r"(?<![\w])\d+(?:[./,-]\d+)*(?![\w])|\d+(?:[./,-]\d+)*")

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
    "जनवरी": 1, "फरवरी": 2, "फ़रवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6,
    "जुलाई": 7, "अगस्त": 8, "सितम्बर": 9, "सितंबर": 9, "अक्टूबर": 10, "अक्तूबर": 10,
    "नवम्बर": 11, "नवंबर": 11, "दिसम्बर": 12, "दिसंबर": 12,
}
_MONTH_RE = "|".join(sorted((re.escape(m) for m in MONTHS), key=len, reverse=True))
NUMERIC_DATE = re.compile(r"(?<!\d)(\d{1,2})\s?[./-]\s?(\d{1,2})\s?[./-]\s?(\d{4}|\d{2})(?!\d)")
DAY_MONTH_YEAR = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s*({_MONTH_RE})\.?,?\s*(\d{{4}})(?!\d)", re.I)
MONTH_DAY_YEAR = re.compile(rf"(?<![^\W\d_])({_MONTH_RE})\.?\s*(\d{{1,2}})(?:st|nd|rd|th)?,?\s*(\d{{4}})(?!\d)", re.I)


def _prepare(text, normalise):
    """normalise=True: Devanagari digits -> Latin. False: mask them, so only Latin digits count
    (what a consumer of the raw text that expects 0-9 would see)."""
    return normalise_digits(text) if normalise else DEVANAGARI_DIGIT.sub("#", text)


def extract_numbers(text, normalise=True):
    text = _prepare(text, normalise)
    return [m.group(0).rstrip(".,-/") for m in NUMBER.finditer(text)]


def _iso(d, m, y):
    d, m, y = int(d), int(m), int(y)
    if y < 100:
        y += 2000 if y < 50 else 1900
    if not (1 <= d <= 31 and 1 <= m <= 12 and 1900 <= y <= 2099):
        return None
    return f"{y:04d}-{m:02d}-{d:02d}"


def extract_dates(text, normalise=True):
    text = _prepare(text, normalise)
    found = []
    for m in NUMERIC_DATE.finditer(text):
        found.append((m.start(), _iso(m.group(1), m.group(2), m.group(3))))
    for m in DAY_MONTH_YEAR.finditer(text):
        found.append((m.start(), _iso(m.group(1), MONTHS[m.group(2).lower()], m.group(3))))
    for m in MONTH_DAY_YEAR.finditer(text):
        found.append((m.start(), _iso(m.group(2), MONTHS[m.group(1).lower()], m.group(3))))
    return [iso for _, iso in sorted(found) if iso]


def match_score(gt, pred):
    """Multiset match. Returns (matched, n_gt, n_pred, missing Counter, extra Counter)."""
    g, p = Counter(gt), Counter(pred)
    matched = sum((g & p).values())
    return matched, sum(g.values()), sum(p.values()), g - p, p - g

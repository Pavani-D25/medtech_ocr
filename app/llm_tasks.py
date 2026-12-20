"""Text tasks for the Kaggle LLM: translate Hindi pages, summarise a whole regulation, check the summary.

All requests stream (Cloudflare quick tunnels drop requests that are silent for 100 s) and use the same
num_ctx as OCR so Ollama does not reload the model. Long documents are summarised in parts
(each part fits the context window), then the part summaries are merged into one.
"""
import json
import re
import time
import urllib.request

import run_llm
from common import normalise_digits

L = run_llm.L
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
LETTER = re.compile(r"[A-Za-zऀ-ॿ]")
CHUNK_CHARS = 20000       # ~5-7k tokens of English text: leaves room for instructions and the answer
MERGE_CHARS = 24000

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "document_type": {"type": "string"},
        "issuing_authority": {"type": "string"},
        "reference_numbers": {"type": "array", "items": {"type": "string"}},
        "date_issued": {"type": "string"},
        "effective_date": {"type": "string"},
        "about": {"type": "string"},
        "covers": {"type": "array", "items": {"type": "object", "properties": {
            "point": {"type": "string"}, "pages": {"type": "array", "items": {"type": "integer"}}},
            "required": ["point", "pages"]}},
        "applies_to": {"type": "array", "items": {"type": "string"}},
        "products_or_devices": {"type": "array", "items": {"type": "string"}},
        "key_dates": {"type": "array", "items": {"type": "object", "properties": {
            "date": {"type": "string"}, "what": {"type": "string"}, "page": {"type": "integer"}},
            "required": ["date", "what", "page"]}},
        "legal_basis": {"type": "array", "items": {"type": "string"}},
        "actions_required": {"type": "array", "items": {"type": "string"}},
        "contacts": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "document_type", "issuing_authority", "reference_numbers", "date_issued", "effective_date",
                 "about", "covers", "applies_to", "products_or_devices", "key_dates", "legal_basis",
                 "actions_required", "contacts"],
}

RULES = """Use only information stated in the text. If something is not stated, use an empty string or an empty list.
Copy dates, reference numbers (G.S.R., S.O., F. No., file numbers), product names and figures exactly as written.
Write in plain English. Give the page numbers (from the "=== Page N ===" markers) that support each point."""

SUMMARY_PROMPT = """You are reading a document from India's medical-device and drug regulator (CDSCO / Ministry of Health,
often published in the Gazette of India). Summarise what this regulation is, what it covers and its important details.
{rules}
Fields: title (the document's own subject line or a short factual title); document_type (Notification, Circular,
Order, Notice, Guidance, ...); issuing_authority; reference_numbers; date_issued; effective_date (when it comes into
force, if stated); about (2-4 sentences: what it does and why); covers (the main provisions, one point each, most
important first); applies_to (who must act or is affected); products_or_devices; key_dates (deadlines and other dates
with what they mean); legal_basis (Acts, Rules, sections it relies on or amends); actions_required (what the
affected parties must do); contacts (offices, addresses, e-mails, phones given for queries).

{scope}

DOCUMENT TEXT:
{text}"""

MERGE_PROMPT = """Below are summaries of consecutive parts of ONE document (in page order). Merge them into a single
summary of the whole document with the same fields. Keep every distinct provision, date and reference; remove
duplicates; keep the page numbers. {rules}

PART SUMMARIES (JSON):
{parts}"""

TRANSLATE_PROMPT = """Translate this OCR text from an Indian government document into English.
Translate the Hindi (Devanagari) passages; keep passages that are already in English as they are.
Keep all numbers, dates, reference numbers and names exactly as written. Keep the line structure.
Do not summarise, explain or add anything. Output only the translation.

TEXT:
{text}"""


def chat(prompt, fmt=None, label=""):
    """One streamed, text-only request with the configured retries. Returns the reply text."""
    body = {"model": L["model"], "stream": True, "think": False, "keep_alive": "60m",
            "options": {"temperature": 0, "num_ctx": L["num_ctx"]},
            "messages": [{"role": "user", "content": prompt}]}
    if fmt is not None:
        body["format"] = fmt
    for attempt in range(1, L["retries"] + 1):
        try:
            req = urllib.request.Request(L["url"].rstrip("/") + "/api/chat", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            parts, done = [], False
            with urllib.request.urlopen(req, timeout=L["timeout_s"]) as resp:
                for line in resp:
                    if line.strip():
                        chunk = json.loads(line)
                        parts.append(chunk.get("message", {}).get("content", ""))
                        done = done or chunk.get("done", False)
            if not done:
                raise RuntimeError("stream ended without done=true")
            return "".join(parts)
        except run_llm.RETRYABLE as e:
            print(f"  {label} attempt {attempt} failed: {e}", flush=True)
            if attempt == L["retries"]:
                raise
            time.sleep(20 * attempt)


def hindi_share(text):
    letters = LETTER.findall(text)
    return len(DEVANAGARI.findall(text)) / len(letters) if letters else 0.0


def needs_translation(text):
    return hindi_share(text) >= 0.3


def translate(text, label=""):
    return chat(TRANSLATE_PROMPT.format(text=text), label=f"{label} translate").strip()


def _chunks(pages):
    """pages: [(page_no, english_text)] -> list of chunk strings with page markers, each <= CHUNK_CHARS."""
    chunks, cur = [], ""
    for n, text in pages:
        block = f"=== Page {n} ===\n{text.strip()}\n"
        while len(block) > CHUNK_CHARS:  # a single huge page: split it
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(block[:CHUNK_CHARS])
            block = f"=== Page {n} (continued) ===\n" + block[CHUNK_CHARS:]
        if len(cur) + len(block) > CHUNK_CHARS and cur:
            chunks.append(cur)
            cur = ""
        cur += block
    if cur:
        chunks.append(cur)
    return chunks


def _ask_summary(prompt, label):
    raw = chat(prompt, fmt=SUMMARY_SCHEMA, label=label)
    data = json.loads(raw)
    return {k: data.get(k, [] if SUMMARY_SCHEMA["properties"][k]["type"] == "array" else "")
            for k in SUMMARY_SCHEMA["properties"]}


def summarise(pages, progress=lambda msg: None):
    """pages: [(page_no, english_text)] for the whole document -> summary dict (+ how it was made)."""
    chunks = _chunks(pages)
    total_pages = len(pages)
    if len(chunks) == 1:
        progress("Writing the summary")
        s = _ask_summary(SUMMARY_PROMPT.format(rules=RULES, scope=f"The text below is the complete document ({total_pages} pages).",
                                               text=chunks[0]), "summary")
        s["_method"] = f"one pass over all {total_pages} pages"
        return s
    parts = []
    for i, c in enumerate(chunks, 1):
        progress(f"Summarising part {i} of {len(chunks)}")
        scope = f"The text below is part {i} of {len(chunks)} of a {total_pages}-page document; summarise this part only."
        parts.append(_ask_summary(SUMMARY_PROMPT.format(rules=RULES, scope=scope, text=c), f"summary part {i}"))
    level = 1
    while len(parts) > 1:  # merge groups that fit the context, until one summary is left
        level += 1
        groups, cur = [], []
        for p in parts:
            if cur and len(json.dumps(cur + [p], ensure_ascii=False)) > MERGE_CHARS:
                groups.append(cur)
                cur = []
            cur.append(p)
        groups.append(cur)
        if len(groups) == len(parts):  # cannot shrink further: merge pairs regardless of size
            groups = [parts[i:i + 2] for i in range(0, len(parts), 2)]
        merged = []
        for gi, g in enumerate(groups, 1):
            if len(g) == 1:
                merged.append(g[0])
                continue
            progress(f"Merging part summaries ({gi} of {len(groups)})")
            merged.append(_ask_summary(MERGE_PROMPT.format(rules=RULES, parts=json.dumps(g, ensure_ascii=False)),
                                       f"merge {level}.{gi}"))
        parts = merged
    s = parts[0]
    s["_method"] = f"{len(chunks)} parts covering all {total_pages} pages, then merged"
    return s


def _digit_runs(text):
    return re.findall(r"\d+", normalise_digits(text))


MONTH_WORDS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                           "nov", "dec"], 1)}


def verify(summary, full_text):
    """List summary values whose digits do not all appear in the OCR text (possible model mistakes)."""
    runs = set(_digit_runs(full_text))
    runs |= {r.lstrip("0") for r in runs}

    def found(value):
        digits = _digit_runs(value)
        return all(d in runs or d.lstrip("0") in runs for d in digits)

    unverified = []
    for v in summary.get("reference_numbers", []):
        if not found(v):
            unverified.append(v)
    for field in ("date_issued", "effective_date"):
        if summary.get(field) and not found(summary[field]):
            unverified.append(summary[field])
    for kd in summary.get("key_dates", []):
        if kd.get("date") and not found(kd["date"]):
            unverified.append(kd["date"])
    return unverified

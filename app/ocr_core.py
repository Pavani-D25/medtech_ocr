"""OCR jobs for the web app: PDF upload -> page images -> OCR -> extracted fields.

Each job lives in jobs/{id}/:
  input.pdf            the uploaded file
  job.json             settings, status and progress
  pages/pNNNN.png      300 dpi grayscale render (OCR input)
  pages/pNNNN.jpg      downscaled image for display
  pages/pNNNN.json     result: OCR text, marked segments, fields, Tesseract check
One worker thread processes jobs in order (the model server handles one request at a time).
Unfinished jobs are picked up again when the server restarts; finished pages are kept.
"""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import cv2  # noqa: E402
import fitz  # noqa: E402

from build_viewer import fields, segments  # noqa: E402
from common import CONFIG_PATH, load_config  # noqa: E402
from numtok import extract_numbers  # noqa: E402
import run_llm  # noqa: E402
import llm_tasks  # noqa: E402

CFG = load_config()
JOBS = Path(CFG["paths"]["jobs_dir"])
JOBS.mkdir(parents=True, exist_ok=True)
JOB_ID = re.compile(r"^[0-9a-f]{12}$")
_lock = threading.Lock()
_queue = queue.Queue()
_cancel = set()


# ---------- settings ----------

def llm_url():
    return run_llm.L["url"]


def _get_json(url):
    req = urllib.request.Request(url, headers=run_llm.HEADERS)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def _list_models(base):
    """(api, [model ids]) for an Ollama or OpenAI-compatible server at base; raises if neither answers."""
    try:
        tags = _get_json(base + "/api/tags")
        if isinstance(tags, dict) and "models" in tags:  # LM Studio answers unknown paths with 200 + {"error": ...}
            return "ollama", [m["name"] for m in tags["models"]]
    except Exception:  # noqa: BLE001 - not Ollama, try the OpenAI-compatible API
        pass
    data = _get_json(base + "/v1/models").get("data", [])
    return "openai", [m["id"] for m in data if "embed" not in m["id"].lower()]


def _save_llm(**values):
    text = CONFIG_PATH.read_text(encoding="utf-8")
    start = text.index("[llm]")
    head, section = text[:start], text[start:]
    for key, value in values.items():
        section = re.sub(rf'(?m)^({key}\s*=\s*)".*?"', lambda m: f'{m.group(1)}"{value}"', section, count=1)
        run_llm.L[key] = value
    CONFIG_PATH.write_text(head + section, encoding="utf-8")


def set_llm_url(url):
    """Save a new model-server address (Ollama or OpenAI-compatible) and detect its type and model."""
    url = re.sub(r"/(v1/models|v1/chat/completions|v1|api/tags|api/chat)/?$", "", url.strip().rstrip("/"))
    if not re.match(r"^https?://[\w.-]+(:\d+)?$", url):
        raise ValueError("Enter an address like https://name.ngrok-free.dev or https://name.trycloudflare.com")
    try:
        api, models = _list_models(url)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"No model server answers at {url} ({e}).")
    if not models:
        raise ValueError("The server answers but has no model loaded.")
    model = run_llm.L["model"] if run_llm.L["model"] in models else models[0]
    _save_llm(api=api, url=url, model=model)
    return url


def test_llm(url=None):
    """Check that the model server answers and serves the configured model."""
    url = (url or llm_url()).rstrip("/")
    try:
        api, models = _list_models(url)
    except Exception as e:  # noqa: BLE001 - shown to the user as is
        return {"ok": False, "message": f"No answer from {url} ({e}). Restart the model server/tunnel and paste the new address in Settings."}
    if run_llm.L["model"] not in models:
        return {"ok": False, "message": f"The server answers, but the model {run_llm.L['model']} is not available there "
                                        f"(available: {', '.join(models) or 'none'})."}
    if api == "openai":  # LM Studio lists models that are not loaded; loading can still fail on the first request
        try:
            state = next((m.get("state") for m in _get_json(url + "/api/v0/models").get("data", [])
                          if m.get("id") == run_llm.L["model"]), None)
        except Exception:  # noqa: BLE001 - not LM Studio
            state = None
        if state == "not-loaded":
            return {"ok": False, "message": f"LM Studio answers, but {run_llm.L['model']} is not loaded. Load it in LM Studio "
                                            f"(if it refuses, that computer needs more free memory or a smaller model), then test again."}
    return {"ok": True, "message": f"Connected to {run_llm.L['model']} ({'LM Studio / OpenAI API' if api == 'openai' else 'Ollama'})."}


# ---------- job files ----------

def job_dir(job_id):
    if not JOB_ID.match(job_id):
        raise KeyError(job_id)
    d = JOBS / job_id
    if not (d / "job.json").exists():
        raise KeyError(job_id)
    return d


def read_job(job_id):
    return json.loads((job_dir(job_id) / "job.json").read_text(encoding="utf-8"))


def write_job(job):
    d = JOBS / job["id"]
    tmp = d / "job.json.tmp"
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, d / "job.json")


def update_job(job_id, **changes):
    with _lock:
        job = read_job(job_id)
        job.update(changes)
        write_job(job)
        return job


def parse_pages(spec, page_count):
    """'1-3, 7' -> [1, 2, 3, 7]; empty -> all pages."""
    spec = (spec or "").strip()
    if not spec:
        return list(range(1, page_count + 1))
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)|(\d+)", part)
        if not m:
            raise ValueError(f"Cannot read page range “{part}”. Use e.g. 1-3, 7")
        a, b = (int(m.group(1)), int(m.group(2))) if m.group(1) else (int(m.group(3)), int(m.group(3)))
        if a < 1 or b > page_count or a > b:
            raise ValueError(f"Pages must be between 1 and {page_count}.")
        pages.update(range(a, b + 1))
    return sorted(pages)


def create_job(filename, pdf_bytes, engine, pages_spec, tesseract_check):
    if engine not in ("llm", "tesseract"):
        raise ValueError("Unknown engine.")
    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            page_count = len(doc)
    except Exception:  # noqa: BLE001
        raise ValueError("This file could not be opened as a PDF.")
    if page_count == 0:
        raise ValueError("The PDF has no pages.")
    pages = parse_pages(pages_spec, page_count)
    job_id = uuid.uuid4().hex[:12]
    d = JOBS / job_id
    (d / "pages").mkdir(parents=True)
    (d / "input.pdf").write_bytes(pdf_bytes)
    job = {"id": job_id, "filename": Path(filename).name or "upload.pdf", "created": datetime.now().isoformat(timespec="seconds"),
           "engine": engine, "tesseract_check": bool(tesseract_check) and engine == "llm",
           "page_count": page_count, "pages": pages, "status": "queued", "done": [], "failed": {},
           "current": None, "seconds": {}, "error": "", "stage": "reading", "stage_note": "",
           "model": run_llm.L["model"] if engine == "llm" else "Tesseract eng+hin"}
    write_job(job)
    _queue.put(job_id)
    return job


def list_jobs():
    jobs = []
    for d in sorted(JOBS.iterdir(), reverse=True):
        try:
            j = json.loads((d / "job.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        jobs.append({k: j[k] for k in ("id", "filename", "created", "engine", "status", "page_count")} |
                    {"pages_total": len(j["pages"]), "pages_done": len(j["done"])})
    return sorted(jobs, key=lambda j: j["created"], reverse=True)


def page_result(job_id, page_no):
    p = job_dir(job_id) / "pages" / f"p{page_no:04d}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def ai_summary(job_id):
    p = job_dir(job_id) / "summary.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def job_detail(job_id):
    job = read_job(job_id)
    results = [r for r in (page_result(job_id, n) for n in job["pages"]) if r]
    done_secs = list(job["seconds"].values())
    remaining = len(job["pages"]) - len(job["done"]) - len(job["failed"])
    eta = round(sum(done_secs) / len(done_secs) * remaining) if done_secs and job["status"] in ("queued", "running") else None
    return {"job": job, "eta_s": eta, "pages": results, "summary": summarise(results), "ai_summary": ai_summary(job_id)}


def summarise(results):
    """Document-level view: first good value for single fields, union for lists, all dates with pages."""
    def first(key):
        return next((r["fields"][key] for r in results if r["fields"][key] and r["fields"][key] != "Document"), "")

    def union(key):
        return list(dict.fromkeys(v for r in results for v in r["fields"][key]))
    return {"doc_type": first("doc_type") or "Document", "issue_date": first("issue_date"), "file_no": first("file_no"),
            "notification_no": union("notification_no"), "acts": union("acts"), "pin_codes": union("pin_codes"),
            "phones": union("phones"), "emails": union("emails"),
            "dates": [d | {"page": r["page"]} for r in results for d in r["fields"]["dates"]],
            "numbers_to_check": sum(len(r["compare"]["only_llm"]) for r in results if r.get("compare"))}


def export_text(job_id):
    detail = job_detail(job_id)
    parts = [f"# {detail['job']['filename']} – OCR by {detail['job']['model']}\n"]
    for r in detail["pages"]:
        parts.append(f"\n===== Page {r['page']} =====\n{r['text']}")
        if r.get("translation"):
            parts.append(f"\n----- Page {r['page']}: English translation -----\n{r['translation']}\n")
    return "".join(parts)


# ---------- processing ----------

def render(pdf, page_no, out_png, out_jpg, dpi):
    pix = pdf[page_no - 1].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    pix.save(out_png)
    gray = cv2.imread(str(out_png), cv2.IMREAD_GRAYSCALE)
    scale = min(1.0, 1150 / gray.shape[1])
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(out_jpg), small, [cv2.IMWRITE_JPEG_QUALITY, 75])
    return gray


def tesseract(png):
    t = CFG["tesseract"]
    base = png.with_suffix(".tess")
    subprocess.run([t["exe"], str(png), str(base), "--tessdata-dir", t["tessdata_dir"], "-l", t["default_lang"],
                    "--oem", str(t["oem"]), "--psm", str(t["psm"])], check=True, timeout=t["timeout_s"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ, OMP_THREAD_LIMIT="2"))
    txt = Path(f"{base}.txt")
    text = txt.read_text(encoding="utf-8")
    txt.unlink()
    return text


def process_page(job, pdf, page_no):
    d = JOBS / job["id"] / "pages"
    png, jpg = d / f"p{page_no:04d}.png", d / f"p{page_no:04d}.jpg"
    gray = render(pdf, page_no, png, jpg, CFG["app"]["render_dpi"])
    start = time.perf_counter()
    if job["engine"] == "llm":
        text = run_llm.ocr_page(gray, label=f"{job['id']} p{page_no}", log=lambda m: print(m, flush=True))
    else:
        text = tesseract(png)
    translation = None
    if job["engine"] == "llm" and llm_tasks.needs_translation(text):
        update_job(job["id"], stage_note=f"Translating page {page_no} from Hindi")
        translation = llm_tasks.translate(text, label=f"{job['id']} p{page_no}")
        update_job(job["id"], stage_note="")
    seconds = round(time.perf_counter() - start, 1)
    result = {"page": page_no, "engine": job["engine"], "seconds": seconds, "text": text, "compare": None,
              "tesseract_text": None, "translation": translation,
              "hindi_share": round(llm_tasks.hindi_share(text), 2)}
    only_llm = Counter()
    if job["tesseract_check"]:
        tess_text = tesseract(png)
        a, b = Counter(extract_numbers(text)), Counter(extract_numbers(tess_text))
        only_llm = a - b
        result["tesseract_text"] = tess_text
        result["compare"] = {"agree": sum((a & b).values()), "only_llm": sorted(only_llm.elements()),
                             "only_tesseract": sorted((b - a).elements())}
    segs, dates = segments(text, only_llm)
    result["segments"] = segs
    result["fields"] = fields(text, dates)
    (d / f"p{page_no:04d}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    png.unlink()  # keep the display JPEG only; the PDF can be re-rendered
    return seconds


def run_job(job_id):
    job = update_job(job_id, status="running", error="")
    with fitz.open(JOBS / job_id / "input.pdf") as pdf:
        for page_no in job["pages"]:
            if job_id in _cancel:
                update_job(job_id, status="cancelled", current=None)
                _cancel.discard(job_id)
                return
            if page_no in job["done"]:
                continue
            update_job(job_id, current=page_no)
            try:
                secs = process_page(job, pdf, page_no)
            except run_llm.RETRYABLE as e:
                update_job(job_id, status="failed", current=None,
                           error=f"The AI model stopped answering on page {page_no} ({e}). "
                                 f"Restart the model server or tunnel, paste the new address in Settings and press Resume.")
                return
            except run_llm.AnswerCutOff as e:
                update_job(job_id, status="failed", current=None, error=f"Page {page_no}: {e}")
                return
            except Exception as e:  # noqa: BLE001 - one bad page should not stop the document
                traceback.print_exc()
                with _lock:
                    job = read_job(job_id)
                    job["failed"][str(page_no)] = str(e)
                    write_job(job)
                continue
            with _lock:
                job = read_job(job_id)
                job["done"].append(page_no)
                job["seconds"][str(page_no)] = secs
                write_job(job)
    update_job(job_id, current=None)
    if job["engine"] == "llm" and not (JOBS / job_id / "summary.json").exists():
        try:
            make_summary(job_id)
        except run_llm.RETRYABLE as e:
            update_job(job_id, status="failed", stage_note="",
                       error=f"All pages are read, but the AI model stopped answering while writing the summary ({e}). "
                             f"Restart the model server or tunnel, paste the new address in Settings and press Resume.")
            return
        except run_llm.AnswerCutOff as e:
            update_job(job_id, status="failed", stage_note="", error=f"Summary: {e}")
            return
    update_job(job_id, status="done", stage="done", stage_note="")
    if CFG["app"].get("auto_save_db", True):
        save_to_db(job_id)


def save_to_db(job_id):
    """Vectorize a finished document and store it in PostgreSQL (scripts/vectorize.py). Starts the project's
    database if it is not running. A failure is recorded on the job and never changes the OCR result."""
    update_job(job_id, db={"status": "saving", "passages": 0, "error": "", "at": ""})
    try:
        import localdb
        import vectorize
        try:
            if localdb.env().get("PG_BIN") and not localdb.status():
                localdb.start()
        except SystemExit as e:  # localdb reports problems with sys.exit
            raise RuntimeError(f"the database could not be started: {e}") from None
        n = vectorize.store_job(JOBS / job_id)
        update_job(job_id, db={"status": "saved", "passages": n, "error": "",
                               "at": datetime.now().isoformat(timespec="seconds")})
    except Exception as e:  # noqa: BLE001 - shown on the page; the OCR result stays valid
        traceback.print_exc()
        msg = str(e).splitlines()[0][:300] if str(e) else type(e).__name__
        if "connection" in msg.lower() and "refused" in msg.lower():
            msg = "the database is not running (start it with scripts\\localdb.py start)"
        update_job(job_id, db={"status": "failed", "passages": 0, "error": msg, "at": ""})


def save_to_db_async(job_id):
    """Retry from the page: queue a database save without blocking the request."""
    job = read_job(job_id)
    if job["status"] != "done":
        raise ValueError("Only finished documents can be saved to the database.")
    update_job(job_id, db={"status": "saving", "passages": 0, "error": "", "at": ""})
    threading.Thread(target=save_to_db, args=(job_id,), daemon=True).start()


def make_summary(job_id):
    """Summarise the whole document (English text: translations for Hindi pages) and check its numbers."""
    job = update_job(job_id, stage="summary", stage_note="Writing the summary")
    results = [r for r in (page_result(job_id, n) for n in job["pages"]) if r]
    pages = [(r["page"], r.get("translation") or r["text"]) for r in results]
    start = time.perf_counter()
    summary = llm_tasks.summarise(pages, progress=lambda msg: update_job(job_id, stage_note=msg))
    full_text = "\n".join(r["text"] + "\n" + (r.get("translation") or "") for r in results)
    summary["_unverified"] = llm_tasks.verify(summary, full_text)
    summary["_pages_covered"] = [r["page"] for r in results]
    summary["_pages_missing"] = sorted(set(job["pages"]) - set(summary["_pages_covered"]))
    summary["_seconds"] = round(time.perf_counter() - start, 1)
    (JOBS / job_id / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")


def resume(job_id):
    job = read_job(job_id)
    if job["status"] in ("failed", "cancelled"):
        update_job(job_id, status="queued", error="", failed={})
        _queue.put(job_id)


def cancel(job_id):
    job = read_job(job_id)
    if job["status"] == "queued":
        update_job(job_id, status="cancelled")
    elif job["status"] == "running":
        _cancel.add(job_id)


def _worker():
    while True:
        job_id = _queue.get()
        try:
            if read_job(job_id)["status"] == "queued":
                run_job(job_id)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            update_job(job_id, status="failed", current=None, error=str(e))


def start_worker():
    for j in sorted(list_jobs(), key=lambda j: j["created"]):
        if j["status"] in ("queued", "running"):
            update_job(j["id"], status="queued")
            _queue.put(j["id"])
    threading.Thread(target=_worker, daemon=True, name="ocr-worker").start()

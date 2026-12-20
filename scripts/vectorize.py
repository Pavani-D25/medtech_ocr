"""Store the OCR app's results in PostgreSQL with vectors (pgvector) for semantic search.

Source: the app's finished documents in jobs/ (OCR text per page, English translations of Hindi pages,
regulation summary). Each text is cut into short passages (the embedding model reads ~128 tokens) and
embedded on this PC's CPU with a multilingual model (Hindi + English; fastembed/ONNX, no LLM needed).

Tables (names in config [db]):
  ocr_documents  one row per document: file, type, title, issue date, summary (JSONB)
  ocr_chunks     one row per passage: document, page, kind (ocr | translation | summary), language,
                 text, embedding vector(384)
Loading a document again replaces its rows, so the script can be re-run at any time.

Connection: DATABASE_URL in the environment or in D:\\medtech_ocr\\.env (never in git).

Usage: python vectorize.py load [--dry-run] [--test-set]   app documents (+ the 19 real step-1 test pages)
       python vectorize.py search "question" [-k 5]
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

from common import load_config

CFG = load_config()
ROOT = Path(__file__).resolve().parent.parent
E, DB = CFG["embeddings"], CFG["db"]
JOBS = Path(CFG["paths"]["jobs_dir"])
DEVANAGARI = re.compile(r"[\u0900-\u097F]")
LETTER = re.compile(r"[A-Za-z\u0900-\u097F]")


# ---------- text ----------

def language(text):
    letters = len(LETTER.findall(text))
    share = len(DEVANAGARI.findall(text)) / letters if letters else 0
    return "hi" if share >= 0.6 else "mixed" if share >= 0.15 else "en"


def chunk(text, size=E["chunk_chars"], overlap=E["overlap"]):
    """Cut text into passages of about `size` characters at line/word boundaries, overlapping by `overlap`."""
    words = text.split()
    chunks, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > size:
            chunks.append(cur)
            tail = cur[-overlap:]
            cur = tail[tail.find(" ") + 1:] if " " in tail else ""
        cur = f"{cur} {w}".strip()
    if cur and (not chunks or cur not in chunks[-1]):
        chunks.append(cur)
    return chunks


def summary_text(s):
    """The regulation summary as plain text, so it can be searched like the pages."""
    if not s:
        return ""
    parts = [s.get("title", ""), f"{s.get('document_type', '')} by {s.get('issuing_authority', '')}".strip(" by"),
             s.get("about", "")]
    parts += [c.get("point", "") for c in s.get("covers", [])]
    for key, label in (("applies_to", "Applies to"), ("products_or_devices", "Products"), ("legal_basis", "Legal basis"),
                       ("actions_required", "Actions required"), ("contacts", "Contacts")):
        if s.get(key):
            parts.append(f"{label}: " + "; ".join(s[key]))
    parts += [f"{d.get('date')}: {d.get('what')}" for d in s.get("key_dates", [])]
    if s.get("reference_numbers"):
        parts.append("References: " + "; ".join(s["reference_numbers"]))
    return "\n".join(p for p in parts if p)


def test_set_documents():
    """The 19 real test pages from step 1 (OCR by the vision LLM), one document row per page."""
    import csv
    from build_viewer import date_spans, fields
    from common import normalise_digits
    ocr_dir = Path(CFG["paths"]["work_dir"]) / "ocr" / "llm" / "qwen3_8_27b_q4"
    with open(Path(CFG["paths"]["data_dir"]) / "test_set.csv", encoding="utf-8") as f:
        for t in csv.DictReader(f):
            src = ocr_dir / f"{t['page_id']}.raw.txt"
            if not src.exists():
                continue
            text = src.read_text(encoding="utf-8")
            fl = fields(text, date_spans(normalise_digits(text)))
            doc = {"id": f"testset-{t['page_id']}", "filename": f"{t['file']} (page {t['page']})", "created": None,
                   "page_count": 1, "pages_read": 1, "ocr_model": "qwen3.8-27b (Kaggle, step 1 test set)",
                   "doc_type": fl["doc_type"], "title": "", "issue_date": fl["issue_date"], "summary": None}
            rows = [{"page": int(t["page"]), "kind": "ocr", "lang": language(c), "chunk_index": i, "content": c}
                    for i, c in enumerate(chunk(text))]
            yield doc, rows


def job_document(d):
    """(document row, [passage rows]) for one app job folder, or None if no page has been read."""
    d = Path(d)
    job = json.loads((d / "job.json").read_text(encoding="utf-8"))
    pages = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((d / "pages").glob("p*.json"))]
    if not pages:
        return None
    summary = json.loads((d / "summary.json").read_text(encoding="utf-8")) if (d / "summary.json").exists() else None
    first = next((p["fields"] for p in pages if p.get("fields")), {})
    doc = {"id": job["id"], "filename": job["filename"], "created": job["created"], "page_count": job["page_count"],
           "pages_read": len(pages), "ocr_model": job.get("model", ""),
           "doc_type": (summary or {}).get("document_type") or first.get("doc_type", ""),
           "title": (summary or {}).get("title", ""),
           "issue_date": (summary or {}).get("date_issued") or first.get("issue_date", ""),
           "summary": summary}
    rows = []
    for p in pages:
        for i, c in enumerate(chunk(p["text"])):
            rows.append({"page": p["page"], "kind": "ocr", "lang": language(c), "chunk_index": i, "content": c})
        for i, c in enumerate(chunk(p.get("translation") or "")):
            rows.append({"page": p["page"], "kind": "translation", "lang": "en", "chunk_index": i, "content": c})
    for i, c in enumerate(chunk(summary_text(summary))):
        rows.append({"page": None, "kind": "summary", "lang": "en", "chunk_index": i, "content": c})
    return doc, rows


def documents():
    """Yield (document row, [passage rows]) for every app document with at least one page read."""
    for d in sorted(p for p in JOBS.iterdir() if (p / "job.json").exists()):
        item = job_document(d)
        if item:
            yield item


# ---------- embeddings ----------

_model = None


def embedding_model_name():
    return E["lmstudio_model"] if E.get("provider") == "lmstudio" else E["model"]


def embed(texts):
    """Vectors for texts: provider "local" (fastembed on this PC's CPU) or "lmstudio" (the embedding model
    loaded in LM Studio, OpenAI /v1/embeddings at [llm] url, as regulatory_intelligence does)."""
    global _model
    if E.get("provider") == "lmstudio":
        import urllib.request
        url = CFG["llm"]["url"].rstrip("/") + "/v1/embeddings"
        out = []
        for i in range(0, len(texts), 32):
            req = urllib.request.Request(url, data=json.dumps({"model": E["lmstudio_model"], "input": texts[i:i + 32]}).encode(),
                                         headers={"Content-Type": "application/json", "ngrok-skip-browser-warning": "1"})
            with urllib.request.urlopen(req, timeout=120) as r:
                out += [d["embedding"] for d in sorted(json.load(r)["data"], key=lambda d: d["index"])]
        return out
    if _model is None:
        from fastembed import TextEmbedding
        Path(E["cache_dir"]).mkdir(parents=True, exist_ok=True)
        _model = TextEmbedding(model_name=E["model"], cache_dir=E["cache_dir"])
    return [v.tolist() for v in _model.embed(texts, batch_size=32)]


def vec_literal(v):
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


# ---------- database ----------

def database_url():
    url = os.environ.get("DATABASE_URL", "")
    env = ROOT / ".env"
    if not url and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DATABASE_URL="):
                url = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not url:
        raise RuntimeError("No database connection: put DATABASE_URL=postgresql://user:password@host/dbname "
                           "in D:\\medtech_ocr\\.env")
    return url


def connect():
    import psycopg
    return psycopg.connect(database_url(), autocommit=False)


def create_schema(conn):
    docs, chunks = DB["documents_table"], DB["chunks_table"]
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cur.execute(f"""CREATE TABLE IF NOT EXISTS {docs} (
            id TEXT PRIMARY KEY, filename TEXT NOT NULL, created TIMESTAMPTZ, page_count INT, pages_read INT,
            ocr_model TEXT, doc_type TEXT, title TEXT, issue_date TEXT, summary JSONB,
            loaded_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
        cur.execute(f"""CREATE TABLE IF NOT EXISTS {chunks} (
            id BIGSERIAL PRIMARY KEY, document_id TEXT NOT NULL REFERENCES {docs}(id) ON DELETE CASCADE,
            page INT, kind TEXT NOT NULL, lang TEXT, chunk_index INT NOT NULL, content TEXT NOT NULL,
            embedding vector({E['dim']}) NOT NULL, embedding_model TEXT NOT NULL)""")
        cur.execute(f"CREATE INDEX IF NOT EXISTS {chunks}_doc_idx ON {chunks}(document_id)")
        cur.execute(f"CREATE INDEX IF NOT EXISTS {chunks}_emb_idx ON {chunks} USING hnsw (embedding vector_cosine_ops)")
    conn.commit()


def save_document(conn, doc, rows, vectors):
    """Insert or replace one document and all its passages (one transaction)."""
    docs, chunks = DB["documents_table"], DB["chunks_table"]
    with conn.cursor() as cur:
        cur.execute(f"""INSERT INTO {docs} (id, filename, created, page_count, pages_read, ocr_model, doc_type, title,
                        issue_date, summary) VALUES (%(id)s, %(filename)s, %(created)s, %(page_count)s, %(pages_read)s,
                        %(ocr_model)s, %(doc_type)s, %(title)s, %(issue_date)s, %(summary)s)
                        ON CONFLICT (id) DO UPDATE SET filename = EXCLUDED.filename, page_count = EXCLUDED.page_count,
                        pages_read = EXCLUDED.pages_read, ocr_model = EXCLUDED.ocr_model, doc_type = EXCLUDED.doc_type,
                        title = EXCLUDED.title, issue_date = EXCLUDED.issue_date, summary = EXCLUDED.summary,
                        loaded_at = now()""",
                    doc | {"summary": json.dumps(doc["summary"], ensure_ascii=False) if doc["summary"] else None})
        cur.execute(f"DELETE FROM {chunks} WHERE document_id = %s", (doc["id"],))
        cur.executemany(f"""INSERT INTO {chunks} (document_id, page, kind, lang, chunk_index, content, embedding,
                            embedding_model) VALUES (%s, %s, %s, %s, %s, %s, %s::vector, %s)""",
                        [(doc["id"], r["page"], r["kind"], r["lang"], r["chunk_index"], r["content"],
                          vec_literal(v), embedding_model_name()) for r, v in zip(rows, vectors)])
    conn.commit()


def store_job(job_dir):
    """Vectorize one app document and save it (used by the app when a document finishes).
    Returns the number of passages stored; raises on database or embedding errors."""
    item = job_document(job_dir)
    if not item:
        return 0
    doc, rows = item
    vectors = embed([r["content"] for r in rows]) if rows else []
    with connect() as conn:
        create_schema(conn)
        save_document(conn, doc, rows, vectors)
    return len(rows)


def load(dry_run, test_set=False):
    items = list(documents()) + (list(test_set_documents()) if test_set else [])
    if not items:
        print("No finished documents in", JOBS)
        return
    conn = None if dry_run else connect()
    if conn:
        create_schema(conn)
    total = 0
    for doc, rows in items:
        vectors = embed([r["content"] for r in rows]) if rows else []
        total += len(rows)
        print(f"{doc['filename']}: {doc['pages_read']} pages -> {len(rows)} passages "
              f"({sum(r['kind'] == 'translation' for r in rows)} translated, {sum(r['kind'] == 'summary' for r in rows)} summary)")
        if not dry_run:
            save_document(conn, doc, rows, vectors)
    if conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT count(*), count(DISTINCT document_id) FROM {DB['chunks_table']}")
            n, d = cur.fetchone()
        conn.close()
        print(f"Saved. The database now holds {n} passages from {d} documents.")
    else:
        print(f"Dry run: {total} passages from {len(items)} documents embedded; nothing written.")


def search(query, k):
    conn = connect()
    v = vec_literal(embed([query])[0])
    with conn.cursor() as cur:
        cur.execute(f"""SELECT d.filename, c.page, c.kind, 1 - (c.embedding <=> %s::vector) AS score, c.content
                        FROM {DB['chunks_table']} c JOIN {DB['documents_table']} d ON d.id = c.document_id
                        ORDER BY c.embedding <=> %s::vector LIMIT %s""", (v, v, k))
        for filename, page, kind, score, content in cur.fetchall():
            where = f"page {page}" if page else "summary"
            print(f"\n{score:.3f}  {filename} · {where} · {kind}\n  {content[:300]}")
    conn.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("load")
    lp.add_argument("--dry-run", action="store_true", help="embed but do not write to the database")
    lp.add_argument("--test-set", action="store_true", help="also store the 19 real test pages from step 1")
    sp = sub.add_parser("search")
    sp.add_argument("query")
    sp.add_argument("-k", type=int, default=5)
    a = ap.parse_args()
    try:
        load(a.dry_run, a.test_set) if a.cmd == "load" else search(a.query, a.k)
    except RuntimeError as e:
        sys.exit(str(e))

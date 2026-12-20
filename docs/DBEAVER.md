# Viewing the OCR vectors in DBeaver

The OCR results are stored in this project's own PostgreSQL 16 + pgvector (same setup as regulatory_intelligence:
programs in `D:\pgsql`, data in `D:\medtech_ocr\data\pg`, port **5434**).

## 1. Start the database (after a restart of the PC)

```
D:\medtech_ocr\.venv\Scripts\python D:\medtech_ocr\scripts\localdb.py start
```

## 2. Connect DBeaver

Database → New Database Connection → **PostgreSQL** → Next:

| Field | Value |
|---|---|
| Host | `localhost` |
| Port | `5434` |
| Database | `medtech_ocr` |
| Username | `medtech` |
| Password | the password in `D:\medtech_ocr\.env` (the part of `DATABASE_URL` between `medtech:` and `@localhost`) |

Press **Test Connection** (DBeaver may offer to download the PostgreSQL driver: accept), then **Finish**.
The tables are under medtech_ocr → Schemas → public → Tables / Views.

## 3. What to show

| Object | What it is |
|---|---|
| `ocr_documents` (table) | one row per OCR'd document: file, type, title, issue date, regulation summary (JSON) |
| `ocr_chunks` (table) | one row per text passage (~450 characters) with its **embedding**: a `vector(384)` of 384 numbers |
| `ocr_vectors_demo` (view) | the same passages in readable form: document, page, language, start of the text, vector length and its first 5 numbers |

Open `docs/dbeaver_demo.sql` in DBeaver (File → Open File) and run the queries one by one (Ctrl+Enter):
the stored documents, passages with vectors, a full vector, counts by language, and **semantic search in SQL**
(`<=>` = cosine distance), including an English passage finding the matching Hindi one.

## How the vectors are made

`scripts/vectorize.py load --test-set` cuts each document into passages and turns each passage into 384 numbers
with the multilingual model `paraphrase-multilingual-MiniLM-L12-v2` (runs on the PC's CPU, Hindi + English).
Passages with similar meaning get similar vectors, which is what the HNSW index (`ocr_chunks_emb_idx`) searches.

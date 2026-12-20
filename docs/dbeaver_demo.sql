-- CDSCO OCR vectors – demo queries for DBeaver
-- Database: medtech_ocr on localhost:5434 (see docs/DBEAVER.md). Run each query with Ctrl+Enter.

-- 1. The documents that were OCR'd
SELECT filename, doc_type, title, issue_date, pages_read, ocr_model
FROM ocr_documents
ORDER BY filename;

-- 2. How the text is stored: each passage with its vector (first 5 of the 384 numbers)
SELECT filename, page, kind, lang, vector_length, first_5_numbers, text_start
FROM ocr_vectors_demo;

-- 3. One full vector, as stored by pgvector
SELECT c.content, c.embedding
FROM ocr_chunks c
WHERE c.kind = 'summary'
LIMIT 1;

-- 4. What is stored, by type of passage and language
SELECT kind, lang, count(*) AS passages
FROM ocr_chunks
GROUP BY kind, lang
ORDER BY kind, lang;

-- 5. Semantic search in pure SQL: passages closest in MEANING to one chosen passage
--    (<=> is pgvector's cosine distance; 1 - distance = similarity). Change the text in LIKE to pick another.
WITH probe AS (
  SELECT embedding, content FROM ocr_chunks
  WHERE content LIKE '%Chairperson of the National Medical Commission%'
  LIMIT 1
)
SELECT round((1 - (c.embedding <=> p.embedding))::numeric, 3) AS similarity,
       d.filename, c.page, c.kind, c.lang, left(c.content, 160) AS passage
FROM ocr_chunks c
JOIN ocr_documents d ON d.id = c.document_id, probe p
ORDER BY c.embedding <=> p.embedding
LIMIT 8;

-- 6. Hindi and English passages about the same thing land close together (multilingual vectors)
WITH probe AS (
  SELECT embedding FROM ocr_chunks WHERE lang = 'hi' AND content LIKE '%राष्ट्रीय चिकित्सा आयोग%' LIMIT 1
)
SELECT round((1 - (c.embedding <=> p.embedding))::numeric, 3) AS similarity, c.lang, left(c.content, 140) AS passage
FROM ocr_chunks c, probe p
ORDER BY c.embedding <=> p.embedding
LIMIT 6;

-- 7. The regulation summary of a document (JSON)
SELECT filename, jsonb_pretty(summary) AS summary
FROM ocr_documents
WHERE summary IS NOT NULL;

-- Searching with your own question needs the question turned into a vector first:
--   D:\medtech_ocr\.venv\Scripts\python D:\medtech_ocr\scripts\vectorize.py search "your question"

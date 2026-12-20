# CDSCO PDF OCR – web version (for Vercel)

A static web app: everything runs in the visitor's browser. Each visitor connects **their own** AI vision model
(LM Studio or Ollama), so the website needs no server, no API keys and never receives the PDFs.

What it does: upload a PDF → every page is rendered (PDF.js) and read by the vision model in 2–3 strips →
Hindi pages are translated to English → the whole document is summarised as a regulation (what it is about,
what it covers with page references, who it applies to, products, key dates, legal basis, actions, contacts) →
dates and reference numbers in the summary are checked against the OCR text. The complete OCR text is shown
on request, with an English/original switch. Documents are kept in the browser (IndexedDB) and can be resumed.

## Deploy

```
cd web
vercel            # first time: links or creates the project; answer "./" as the code directory
vercel --prod     # publish
```
No build step and no environment variables. Files: `index.html`, `app.js`, `core.js`, `vercel.json`.

## What each user needs

A vision model reachable over **https** that allows requests from web pages (CORS):

- **LM Studio** (any computer): load a vision model (e.g. Qwen-VL / qwen3.x), Developer → start server,
  Settings → **Enable CORS**. Then `ngrok http 1234` and paste the https address into *Model settings*.
- **Ollama on Kaggle**: start Ollama with `OLLAMA_ORIGINS=*`, open an ngrok or Cloudflare tunnel to 11434,
  paste the https address.

The app detects the server type, lists its models and reads LM Studio's context length to size the summary
parts. A context of 16384 tokens or more is recommended (LM Studio: Context Length).

## Tests

`node web/test/core.test.js` – compares `core.js` with the tested Python code on the 19 real OCR texts
(needs `work/core_expected.json`, written from `scripts/build_viewer.py` and `scripts/run_llm.py`).

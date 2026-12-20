# CDSCO PDF OCR app

Upload a PDF, read it with the Kaggle vision model (or Tesseract), and review the extracted data.

## Start

Double-click `start_app.bat` in the project folder. It starts the app and opens http://127.0.0.1:8765.
Keep the black window open while you use the app; close it to stop the app.

## Use

1. Top right shows whether the Kaggle model is connected. If not: restart the Ollama and tunnel cells in the
   Kaggle notebook, open **Settings**, paste the new `https://….trycloudflare.com` address, press **Save and test**.
2. Drop a PDF on the left. Optionally enter pages (e.g. `1-3, 7`); empty means all pages.
3. Choose **Kaggle vision model** (accurate, ~1 min per page) or **Tesseract only** (offline, ~5–20 s per page).
4. Press **Start OCR**. Pages appear as they finish. The document summary collects the type, issue date,
   file number, notification numbers, Acts/Rules, PIN codes, phones, e-mails and every date.
5. **Download JSON** or **Download text** for the results.

If Kaggle stops during a run, the document shows *Stopped*: set the new address in Settings and press **Resume**.
Finished pages are kept. Unfinished documents also continue automatically when the app is restarted.

## Where things are

- Uploads and results: `jobs/` (one folder per document; not in git)
- Settings: `config/ocr_config.toml` (`[app]`, `[llm]`)
- Code: `app/server.py` (web server), `app/ocr_core.py` (OCR jobs), `app/static/index.html` (page);
  OCR and field extraction reuse `scripts/run_llm.py` and `scripts/build_viewer.py`.

## Sharing with the team

The app listens on this PC only. To share it, run ngrok **with a password**, because anyone with the link
could otherwise upload files and use your Kaggle model:

```
& "$env:APPDATA\npm\node_modules\ngrok\bin\ngrok.exe" http 127.0.0.1:8765 --basic-auth "team:choose-a-password"
```

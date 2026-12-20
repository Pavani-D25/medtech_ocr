"""PDF OCR web app: upload a PDF, OCR it with the Kaggle LLM (or Tesseract), view the extracted data.

Run:  .venv\\Scripts\\python app\\server.py      then open http://127.0.0.1:8765
Settings (host, port, jobs folder, LLM address) come from config/ocr_config.toml.
"""
import io
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_file

import ocr_core as core

APP_DIR = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = core.CFG["app"]["max_upload_mb"] * 1024 * 1024


def job_or_404(job_id):
    try:
        return core.job_dir(job_id)
    except KeyError:
        abort(404, "No such job.")


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(413)
def json_error(e):
    msg = getattr(e, "description", str(e))
    if e.code == 413:
        msg = f"The file is larger than {core.CFG['app']['max_upload_mb']} MB."
    return jsonify(error=msg), e.code


@app.get("/")
def index():
    return send_file(APP_DIR / "static" / "index.html")


@app.get("/api/settings")
def get_settings():
    return jsonify(llm_url=core.llm_url(), model=core.run_llm.L["model"],
                   tesseract=f"Tesseract eng+hin ({core.CFG['tesseract']['exe']})")


@app.post("/api/settings")
def save_settings():
    try:
        url = core.set_llm_url((request.get_json(silent=True) or {}).get("llm_url", ""))
    except ValueError as e:
        abort(400, str(e))
    return jsonify(llm_url=url, **core.test_llm(url))


@app.get("/api/settings/test")
def test_settings():
    return jsonify(core.test_llm())


@app.get("/api/jobs")
def jobs():
    return jsonify(core.list_jobs())


@app.post("/api/jobs")
def new_job():
    f = request.files.get("pdf")
    if not f or not f.filename:
        abort(400, "Choose a PDF file first.")
    if not f.filename.lower().endswith(".pdf"):
        abort(400, "Only PDF files can be uploaded.")
    try:
        job = core.create_job(f.filename, f.read(), request.form.get("engine", "llm"),
                              request.form.get("pages", ""), request.form.get("tesseract_check") == "1")
    except ValueError as e:
        abort(400, str(e))
    return jsonify(job), 201


@app.get("/api/jobs/<job_id>")
def job(job_id):
    job_or_404(job_id)
    return jsonify(core.job_detail(job_id))


@app.post("/api/jobs/<job_id>/cancel")
def cancel(job_id):
    job_or_404(job_id)
    core.cancel(job_id)
    return jsonify(core.read_job(job_id))


@app.post("/api/jobs/<job_id>/resume")
def resume(job_id):
    job_or_404(job_id)
    core.resume(job_id)
    return jsonify(core.read_job(job_id))


@app.post("/api/jobs/<job_id>/save-db")
def save_db(job_id):
    job_or_404(job_id)
    try:
        core.save_to_db_async(job_id)
    except ValueError as e:
        abort(400, str(e))
    return jsonify(core.read_job(job_id))


@app.get("/api/jobs/<job_id>/pages/<int:page_no>.jpg")
def page_image(job_id, page_no):
    img = job_or_404(job_id) / "pages" / f"p{page_no:04d}.jpg"
    if not img.exists():
        abort(404, "Page image not ready.")
    return send_file(img, mimetype="image/jpeg", max_age=3600)


@app.get("/api/jobs/<job_id>/export.json")
def export_json(job_id):
    job_or_404(job_id)
    d = core.job_detail(job_id)
    data = {"file": d["job"]["filename"], "ocr_engine": d["job"]["model"], "created": d["job"]["created"],
            "regulation_summary": d["ai_summary"], "extracted_references": d["summary"],
            "pages": [{"page": r["page"], "text": r["text"], "english_translation": r.get("translation"),
                       "fields": r["fields"], "tesseract_check": r["compare"]} for r in d["pages"]]}
    buf = io.BytesIO(core.json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
    return send_file(buf, mimetype="application/json", as_attachment=True,
                     download_name=Path(d["job"]["filename"]).stem + "_ocr.json")


@app.get("/api/jobs/<job_id>/export.txt")
def export_txt(job_id):
    job_or_404(job_id)
    name = Path(core.read_job(job_id)["filename"]).stem + "_ocr.txt"
    return send_file(io.BytesIO(core.export_text(job_id).encode("utf-8")), mimetype="text/plain; charset=utf-8",
                     as_attachment=True, download_name=name)


if __name__ == "__main__":
    core.start_worker()
    host, port = core.CFG["app"]["host"], core.CFG["app"]["port"]
    print(f"PDF OCR app running at http://{host}:{port}  (Ctrl+C to stop)", flush=True)
    app.run(host=host, port=port, threaded=True, use_reloader=False)

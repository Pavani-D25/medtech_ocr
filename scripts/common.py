"""Shared helpers: config loading, page rendering, digit normalisation."""
import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path(os.environ.get("OCR_CONFIG", ROOT / "config" / "ocr_config.toml"))


def load_config():
    with open(CONFIG_PATH, "rb") as f:
        cfg = tomllib.load(f)
    for key in ("data_dir", "work_dir", "docs_dir", "model_cache"):
        Path(cfg["paths"][key]).mkdir(parents=True, exist_ok=True)
    for name, value in cfg.get("model_cache_env", {}).items():
        Path(value).mkdir(parents=True, exist_ok=True)
        os.environ[name] = value  # override: model downloads must not land on C:
    return cfg


def render_page(pdf_path, page_no, dpi, out_png):
    """Render 1-based page_no of pdf_path to a grayscale PNG (cached)."""
    import fitz
    out_png = Path(out_png)
    if out_png.exists():
        return out_png
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(pdf_path) as doc:
        pix = doc[page_no - 1].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
        pix.save(out_png)
    return out_png


# Devanagari digits U+0966..U+096F -> ASCII 0..9
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def normalise_digits(text):
    """Convert Devanagari digits to Latin digits. Raw text is kept separately by callers."""
    return text.translate(DEVANAGARI_DIGITS)

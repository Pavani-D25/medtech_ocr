"""Collect each engine's raw output for the 5 benchmark pages into testset/side_by_side/.

testset/side_by_side/{page_id}/page.png            the 300 dpi page image
testset/side_by_side/{page_id}/1_tesseract.txt     Tesseract eng+hin
testset/side_by_side/{page_id}/2_paddleocr.txt     PaddleOCR PP-OCRv5 mobile (routed recogniser)
testset/side_by_side/{page_id}/3_easyocr.txt       EasyOCR hi+en
testset/side_by_side/{page_id}/4_llm.txt           Qwen3.8-27B Q4 vision LLM (Ollama on Kaggle)
Raw = exactly what the engine returned (no digit normalisation).
"""
import shutil
from pathlib import Path

from common import load_config

CFG = load_config()
ROOT = Path(__file__).resolve().parent.parent
OCR = Path(CFG["paths"]["work_dir"]) / "ocr"
OUT = ROOT / "testset" / "side_by_side"
PAGES = ["S01", "S03", "S07", "S08", "S09"]
SOURCES = [("1_tesseract.txt", "tesseract/bench_eng_hin_cpu"),
           ("2_paddleocr.txt", "paddle/bench_routed_cpu"),
           ("3_easyocr.txt", "easyocr/bench_hi_en_cpu"),
           ("4_llm.txt", "llm/qwen3_8_27b_q4")]


def main():
    for pid in PAGES:
        d = OUT / pid
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / "testset" / "real" / f"{pid}.png", d / "page.png")
        for name, src in SOURCES:
            shutil.copy(OCR / src / f"{pid}.raw.txt", d / name)
    print("wrote", OUT)


if __name__ == "__main__":
    main()

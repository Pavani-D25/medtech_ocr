## Table A – Tesseract language settings (real set, 300 dpi, no cleaning, normalised text)


**All 19 pages**

| -l | numbers found | number precision | dates found | date precision |
|---|---|---|---|---|
| `eng` | 93.0% (529/569) | 89.7% | 61.4% (43/70) | 97.7% |
| `hin` | 51.3% (292/569) | 7.3% | 21.4% (15/70) | 53.6% |
| `hin+eng` | 52.0% (296/569) | 50.0% | 35.7% (25/70) | 75.8% |
| `eng+hin` | 94.0% (535/569) | 89.0% | 90.0% (63/70) | 95.5% |

**Hindi / bilingual pages (S01–S03, T01–T04)**

| -l | numbers found | number precision | dates found | date precision |
|---|---|---|---|---|
| `eng` | 95.7% (246/257) | 84.8% | 28.6% (8/28) | 100.0% |
| `hin` | 55.6% (143/257) | 26.8% | 46.4% (13/28) | 81.2% |
| `hin+eng` | 57.6% (148/257) | 52.5% | 64.3% (18/28) | 100.0% |
| `eng+hin` | 97.7% (251/257) | 86.6% | 100.0% (28/28) | 93.3% |

**English-only pages (12)**

| -l | numbers found | number precision | dates found | date precision |
|---|---|---|---|---|
| `eng` | 90.7% (283/312) | 94.3% | 83.3% (35/42) | 97.2% |
| `hin` | 47.8% (149/312) | 4.3% | 4.8% (2/42) | 16.7% |
| `hin+eng` | 47.4% (148/312) | 47.7% | 16.7% (7/42) | 46.7% |
| `eng+hin` | 91.0% (284/312) | 91.3% | 83.3% (35/42) | 97.2% |

## Table B – Digit normalisation (real set, all 19 pages)

| engine / -l | Devanagari digits in output | numbers found: raw → normalised | dates found: raw → normalised |
|---|---|---|---|
| Tesseract `eng` | 0 | 93.0% → 93.0% | 61.4% → 61.4% |
| Tesseract `hin` | 2318 | 48.9% → 51.3% | 21.4% → 21.4% |
| Tesseract `hin+eng` | 31 | 51.5% → 52.0% | 35.7% → 35.7% |
| Tesseract `eng+hin` | 33 | 93.3% → 94.0% | 90.0% → 90.0% |
| LLM: Qwen3.8-27B Q4 (Kaggle) | 9 | 99.0% → 99.8% | 100.0% → 100.0% |

## Table C – Resolution and cleaning (Tesseract, real set, normalised text, all pages)

| -l | dpi | cleaning | numbers found | dates found | Latin 1 read as 7 |
|---|---|---|---|---|---|
| `eng` | 300 | none | 93.0% | 61.4% | 0 |
| `eng` | 300 | deskew+CLAHE+Otsu | 84.4% | 60.0% | 0 |
| `eng` | 400 | none | 92.4% | 58.6% | 0 |
| `eng` | 400 | deskew+CLAHE+Otsu | 80.1% | 61.4% | 0 |
| `eng+hin` | 300 | none | 94.0% | 90.0% | 0 |
| `eng+hin` | 300 | deskew+CLAHE+Otsu | 85.2% | 84.3% | 0 |
| `eng+hin` | 400 | none | 92.3% | 88.6% | 0 |
| `eng+hin` | 400 | deskew+CLAHE+Otsu | 85.1% | 84.3% | 0 |
| `hin+eng` | 300 | none | 52.0% | 35.7% | 14 |
| `hin+eng` | 300 | deskew+CLAHE+Otsu | 47.4% | 35.7% | 17 |
| `hin+eng` | 400 | none | 50.3% | 37.1% | 19 |
| `hin+eng` | 400 | deskew+CLAHE+Otsu | 47.8% | 37.1% | 18 |
| `hin` | 300 | none | 51.3% | 21.4% | 2 |
| `hin` | 300 | deskew+CLAHE+Otsu | 49.6% | 22.9% | 8 |
| `hin` | 400 | none | 51.0% | 22.9% | 10 |
| `hin` | 400 | deskew+CLAHE+Otsu | 48.7% | 22.9% | 8 |

## Table D – Engine comparison on the real set (300 dpi, normalised text)


**All 19 pages**

| engine | numbers found | number precision | dates found | date precision |
|---|---|---|---|---|
| LLM: Qwen3.8-27B Q4 (Kaggle) | 99.8% (568/569) | 99.3% | 100.0% (70/70) | 100.0% |
| Tesseract 5.5.3 eng+hin | 94.0% (535/569) | 89.0% | 90.0% (63/70) | 95.5% |

**Hindi / bilingual pages (S01–S03, T01–T04)**

| engine | numbers found | number precision | dates found | date precision |
|---|---|---|---|---|
| LLM: Qwen3.8-27B Q4 (Kaggle) | 99.6% (256/257) | 98.8% | 100.0% (28/28) | 100.0% |
| Tesseract 5.5.3 eng+hin | 97.7% (251/257) | 86.6% | 100.0% (28/28) | 93.3% |

**English-only pages (12)**

| engine | numbers found | number precision | dates found | date precision |
|---|---|---|---|---|
| LLM: Qwen3.8-27B Q4 (Kaggle) | 100.0% (312/312) | 99.7% | 100.0% (42/42) | 100.0% |
| Tesseract 5.5.3 eng+hin | 91.0% (284/312) | 91.3% | 83.3% (35/42) | 97.2% |

**Scanned pages only (S01–S14)**

| engine | numbers found | number precision | dates found | date precision |
|---|---|---|---|---|
| LLM: Qwen3.8-27B Q4 (Kaggle) | 99.7% (389/390) | 99.0% | 100.0% (56/56) | 100.0% |
| Tesseract 5.5.3 eng+hin | 92.3% (360/390) | 87.8% | 87.5% (49/56) | 94.2% |

**Latin 1 read as 7 (real set):** LLM: Qwen3.8-27B Q4 (Kaggle): 0, Tesseract 5.5.3 eng+hin: 0


## Table E – Synthetic set (born-digital pages; the PDF text layer is the ground truth)

Engines are compared on the same images only: those every engine finished (column n).

CER/WER are reading-order sensitive; word recall is order-free. Devanagari CER is measured against a legacy-encoded text layer and is an upper bound (see report).


**All pages**

| engine | image | n | CER | WER | word recall | Latin CER | Devanagari CER | numbers found | digit runs found / precision | dates found |
|---|---|---|---|---|---|---|---|---|---|---|
| LLM: Qwen3.8-27B Q4 (Kaggle) | clean | 26 | 19.5% | 27.3% | 88.6% | 19.3% | 19.3% | 97.5% (917/940) | 99.0% / 99.6% | 100.0% (49/49) |
| LLM: Qwen3.8-27B Q4 (Kaggle) | degraded | 25 | 19.9% | 26.9% | 88.1% | 20.2% | 18.1% | 95.3% (791/830) | 96.1% / 100.0% | 100.0% (49/49) |
| Tesseract 5.5.3 eng+hin | clean | 26 | 10.7% | 21.6% | 86.2% | 8.2% | 16.6% | 90.8% (854/940) | 92.2% / 94.5% | 98.0% (48/49) |
| Tesseract 5.5.3 eng+hin | degraded | 25 | 18.3% | 34.2% | 81.4% | 17.0% | 19.0% | 79.8% (662/830) | 81.1% / 81.9% | 93.9% (46/49) |

**English pages**

| engine | image | n | CER | WER | word recall | Latin CER | Devanagari CER | numbers found | digit runs found / precision | dates found |
|---|---|---|---|---|---|---|---|---|---|---|
| LLM: Qwen3.8-27B Q4 (Kaggle) | clean | 13 | 25.9% | 29.1% | 98.5% | 25.9% | – | 98.8% (473/479) | 99.7% / 99.5% | 100.0% (6/6) |
| LLM: Qwen3.8-27B Q4 (Kaggle) | degraded | 12 | 28.3% | 29.5% | 99.1% | 28.3% | – | 96.2% (355/369) | 96.8% / 100.0% | 100.0% (6/6) |
| Tesseract 5.5.3 eng+hin | clean | 13 | 10.7% | 18.6% | 95.2% | 9.6% | – | 89.8% (430/479) | 91.3% / 95.6% | 100.0% (6/6) |
| Tesseract 5.5.3 eng+hin | degraded | 12 | 23.5% | 38.5% | 90.0% | 21.1% | – | 72.6% (268/369) | 74.7% / 80.6% | 100.0% (6/6) |

**Hindi / bilingual pages**

| engine | image | n | CER | WER | word recall | Latin CER | Devanagari CER | numbers found | digit runs found / precision | dates found |
|---|---|---|---|---|---|---|---|---|---|---|
| LLM: Qwen3.8-27B Q4 (Kaggle) | clean | 13 | 12.6% | 25.5% | 78.5% | 5.2% | 19.3% | 96.3% (444/461) | 98.1% / 99.6% | 100.0% (43/43) |
| LLM: Qwen3.8-27B Q4 (Kaggle) | degraded | 13 | 11.9% | 24.6% | 78.4% | 5.2% | 18.1% | 94.6% (436/461) | 95.4% / 100.0% | 100.0% (43/43) |
| Tesseract 5.5.3 eng+hin | clean | 13 | 10.7% | 24.6% | 77.2% | 5.3% | 16.6% | 92.0% (424/461) | 93.2% / 93.2% | 97.7% (42/43) |
| Tesseract 5.5.3 eng+hin | degraded | 13 | 13.4% | 30.3% | 73.9% | 9.5% | 18.1% | 85.5% (394/461) | 87.4% / 83.1% | 93.0% (40/43) |

## Table G – All four engines on the 5 benchmark pages (S01, S03, S07, S08, S09)

PaddleOCR and EasyOCR were only run on these 5 pages (see report). raw = engine output as is; norm = Devanagari digits converted to Latin.

| engine | text | numbers found | number precision | dates found | date precision |
|---|---|---|---|---|---|
| Tesseract eng+hin | raw | 94.4% (152/161) | 86.9% | 87.9% (29/33) | 93.5% |
| Tesseract eng+hin | norm | 95.0% (153/161) | 87.9% | 87.9% (29/33) | 93.5% |
| PaddleOCR PP-OCRv5 mobile | raw | 90.7% (146/161) | 88.0% | 84.8% (28/33) | 90.3% |
| PaddleOCR PP-OCRv5 mobile | norm | 93.2% (150/161) | 90.4% | 90.9% (30/33) | 93.8% |
| EasyOCR hi+en | raw | 32.3% (52/161) | 53.1% | 27.3% (9/33) | 100.0% |
| EasyOCR hi+en | norm | 75.2% (121/161) | 65.4% | 54.5% (18/33) | 94.7% |
| LLM Qwen3.8-27B Q4 | raw | 98.1% (158/161) | 99.4% | 100.0% (33/33) | 100.0% |
| LLM Qwen3.8-27B Q4 | norm | 99.4% (160/161) | 98.2% | 100.0% (33/33) | 100.0% |

## Table F – Speed and memory

| engine run | device | pages | median s/page | model load s | peak RAM GB | GPU mem GB |
|---|---|---|---|---|---|---|
| tesseract `bench_eng_hin_cpu` (real) | cpu (1 parallel pages, 1 thread each) | 5 | 5.91 | 0 | 0.08 | – |
| paddle `bench_routed_cpu` (real) | cpu | 5 | 57.88 | 4.3 | 3.44 | – |
| easyocr `bench_hi_en_cpu` (real) | cpu | 5 | 118.75 | 4.9 | 4.18 | – |
| tesseract `eng_hin_300_raw` (synthetic) | cpu (3 parallel pages, 1 thread each) | 60 | 4.05 | 0 | 0.08 | – |
| llm `qwen3_8_27b_q4` (real) | Kaggle GPU via Cloudflare tunnel | 19 | 67.8 (incl. retries; median strip 30.3 s) | – | remote (local client < 0.1) | 18.7 (on Kaggle) |
| llm `qwen3_8_27b_q4` (synthetic) | Kaggle GPU via Cloudflare tunnel | 51 | 73.4 (incl. retries; median strip 37.7 s) | – | remote (local client < 0.1) | 18.7 (on Kaggle) |

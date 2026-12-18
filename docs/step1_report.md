# Step 1 report – OCR engine evaluation for CDSCO / Gazette documents

Date: 2026-12-18 · Prepared by Claude Code for Pavani D. · Status: step 1 complete, no batch pipeline built.

## 1. Summary and recommendation

**Recommendation: use the vision LLM (Qwen3.8-27B Q4, served by Ollama on Kaggle) as the OCR engine, as the team
requested, and keep Tesseract `eng+hin` as a fast local fallback and cross-check for numbers.**

| | LLM Qwen3.8-27B (Kaggle) | Tesseract 5.5.3 `eng+hin` |
|---|---|---|
| Real set, numbers found (19 pages, 569 numbers) | **99.8%** | 94.0% |
| Real set, dates found (70 dates) | **100%** | 90.0% |
| Real set, number/date errors in total | **4** | 91 |
| Synthetic set, digit runs found – clean / degraded | **99.0% / 96.1%** | 92.2% / 81.1% |
| Synthetic set, dates found – clean / degraded (49 dates) | **100% / 100%** | 98.0% / 93.9% |
| Synthetic set, words found (order-free) – clean / degraded | **88.6% / 88.1%** | 86.2% / 81.4% |
| Synthetic set, CER on running-text pages (no tables) | ~2–4% | ~3–5% |
| Speed (median per page) | ~68 s (remote GPU) | ~4–6 s (local CPU, 1 thread) |

Why:
- It has the fewest number and date errors on both test sets, holds up on degraded images, and never showed the
  "2010 → 2070" confusion. It also read the faint stamp dates and a handwritten date that Tesseract missed.
- It reads Hindi and English on the same page without any language setting.

Conditions before relying on it (details in section 9):
1. **The real-set ground truth was written by Claude (another LLM) and is unverified.** On hard spots (faint stamps,
   handwriting) both could be wrong in the same way, which would inflate the LLM's real-set score. The synthetic set,
   whose ground truth is the PDFs' own text, shows the more conservative picture. Please check some
   `testset/real/*.txt` files by hand.
2. LLMs can "tidy up" text. Keep checking numbers and dates (e.g. compare with Tesseract and flag disagreements).
3. The Kaggle + Cloudflare quick-tunnel setup is fragile: the URL changes on every restart, the tunnel drops
   requests that are silent for 100 s, and the session went down once during this run.

## 2. Setup

- Project: `D:\medtech_ocr` (git repository, local commit only).
- **Config, no hard-coded paths:** `config/ocr_config.toml` (paths, Tesseract, LLM endpoint, model caches).
- **Tesseract:** existing install, used read-only: `D:\tesseract\Library\bin\tesseract.exe`,
  `--tessdata-dir D:\tesseract\share\tessdata` (the folder next to the exe only has `eng` and `tha`).
  Version 5.5.3 (leptonica 1.87.0), `hin` data present. **Default language is now `eng+hin`.**
- **LLM:** Ollama on the team's Kaggle notebook, model `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q4_K_M` (27.3B parameters,
  4-bit, 18.7 GB, fully on the Kaggle GPU), reached through a Cloudflare quick tunnel (`[llm] url` in the config).
  Pages are sent as 2–3 horizontal strips cut at blank rows (1600 px wide) with streaming on, temperature 0,
  thinking off (`scripts/run_llm.py`).
- Python 3.12 venv on D: (`.venv`, `requirements.txt`). **All downloads and model caches are on D:**
  (`.cache/`, set via `[model_cache_env]` in the config); nothing was downloaded to the C: user folders.
- Every script reads the config through `scripts/common.py`.

## 3. Hardware (`data/hardware.txt`)

| | |
|---|---|
| CPU | Intel Core i7-12650H, 10 cores / 16 threads |
| RAM | 15.7 GB |
| Disk | **C: 9.5 GB free of 200 GB at the start, 0.1 GB later in the session**; D: 277 GB free; E: 373 GB free |
| NVIDIA GPU | **Yes** – GeForce RTX 3050 Laptop, 4 GB (driver supports CUDA 13.3). Not used for the results below. |
| OS | Windows 11 Home |

**C: is full.** It was not filled by this project (the largest recent writes on C: were the Claude desktop app's VM
disk, ~7 GB + 3.4 GB, and VS Code extension updates). While C: was full, Windows ran low on memory and two
background jobs were stopped. Free space on C: soon.

## 4. Inventory (`data/inventory_files.csv`, `data/inventory_pages.csv`)

- 26 PDFs, 392 pages: 16 scanned PDFs (340 pages, incl. the 279-page classification list) and 10 born-digital PDFs
  (52 pages). All SHA-256 checksums match `input/samples_manifest.tsv`.
- Scans are 200–300 dpi (the 279-page list ~164 dpi). That list already has a text layer on 189 pages.
- `2020_cdsco_device_document.pdf` page 1 is a scan without text; all other born-digital pages have visible text.
- **The Hindi text layers of the gazette PDFs are garbled** by a legacy font encoding (e.g. "प्रकाजित" for
  "प्रकाशित", "िनवरी" for "जनवरी"). Their digits are correct.
- **No Devanagari numerals anywhere:** 0 Devanagari digits in every text layer, and a full-page OCR survey of the
  two scanned Hindi gazettes (36 pages, `data/results/digit_script_survey.csv`) found only noise from dotted and
  ruled lines. These gazettes print Latin digits, even inside Hindi sentences.

## 5. Test sets

**Real set – 19 pages** (`data/test_set.csv`, `testset/real/`): 14 scanned pages chosen to cover the hard cases
(Hindi gazettes, bilingual small print, two-column list, low contrast, old scan, typewriter, faded/skewed, table,
form grid, stamps, handwriting, photo brochure) and 5 rendered pages from born-digital PDFs.
- `testset/real/{id}.png` – the 300 dpi image; `testset/real/{id}.txt` – the answers (every number/date-bearing
  line). **Status: written by Claude, unverified.** Edit the `.txt` files and run `scripts/make_gt.py` to rescore.
- Scored on numbers (569) and dates (70); dates are compared as ISO dates, so "19 मई, 2010" = "MAY 19, 2010".

**Synthetic set – 30 pages × 2 images** (`data/synthetic_set.csv`, `testset/synthetic/`): 13 Hindi/bilingual
gazette pages and 17 English CDSCO pages from `input/text_pdfs`. Each is rendered clean at 300 dpi and as a
degraded copy (150 dpi, Gaussian blur σ 0.9, rotation up to ±1.5°, noise σ 12). The PDF's own text layer is the
ground truth (`Yxx.gt.txt`). Scored with CER, WER, order-free word recall, Latin-only and Devanagari-only CER,
numbers, digit runs and dates (`scripts/evaluate_synthetic.py`).
**Completed: 51 of 60 images** (Y01–Y25 clean + degraded, Y26 clean). The Kaggle session stopped three times; the
last 9 images (Y26 degraded – Y30) are missing for the LLM. Engines are compared on the same 51 images only.
To finish: restart the Kaggle tunnel, set `[llm] url`, run `scripts/run_llm.py --set synthetic` (it resumes), then
re-run `evaluate_synthetic.py` and `report_tables.py`.

## 6. The number problem ("2010 → 2070")

The page prints **Latin** digits, also on the Hindi line ("मई 19, 2010"). The error comes from Tesseract's
**language order**, not from scan quality.

**Test 1 – language settings on the same pages** (real set, 300 dpi, Table A):

| `-l` | numbers found | number precision | dates found |
|---|---|---|---|
| `eng` | 93.0% | 89.7% | 61.4% (cannot read Hindi month names) |
| `hin` | 51.3% | 7.3% | 21.4% |
| `hin+eng` | 52.0% | 50.0% | 35.7% |
| **`eng+hin`** | **94.0%** | **89.0%** | **90.0%** |

With Hindi first, Tesseract reads the Latin "1" as 7, 4 or 0 (2010 → 2070, 1932 → 7932, 1945 → 945). `hin` alone
outputs 2,318 Devanagari digits for pages that print none. **`eng+hin` never read a Latin 1 as 7.**

**Test 2 – digit normalisation** (Table B, raw text kept as `*.raw.txt`, normalised as `*.norm.txt`):
Devanagari digits are converted to Latin in a separate normalised text. For Tesseract `eng+hin` it changes little
(93.3% → 94.0%), because these documents print Latin digits. It matters a lot for EasyOCR, which writes Latin
digits as Devanagari (32% → 75% on 5 pages, Table G). The LLM produced 9 Devanagari digits (99.0% → 99.8%).
Keep it: it is harmless and protects against engines that output Devanagari digits.

**Test 3 – 300 vs 400 dpi and cleaning** (Table C): neither fixes the confusion. `hin+eng` has 14 "1 → 7" errors at
300 dpi, 19 at 400 dpi and 17–18 after cleaning. Cleaning (deskew + CLAHE + Otsu) lowers results overall
(`eng+hin` 94.0% → 85.2%): it helped only the skewed page S09 and made Tesseract drop whole table rows on T05.
400 dpi gave no gain. **Use 300 dpi, no cleaning, `eng+hin`.**

**Test 4 – every error** is listed in **`docs/step1_errors.md`** with page and correct value: LLM (4 errors),
Tesseract `eng+hin` (91), Tesseract `hin+eng` (379); `data/results/errors.csv` holds the errors of every setting.
The LLM's 4: three on S01 where the abbreviation mark in "डी० एल०" was read as a Devanagari zero
("33004/99" → "0-33004/99"), and the handwritten "781 GI/06-3" on S04 (excluded from the ground truth as
handwriting) read as "78165/06-3".

## 7. Engine comparison

### 7.1 Real set (19 pages, numbers and dates; Table D)

| engine | numbers found | number precision | dates found | date precision |
|---|---|---|---|---|
| **LLM Qwen3.8-27B** | **99.8%** (568/569) | **99.3%** | **100%** (70/70) | **100%** |
| Tesseract `eng+hin` | 94.0% (535/569) | 89.0% | 90.0% (63/70) | 95.5% |

On the 14 scanned pages only: LLM 99.7% numbers / 100% dates; Tesseract 92.3% / 87.5%. Tesseract's date misses: the
stamps "12 JUN 2026" (missed) and "13 JUL 2012" (read as the 3rd), the faint stamp "28 AUG 2014", the handwritten
"12-04-2021", "4th December, 2012" and "3rd September, 2024" (superscripts), and a table date on S09; it also read
the Hindi header of S01 twice (extra copies of 19 May 2010).

### 7.2 All four engines on the same 5 scanned pages (Table G, normalised)

| engine | numbers found | dates found |
|---|---|---|
| **LLM Qwen3.8-27B** | **99.4%** | **100%** |
| Tesseract `eng+hin` | 95.0% | 87.9% |
| PaddleOCR 3.8 (PP-OCRv5 mobile) | 93.2% | 90.9% |
| EasyOCR 1.7.2 `hi+en` | 75.2% | 54.5% |

### 7.3 Synthetic set (30 pages; text layer = ground truth; Table E)

Same 51 images for both engines (26 clean, 25 degraded). Full table with English/Hindi splits: Table E.

| engine | image | numbers found | digit runs found / precision | dates found | words found (order-free) | CER | Latin CER | Devanagari CER* |
|---|---|---|---|---|---|---|---|---|
| **LLM Qwen3.8-27B** | clean | **97.5%** | **99.0% / 99.6%** | **100%** | **88.6%** | 19.5% | 19.3% | 19.3% |
| **LLM Qwen3.8-27B** | degraded | **95.3%** | **96.1% / 100%** | **100%** | **88.1%** | 19.9% | 20.2% | 18.1% |
| Tesseract `eng+hin` | clean | 90.8% | 92.2% / 94.5% | 98.0% | 86.2% | 10.7% | 8.2% | 16.6% |
| Tesseract `eng+hin` | degraded | 79.8% | 81.1% / 81.9% | 93.9% | 81.4% | 18.3% | 17.0% | 19.0% |

\* upper bound: the Hindi ground truth comes from garbled legacy-font text layers.

How to read this:
- **Numbers and dates:** the LLM is clearly better and barely affected by degradation (digit runs 99.0% → 96.1%);
  Tesseract drops from 92.2% to 81.1% and also invents more numbers (precision 81.9% on degraded images).
- **The LLM's higher CER comes from tables, not from misread text.** On the table pages (Y15, Y19–Y25: device
  classification lists and landscape tables) the LLM lists cells column-by-column while the text layer runs
  row-by-row, so CER is 18–71% although it finds 97–100% of the words. On running-text pages its CER is 2–4%
  (Tesseract 3–5%). For tables a structured output (e.g. ask the model for a Markdown table) should be tested in
  the next step.
- **Numbers found vs digit runs:** "numbers found" counts number tokens; the text layer sometimes splits one printed
  number into two tokens (e.g. "22042021-226709", digital-signature dates "2021.04.22"), which penalises the engine
  that prints it whole. Digit runs ignore separators and are the fairer number measure here.
- **Hindi:** on Hindi/bilingual pages the LLM's Latin CER is 5.2% on both clean and degraded images (Tesseract 5.3% →
  9.5%); its Devanagari CER is within the noise of the garbled ground truth (18–19% vs 17–18%), so the Hindi text
  quality of both engines cannot be ranked from this set. The real-set Hindi pages (numbers/dates) favour the LLM.

### 7.4 Speed and memory (Table F)

| engine | where | median s/page | peak RAM |
|---|---|---|---|
| Tesseract `eng+hin` | local CPU, 1 thread | 4–6 s | 0.08 GB |
| PaddleOCR PP-OCRv5 mobile | local CPU | 58 s | 3.4 GB |
| EasyOCR `hi+en` | local CPU | 119 s | 4.2 GB |
| LLM Qwen3.8-27B Q4 | Kaggle GPU via tunnel | ~68 s incl. retries (~30 s per strip) | local < 0.1 GB; 18.7 GB GPU on Kaggle |

CPU times come from a benchmark with one engine running at a time on the same 5 pages. A background app
(LightStudio) was using a lot of CPU, so treat CPU times as approximate.

### 7.5 PaddleOCR and EasyOCR – why only 5 pages

- PaddleOCR on Windows CPU: paddlepaddle 3.3.1 crashed (oneDNN error / access violation), 3.0.0 cannot load the
  current models; **3.2.2 works**, but only when the models are named explicitly – otherwise `lang='hi'` is
  silently ignored and Hindi comes out as Latin gibberish.
- EasyOCR needs ~2 min per page on CPU. A CUDA build of torch was being installed for the RTX 3050 when C: filled
  up and the job was stopped; **torch in `.venv` is currently broken** (CUDA build without its runtime packages),
  so PaddleOCR and EasyOCR cannot run until it is repaired or reverted to the CPU build.
- The team then decided to use the LLM only, so the full PaddleOCR/EasyOCR runs were not completed.

## 8. Side-by-side outputs

`testset/side_by_side/{S01,S03,S07,S08,S09}/` – the page image plus each engine's raw output:
`1_tesseract.txt`, `2_paddleocr.txt`, `3_easyocr.txt`, `4_llm.txt`. Pages: Hindi gazette, bilingual small print,
typewriter letter, faded/skewed notice, skewed order with table.

## 9. Limitations and risks

- **Real-set ground truth is unverified and was written by an LLM** (see section 1).
- **Hindi CER is an upper bound.** The synthetic set's Hindi ground truth comes from garbled text layers, so
  Devanagari CER (~17% for both engines) mostly measures the text layer's own errors; use it only to compare engines.
- **CER/WER depend on reading order.** Tables and two-column pages are read in different orders by different
  engines; the order-free word recall and the digit-run measure are less sensitive to this.
- **LLM risks:** it can normalise or "correct" text; outputs depend on the prompt and model version; the Kaggle
  session must be running; the quick-tunnel URL is public and has no authentication (do not share it); page images
  leave the machine (these are public government documents).
- **Small sample:** 19 + 30 pages. The differences between the LLM and Tesseract are large and consistent, but exact
  percentages will move with more pages.

## 10. Reproduce

```
.venv\Scripts\python scripts\inventory.py          # inventory
.venv\Scripts\python scripts\run_ocr.py prepare     # render real pages (300/400 dpi, raw/clean)
.venv\Scripts\python scripts\run_ocr.py tesseract   # Tesseract language x dpi x cleaning grid
.venv\Scripts\python scripts\synthetic.py           # build the synthetic set
.venv\Scripts\python scripts\make_gt.py             # real-set ground truth from testset/real/*.txt
.venv\Scripts\python scripts\run_engines.py tesseract --set synthetic
.venv\Scripts\python scripts\run_llm.py --set real  # and --set synthetic (set [llm] url first)
.venv\Scripts\python scripts\evaluate.py; scripts\digit_confusions.py; scripts\evaluate_synthetic.py
.venv\Scripts\python scripts\report_tables.py       # docs/step1_tables.md + docs/step1_errors.md
```

All tables: `docs/step1_tables.md`. All errors: `docs/step1_errors.md`.

## 11. Not done in step 1

- No batch pipeline (as instructed).
- PaddleOCR/EasyOCR full runs (see 7.5); torch in `.venv` needs repair if they are needed again.
- Hand verification of the real-set ground truth (team task).

# Data

Put legally obtained source data in `data/raw/`. The `freeze-data` command copies
operator-prepared question and answer files into `data/frozen/` and records their
SHA-256 digests. It never downloads hidden competition data and never edits the
price snapshot.

## Downloaded Setup

The current workspace contains:

- `raw/math500_test.jsonl`: public MATH-500 test data from Hugging Face
  (`HuggingFaceH4/MATH-500`, test split).
- `frozen/math500_level45_questions.jsonl` and `frozen/math500_level45_answers.jsonl`: deterministic 30-question fallback, split evenly between levels 4 and 5.
- `raw/aimo3_reference.csv`: 10 public AIMO 3 reference problems and labels
  from a GitHub mirror. This is not an official Kaggle download.
- `raw/aimo3_reference_problems.pdf`: public AIMO 3 reference-problem PDF mirror.
- `frozen/aimo3_reference_questions.jsonl` and `frozen/aimo3_reference_answers.jsonl`: the separate AIMO reference evaluation set.
- `frozen/dataset_manifest.json`: source URLs, SHA-256 hashes, and selection
  notes.
- `frozen/price_snapshot.json`: conservative peak pricing snapshot for
  CNY 2/CNY 0.04/CNY 8 per million uncached-input/cached-input/output tokens,
  verified against the official provider price page on 2026-11-14 UTC.
  Re-verify it before any later real API run.
- `raw/matharena_hmmt_feb_2026.jsonl` and `raw/matharena_aime_2026.jsonl`:
  public MathArena 2026 competition math sets from Hugging Face
  (`MathArena/hmmt_feb_2026` and `MathArena/aime_2026`).
- `frozen/hmmt2026_prescreen_questions.jsonl` / `hmmt2026_prescreen_answers.jsonl`
  (6 disjoint problems) and `frozen/hmmt2026_main_questions.jsonl` /
  `hmmt2026_main_answers.jsonl` (16 disjoint hard problems), each with its own
  `*_manifest.json` SHA-256 record so the original `dataset_manifest.json` is
  untouched.

The frozen fallback contains 30 MATH-500 level 4-5 items (15 per level) and
10 AIMO 3 reference problems. Use `configs/math500.toml` and
`configs/aimo_reference.toml` as separate runs and report their metrics
separately. `configs/main.toml` is provided for convenience and preserves each
question's dataset label, but its aggregate accuracy must not be used. Confirm
course and competition usage terms for the AIMO mirror before graded use. No
private/test answers or scoring endpoints were accessed.

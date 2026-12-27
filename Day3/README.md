# Day 3 — Evaluation Engineering

## Files
- `golden_dataset.json` — 20 Q&A pairs, 2 per document
- `evaluate.py` — runs `/ask` on all 20, writes `rag_outputs.json`
- `ragas_eval.py` — RAGAS evaluation (4 metrics)
- `ragas_scores.csv` — output scores (failed run — see NOTES)
- `NOTES.md` — metrics, failed run analysis, diagnostics
- `interviewQA.md` — spoken answers

## Run
```bash
cd Day3
python evaluate.py      # generates rag_outputs.json
python ragas_eval.py    # runs RAGAS, writes ragas_scores.csv
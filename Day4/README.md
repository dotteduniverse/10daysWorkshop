# Day 4 — Observability, Cost, and LLMOps

## What this is
Structured logging, a log analyzer, and a Streamlit dashboard for the Day 1
RAG pipeline. Every `/ask` call writes one JSON line to `Day4/logs.jsonl`.

## Files

| File | Purpose |
| :--- | :--- |
| `Day4/logs.jsonl` | One JSON line per `/ask` call |
| `Day4/log_analyzer.py` | Prints p50/p95 latency, token totals, slowest calls |
| `Day4/dashboard.py` | Streamlit dashboard: metrics, latency, tokens, citations |
| `Day4/NOTES.md` | MLOps vs LLMOps, golden signals, TTFT/ITL, cost model |
| `Day4/interviewQA.md` | Spoken answers for observability and LLMOps questions |

## Run

```bash
cd D:\projects\AIML\10daysWorkshop
python Day4\log_analyzer.py
```

Dashboard:

```bash
cd Day4
streamlit run dashboard.py
```

Open `http://localhost:8501`.

## Log schema

```json
{
  "timestamp": "2026-12-28T05:56:08Z",
  "question": "How long do I have to request a refund?",
  "model": "openai/gpt-oss-20b",
  "prompt_tokens": 487,
  "completion_tokens": 81,
  "latency_ms": 2744.3,
  "retrieved_chunk_ids": [0, 4, 9, 2],
  "citation_count": 4,
  "answer_length": 67,
  "chunks_used": 4
}
```

## Measured results (3 calls)

| Metric | Value |
| :--- | :--- |
| Total calls | 3 |
| Errors | 0 |
| p50 latency | 2,679.9 ms |
| p95 latency | 2,744.3 ms |
| Total tokens | 1,347 |
| Avg tokens/call | 449.0 |
| Avg citations/call | 2.7 |

## Known limitations

- Only 3 log lines — enough to prove the pipeline, not enough for trend analysis.
- No log rotation or retention policy.
- No alerting on 429 rate limits — Day 3's failure would still be silent without a
  manual review of `logs.jsonl`.
- Token counts depend on the Groq response `usage` object; if the provider omits
  it, the fields are `null`.

## Connection to Day 3

Day 3's RAGAS run failed silently — the scores were zero because the judge LLM
calls failed, not because the RAG was bad. Day 4's logging is the fix: a 429
counter and an error log would have shown the quota exhaustion in real time.
# Day 4 — Observability, Cost, and LLMOps

## What was built

| File | Purpose |
| :--- | :--- |
| `Day1/rag.py` | Structured logging on every `ask()` call → `Day4/logs.jsonl` |
| `Day4/log_analyzer.py` | Latency percentiles, token totals, slowest calls |
| `Day4/dashboard.py` | Streamlit dashboard: metrics, latency, tokens, citations |
| `Day4/logs.jsonl` | 3 logged calls from live `/ask` runs |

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
| Avg prompt tokens | 372.3 |
| Avg completion tokens | 76.7 |
| Avg citations/call | 2.7 |

**Finding:** The refund question took ~2.7s; the warranty question took 458ms.
Latency is dominated by the Groq generation call, not retrieval. Prompt token
count (487 vs 334) is the main driver — each extra retrieved chunk adds ~150
prompt tokens.

## MLOps vs LLMOps

| Dimension | MLOps | LLMOps |
| :--- | :--- | :--- |
| What is managed | Model training, data pipelines, feature stores | Prompt versions, knowledge base quality, token cost |
| Core artifacts | Datasets, model weights, feature definitions | Prompts, retrieval indexes, guardrail configs |
| Drift | Data drift, concept drift | Retrieval drift, prompt drift, model version drift |
| Cost driver | Training compute | Inference tokens |
| Evaluation | Offline metrics on holdout set | Offline RAGAS + online sampled traffic |

## Four golden signals for LLM apps

| Signal | What to measure | Day 4 evidence |
| :--- | :--- | :--- |
| **Latency** | p50/p95 total latency, TTFT, ITL | p50 2,679.9 ms; p95 2,744.3 ms |
| **Traffic** | QPS, requests per model, requests per user | 3 calls, single model `openai/gpt-oss-20b` |
| **Errors** | 429 rate limits, timeouts, guardrail blocks, empty retrievals | 0 errors in 3 calls |
| **Saturation** | Token budget usage, rate-limit headroom, vector store latency | 449 avg tokens/call; Groq free tier 100 RPD |

## TTFT vs ITL

| Metric | Definition | Why it matters |
| :--- | :--- | :--- |
| **TTFT** | Time to first token | Users perceive this as responsiveness |
| **ITL** | Inter-token latency | Users perceive this as generation speed |

Streaming improves perceived latency even when total latency is unchanged.

## Cost model

| Component | Formula |
| :--- | :--- |
| Generation cost | `prompt_tokens × input_price + completion_tokens × output_price` |
| Retrieval cost | embedding calls + vector store queries |
| Levers | fewer chunks (`k`), smaller prompt, caching, cheaper model for routing |
| Tracking | cost per request, cost per user per day, in the dashboard |

## Connection to Day 3

On Day 3, a RAGAS run failed silently — the scores were zero because the judge
LLM calls failed, not because the RAG was bad. Without structured logging there
was no way to see this until the run finished. Day 4 adds the logging that would
have caught it in real time: a 429 rate counter and an error log would have shown
the quota exhaustion at 50% completion.

## Day 4 build sequence

| Time | Task | Commit |
| :--- | :--- | :--- |
| 11:00–12:15 | Structured logging in `Day1/rag.py` + 3 log lines | `c5afc9a` |
| 12:15–12:45 | `log_analyzer.py` — percentiles, tokens, slowest calls | — |
| 12:45–13:30 | `dashboard.py` — Streamlit dashboard | `ba684d7` |
| 15:30–16:30 | This file | — |
| 16:30–17:30 | `interviewQA.md` | — |
| 17:30–18:30 | `README.md` | — |
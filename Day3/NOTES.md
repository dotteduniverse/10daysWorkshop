# Day 3 — Evaluation Engineering (RAGAS + LLM-as-Judge)

## What was built
- `Day3/golden_dataset.json` — 20 Q&A pairs, 2 per document, with `reference_answer`
- `Day3/evaluate.py` — runs `/ask` on all 20, captures `answer`, `citations`, `retrieved_contexts`, `latency_ms`
- `Day3/ragas_eval.py` — RAGAS evaluation with Faithfulness, Answer Relevancy, Context Recall, Context Precision

## RAGAS run result (failed — documented)
**Scores:** faithfulness 0.0, answer_relevancy nan, context_recall 0.0, context_precision 0.0

**Root causes (4):**
1. `AttributeError: 'SentenceTransformer' object has no attribute 'embed_query'` —
   RAGAS's `LangchainEmbeddingsWrapper` expects a LangChain `Embeddings` object.
   Fix: wrap with `HuggingFaceEmbeddings` from `langchain_community`.
2. `BadRequestError: 'n' : number must be at most 1` — Answer Relevancy requests
   n=3 generations; Groq API allows n=1. Fix: `AnswerRelevancy(strictness=1)`.
3. `RateLimitError: RPD limit 100` — Groq free tier for `gpt-oss-20b` is **100
   requests/day**, not 1,000. Quota exhausted at ~50% completion.
4. `TimeoutError` on 8 jobs — retries after rate limit.

**Architect takeaway:**
Evaluation is not a script — it is an infrastructure concern. Size the judge
LLM before running: 20 samples × 4 metrics × ~5 internal calls = ~400 requests.
A 100 RPD free tier cannot complete this. Production evaluation needs a paid
tier, a self-hosted judge, or a reduced metric set.

## RAGAS metrics — what each measures
| Metric | What it measures | Needs reference? |
| :--- | :--- | :--- |
| **Faithfulness** | Does the answer follow from the retrieved context? | No |
| **Answer Relevancy** | Does the answer address the question? | No |
| **Context Recall** | Did retrieval find the chunks needed to answer? | Yes — `reference_answer` |
| **Context Precision** | Are the retrieved chunks relevant and well-ranked? | Yes — `reference_answer` |

## Diagnosing low scores
| Symptom | Likely cause | Fix |
| :--- | :--- | :--- |
| Low faithfulness | Prompt lets model drift; context noisy | Tighten prompt, add abstention, improve retrieval |
| Low answer relevancy | Answer off-topic; question ambiguous | Prompt tuning; check generation |
| Low context recall | Retrieval missed needed chunks | Embedding model, chunk size, top-k, hybrid search |
| Low context precision | Noisy chunks ranked high | Reranking, better chunking, metadata filters |

## Validation of an LLM judge
- Correlate LLM judge scores with human scores on a sample.
- If correlation < 0.7, revise the rubric or the judge model.
- Judge model should be stronger than the model under evaluation.

## Day 3 build sequence
| Time | Task | Commit |
| :--- | :--- | :--- |
| 11:10–12:10 | `golden_dataset.json` (20 entries) | a53a7f1 |
| 12:10–13:10 | `evaluate.py` + 20 outputs | 8859cf0 |
| 13:10–14:00 | RAGAS run (failed — documented) | — |
| 16:00–17:00 | This file | — |
| 17:00–18:00 | `interviewQA.md` | — |

## RAGAS Run Failure — Root Cause Analysis (Corrected)

**Run result:** `faithfulness: 0.0`, `answer_relevancy: nan`, `context_recall: 0.0`, `context_precision: 0.0`

### Root Cause 1 — Embedding wrapper mismatch
**Error:** `AttributeError: 'SentenceTransformer' object has no attribute 'embed_query'`

RAGAS v0.4 deprecated `LangchainEmbeddingsWrapper` and expects a native embedding provider.
The wrapper calls `embed_query()` / `embed_documents()` on the wrapped object, but a raw
`SentenceTransformer` only has `.encode()`. [citation:11]

**Fix:** Use RAGAS's native `HuggingFaceEmbeddings` provider, or wrap with
`langchain_community.embeddings.HuggingFaceEmbeddings` which implements the expected interface.

### Root Cause 2 — Groq rejects n>1 sampling
**Error:** `BadRequestError: 'n' : number must be at most 1`

`AnswerRelevancy` internally requests multiple generations per call (default n=3) for
self-consistency. Groq's API only allows n=1. This is a documented RAGAS+Groq incompatibility. [citation:5][citation:12]

**Fix:** `AnswerRelevancy(strictness=1)` forces a single generation per call. [citation:10][citation:12]

### Root Cause 3 — Groq free tier is 100 requests/day, not 1,000
**Error:** `RateLimitError: RPD limit 100, Used 100`

Groq's free plan for `openai/gpt-oss-20b` allows **100 requests/day** (10 requests/minute),
changed from 1,000 on 2026-12-14. [citation:6][citation:13]

**Math:** 20 samples × 2 metrics × ~5 internal LLM calls = ~200 requests minimum.
The quota was exhausted at ~50% completion. `faithfulness` and `answer_relevancy`
returned 0.0 / nan because the judge LLM calls failed, not because the RAG system failed.

### Root Cause 4 — Timeouts from retry storms
**Error:** `TimeoutError` on 8 jobs

Rate-limit retries compounded latency. RAGAS fires evaluation jobs concurrently;
Groq's 10 RPM limit caused cascading 429s and timeouts.

## What the scores actually mean

**The scores are invalid — they measure quota exhaustion, not RAG quality.**

| Score | What it would mean if valid | Why it is invalid here |
| :--- | :--- | :--- |
| `faithfulness: 0.0` | Every claim unsupported by context | Judge LLM never ran — quota exhausted |
| `answer_relevancy: nan` | No usable LLM output | n=3 rejection + rate limit [citation:3] |
| `context_recall: 0.0` | Needed chunks never retrieved | Judge LLM never ran |
| `context_precision: 0.0` | Relevant chunks ranked below junk | Judge LLM never ran |

## Corrected evaluation sizing

For a 20-sample golden set with 4 metrics, budget:
- **~400–600 LLM requests** (faithfulness decomposes claims; context precision judges
  each retrieved chunk individually) [citation:2]
- **Groq free tier (100 RPD) cannot complete this.** Requires:
  - Paid Groq tier, or
  - OpenAI `gpt-4o-mini` (~$0.50 for full run), or
  - Self-hosted judge model, or
  - Reduced metric set: `faithfulness` + `answer_relevancy` only, on 10 samples

## Interview takeaway

> "My RAGAS run failed for four reasons: an embedding wrapper incompatibility,
> Groq's n=1 API limit, a 100 RPD free-tier cap, and retry timeouts. The scores
> were zero not because the RAG was bad but because the judge never ran. The
> architect lesson: **evaluation is an infrastructure concern**. You must size
> the judge LLM before running — 20 samples × 4 metrics × ~5 calls = ~400
> requests minimum. A free tier cannot complete this."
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
## Day 3 — RAGAS evaluation (failed run — documented learning)

**Result:** faithfulness 0.0, answer_relevancy nan, context_recall 0.0, context_precision 0.0
**Root causes (4):**
1. `SentenceTransformer` has no `embed_query` — RAGAS expects a LangChain Embeddings wrapper
2. Groq `n>1` incompatibility — Answer Relevancy requests n=3, Groq allows n=1
3. Groq free tier RPD = 100 (not 1,000) — quota exhausted at ~50% completion
4. Timeout on 8 jobs due to rate-limit retries

**Architect takeaway:** Evaluation is not a script — it is an infrastructure concern.
Judge LLM rate limits must be sized before you run: 20 samples × 2 metrics × ~5 internal
calls = ~200 requests minimum. A 100 RPD free tier cannot complete this.
Production evaluation needs a paid tier or a self-hosted judge model.
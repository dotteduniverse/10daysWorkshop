# Day 3 — Interview QA (Evaluation Engineering)

## Q1. Explain the RAGAS evaluation framework.

**Spoken answer (60 seconds):**
"RAGAS evaluates RAG systems on four metrics. **Faithfulness** — does the answer follow from the retrieved context. **Answer Relevancy** — does the answer address the question. **Context Recall** — did retrieval find the chunks needed to answer. **Context Precision** — are the retrieved chunks relevant and well-ranked.

Faithfulness and Answer Relevancy are reference-free — you do not need ground truth. Context Recall and Context Precision require a reference answer.

The diagnostic value: low faithfulness means generation or prompt problem. Low context recall means retrieval problem — embedding model, chunk size, top-k. That distinction is the first diagnostic step."

## Q2. What does low faithfulness mean?

**Spoken answer (45 seconds):**
"The answer does not follow from the retrieved context — the model hallucinated or misread. Three fixes: tighten the prompt to require grounding, add abstention ('I don't know' when context is insufficient), or improve retrieval so the supporting chunk is actually in context. Measure again after each change."

## Q3. What does low context recall mean?

**Spoken answer (45 seconds):**
"Retrieval missed the chunks needed to answer. The fix is in the retrieval stage: embedding model quality, chunk size and overlap, top-k, hybrid search, reranking. This is why you measure retrieval separately from generation — low recall is not a prompt problem."

## Q4. How do you validate an LLM judge?

**Spoken answer (45 seconds):**
"Correlate the LLM judge scores with human scores on a sample. If correlation is below 0.7, the rubric or the judge model is not reliable. The judge model should be stronger than the model under evaluation. And you need to check for position bias and verbosity bias in the judge."

## Q5. Why did your RAGAS run fail?

**Spoken answer (60 seconds):**
"Four reasons. First, RAGAS's embeddings wrapper expects a LangChain Embeddings object — I passed a raw SentenceTransformer, which has no `embed_query`. Second, Answer Relevancy requests n=3 generations, Groq allows n=1. Third, Groq free tier is 100 requests/day — I burned the quota at 50% completion. Fourth, timeouts from rate-limit retries.

The architect takeaway: evaluation is an infrastructure concern. You size the judge LLM before running — 20 samples × 4 metrics × ~5 internal calls = ~400 requests. A free tier cannot complete this. Production evaluation needs a paid tier or a self-hosted judge."

## Q6. What is the difference between offline evaluation and production monitoring?

**Spoken answer (45 seconds):**
"Offline evaluation runs a golden dataset through the system on every change — chunking, embedding, prompt, reranker. Production monitoring samples live traffic and watches for drift. Offline catches regressions before deployment; production catches distribution shift after deployment. Both are needed."

## Q7. What metrics would you track in production for a RAG system?

**Spoken answer (45 seconds):**
"Four golden signals adapted for LLM apps: latency (p95, TTFT), traffic (QPS), errors (rate, type), saturation (token budget, rate limits). Plus RAG-specific: faithfulness sampled on live traffic, retrieval score distribution, citation rate, abstention rate, cost per request."

## Q8. How do you build a golden dataset?

**Spoken answer (45 seconds):**
"20–30 question-answer pairs with expected supporting chunk IDs. Start with real user questions. Add edge cases: multi-hop, negation, out-of-scope questions that should return 'I don't know'. Reference answers are written by a human after reading the source document — not LLM-generated."

## Rapid-fire
| Question | One-line answer |
| :--- | :--- |
| Reference-free metrics? | Faithfulness, Answer Relevancy |
| Metrics needing ground truth? | Context Recall, Context Precision |
| What is abstention? | Say "I don't know" when context is insufficient |
| Why validate an LLM judge? | Judge bias and correlation with human scores |
| Offline vs production eval? | Regression testing vs drift detection |
| Why measure retrieval separately? | Low recall is a retrieval fix, not a prompt fix |
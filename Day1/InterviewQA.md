# Day 1 — Interview QA (RAG Foundation + Architecture Framing)

---

## Q1. Why RAG instead of fine-tuning?

**Spoken answer (60–90 seconds):**

"RAG and fine-tuning solve different problems. RAG is for **knowledge** — it grounds the model in current, access-controlled data without retraining. Fine-tuning is for **behavior** — tone, format, domain jargon, and output structure.

I choose RAG when the facts change frequently, when citations and auditability are required, or when data access must be enforced per user. I choose fine-tuning when the model needs to consistently follow a format or use specialized terminology that prompting alone cannot achieve.

The trade-off: RAG adds retrieval latency and depends on retrieval quality; fine-tuning adds training cost and is poor at injecting frequently changing facts. In regulated industries, RAG wins because citations and permission filtering are non-negotiable."

**Follow-up: "Can you use both?"**
Yes — fine-tune for format and tone, then ground with RAG for facts. They are complementary, not competing.

**Red flag:** saying "RAG is cheaper" without qualifying volume; claiming fine-tuning "knows" new facts.

---

## Q2. What are the layers of an enterprise LLM platform?

**Spoken answer (60 seconds):**

"Five layers. **Data** — ingestion, chunking, metadata, permissions, lineage. **Knowledge** — embeddings, vector store, hybrid retrieval, reranking. **Model** — selection, hosting, fine-tuning, guardrails. **Orchestration** — prompts, agents, tool calls, state, evaluation. **Experience** — API, UI, observability, feedback loops, cost controls.

The key architectural point is that each layer has its own failure modes and its own metrics. A retrieval failure looks different from a generation failure, and you debug them in different places."

**Follow-up: "Which layer do most teams get wrong?"**
Data and Knowledge. They invest in the model and skip chunking strategy, metadata design, and permission filtering — then wonder why answers are wrong.

---

## Q3. Design an internal assistant over 50,000 policy documents. Walk me through the architecture.

**Spoken answer (2–3 minutes):**

"Before designing, I clarify four things: who the users are and their access levels, the freshness SLA for document updates, the latency target, and whether the data is regulated.

**Ingestion:** connect to sources — SharePoint, Confluence, file shares — parse PDFs, tables, and slides with format-aware parsers, chunk with metadata attached: source, section, and the document's ACL. Embed into a vector store alongside a keyword index for hybrid retrieval.

**Retrieval:** hybrid search to get candidates, a reranker to improve precision, then a permission filter applied before the LLM ever sees a chunk. Access control is enforced at retrieval, not in the prompt. Top-k chunks with scores go to generation.

**Generation:** grounded prompt that requires citations and says 'I don't know' when context is insufficient, with input and output guardrails.

**Platform:** API gateway with auth, observability on latency, tokens and cost, an evaluation harness using RAGAS, and a feedback loop.

**Trade-offs:** freshness versus cost, reranking latency versus precision, on-prem versus cloud for data residency. **Measurement:** faithfulness, context recall, p95 latency, cost per request."

**What a strong answer must hit:**
- Permission filtering at retrieval time, before generation — not by asking the model to ignore documents.
- Hybrid retrieval because pure vector search misses exact identifiers, codes, and rare terms.
- Citations come from retrieved metadata, not from the model's claims.
- Abstention ("I don't know") is designed behavior.
- Evaluation is a platform capability, not an afterthought.

---

## Q4. What is a citation in RAG, and why does it matter?

**Spoken answer:**

"A citation is the link between a claim in the answer and the retrieved chunk that supports it. It comes from **retrieved metadata** — source file, chunk ID, score — not from what the model claims.

It matters for three reasons: **trust** — users can verify the answer; **auditability** — regulators can trace how a decision was reached; and **debugging** — when an answer is wrong, citations tell you whether retrieval failed or generation failed."

**Follow-up: "What if the model cites a source that doesn't support the claim?"**
That is a faithfulness failure. Measure it with RAGAS faithfulness; if low, tighten the prompt, add a verification step, or improve retrieval so the supporting chunk is actually in context.

---

## Q5. What is the difference between distance and similarity in a vector store?

**Spoken answer:**

"Distance and similarity are inverses. Similarity is high when vectors are close; distance is low when vectors are close. Different vector stores report one or the other — Chroma returns distance, cosine similarity returns similarity.

The practical implication: when you sort results, **lower distance is better, higher similarity is better**. Misreading this is a common bug. In my Day 1 code, the hashing embedder normalizes vectors and uses dot product, which equals cosine similarity for unit vectors — so higher score is better. I documented that explicitly so no one misreads the score."

---

## Q6. Why did you use hashing embeddings instead of a real embedding model?

**Spoken answer:**

"Deliberate prototype trade-off. Hashing embeddings prove the pipeline end-to-end with zero external embedding API and zero model download — which mattered because my environment had Python 3.15 and ChromaDB/Pydantic conflicts that consumed hours.

What breaks: no semantic understanding. 'Refund' and 'reimbursement' will not match. So retrieval quality is poor for paraphrase and synonym queries. That is acceptable for Day 1 because the goal was a working endpoint with citations, not retrieval quality.

On Day 2, I replace this with a real embedding model and measure the retrieval quality difference with an evaluation set. The lesson: isolate the concept from the infrastructure on Day 1, then improve the component with data."

**Follow-up: "What embedding model would you use in production?"**
`text-embedding-3-small` for cost/quality balance, or a local MiniLM for air-gapped. The choice depends on data residency and volume; measure with context recall before committing.

---

## Q7. What happens on the second request to your `/ask` endpoint? Is ingestion re-run?

**Spoken answer:**

"No. Ingestion runs once per process, lazily on the first request. `get_index()` returns the cached in-memory chunks on subsequent requests. That is why the second request is much faster.

The trade-off: restart the server and ingestion re-runs. On Day 4 I add persistence so restarts do not re-embed. For Day 1, in-memory is acceptable because the corpus is 10 documents and ingestion takes seconds."

---

## Q8. How would you measure whether this RAG system is working?

**Spoken answer:**

"Four metrics. **Faithfulness** — does the answer follow from the retrieved context. **Context recall** — did retrieval find the chunks needed to answer. **Answer relevance** — does the answer address the question. **Latency and cost** — p95 latency and cost per request.

Faithfulness low means generation or prompt problem. Context recall low means retrieval problem — embedding model, chunk size, top-k. That distinction is the first diagnostic step."

**Follow-up: "How do you build the evaluation set?"**
20–30 question-answer pairs with the expected supporting chunk IDs. Start with real user questions; add edge cases — multi-hop, negation, out-of-scope questions that should return 'I don't know'.

---

## Q9. What is the difference between RAG and a fine-tuned model for a policy assistant?

**Spoken answer:**

"RAG retrieves the relevant policy clauses at query time and grounds the answer in them. Fine-tuning bakes knowledge into weights — which is bad for policy documents because policies change and fine-tuning cannot cite sources.

RAG also enforces access control at retrieval: a user only retrieves chunks they are allowed to see. Fine-tuning cannot do that — once knowledge is in the weights, everyone with model access has it.

For a policy assistant in a regulated industry, RAG is the only defensible choice unless the policy set is small, static, and public."

---

## Q10. What would you change in your Day 1 implementation for production?

**Spoken answer:**

"Five things. **Real embeddings** instead of hashing — semantic retrieval. **Hybrid search + reranking** — precision on exact terms and codes. **Persistence** — avoid re-ingestion on restart. **Observability** — structured logs of prompt, response, latency, tokens, model version. **Permission filtering** — enforce ACL at retrieval time.

I would not change the architecture — the pipeline is correct. I would replace the prototype components with production ones, one at a time, measuring retrieval quality after each change."

---

## Rapid-fire

| Question | One-line answer |
| :--- | :--- |
| What is chunk overlap for? | Preserve sentences split across chunk boundaries so either side retrieves the full thought. |
| Why `temperature=0`? | Deterministic output — required for reproducibility and evaluation. |
| What is abstention? | Designed behavior: say "I don't know" when context is insufficient, rather than hallucinate. |
| What is hybrid search? | Vector + keyword retrieval combined — catches semantic matches and exact identifiers. |
| What is reranking? | A second-stage model that scores top-k candidates for precision before generation. |
| Why permission filter before generation? | The model must never see chunks the user is not allowed to access. |
| What is p95 latency? | The latency below which 95% of requests fall — the number users actually feel. |
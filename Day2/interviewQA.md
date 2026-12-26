# Day 2 — Interview QA (Production RAG: Retrieval Quality)

---

## Q1. Answers are fluent but sometimes wrong. How do you diagnose retrieval vs generation failure?

**Spoken answer (90 seconds):**

"I diagnose in a fixed order. First, inspect the retrieved chunks — did the correct chunk appear in top-k? If no, it is a retrieval failure: embedding model, chunking, hybrid search, or reranking. If the correct chunk was retrieved but the answer is still wrong, it is a generation failure: prompt, context length, model choice, or guardrails.

Second, check citations. The answer cites `[n]` markers that map to retrieved metadata. If the answer cites a chunk that does not support the claim, that is a faithfulness failure — measured by RAGAS on Day 3.

Third, check metadata filters — was the right document excluded by an ACL or version filter before similarity ranking?

I have a worked example from my own build. Query: 'How long do I have to request a refund?' Vector-only returned `01_refund_policy.txt` at rank 1 — correct. Hybrid RRF flipped top-1 to `05_returns_faq.txt` because BM25 over-weighted the word 'return'. The cross-encoder reranker put `01_refund_policy.txt` back at rank 1. That is a retrieval-stage failure, diagnosed by inspecting the retrieved chunks before the model ever generated an answer."

**Strong answer covers:** ingestion, embeddings, hybrid retrieval, reranking, citations, permission filtering.

---

## Q2. When does pure vector search fail?

**Spoken answer (60 seconds):**

"Four cases. **Exact identifiers** — SKU-4821-A, error code E-1042, clause 4.2.1. Vectors encode meaning, not exact strings. **Rare terms and proper nouns** the embedding model saw rarely during training. **Negation and constraints** — 'policies except those from 2023' blurs in vector space. **Version and date filtering** — an older guide can be semantically identical to the latest one.

On my 10-doc corpus, bge-small alone got 5 of 6 queries top-1 correct. The exact-ID query `REF-2024-0042` was retrieved by all three stages — vector, hybrid, and rerank — because the identifier appears verbatim in the doc and the corpus is too small. On a 50K-doc corpus with many codes, the BM25 path would carry the query and vector-only would degrade."

---

## Q3. How do you enforce document-level access control at query time?

**Spoken answer (60 seconds):**

"Enforce ACL at retrieval, before the LLM sees any chunk. Three steps: attach `acl` metadata — user groups, classification — to every chunk at ingestion. At query time, apply a metadata filter to restrict candidates to chunks the requesting user is allowed to see. Only the filtered top-k goes into the prompt.

This is not a prompt instruction. If the user is not allowed to see a chunk, the model never receives it. Asking the model to 'ignore' documents is not access control — it is a suggestion.

In my Day 1/2 code this is not yet implemented. It is a Day 3 build item: add an `acl` field to chunk metadata and a `user_groups` filter in `retrieve()`."

---

## Q4. What is RRF and why use it instead of score averaging?

**Spoken answer (45 seconds):**

"Reciprocal Rank Fusion: `score(d) = Σ 1 / (rank_i(d) + k)`, with k=60. It fuses rank positions only, not raw scores.

Why not average scores: BM25 scores are unbounded, vector cosine scores are 0–1. Averaging them requires normalization, and normalization is corpus-dependent and fragile. RRF ignores magnitudes — it only cares that a document was ranked 1st or 5th by each retriever. That makes it robust across retrievers with incompatible score scales.

Azure AI Search uses RRF for hybrid search. AWS Bedrock Knowledge Bases use hybrid search by default for fully managed KBs."

---

## Q5. What is reranking and what are its limits?

**Spoken answer (60 seconds):**

"A cross-encoder reads the query and each candidate chunk together and produces a relevance score. It is a second-stage precision tool — it reorders the candidate set the first stage retrieved.

Two limits. First, it cannot recover a document that was never retrieved — if the correct chunk is not in the candidate pool, reranking cannot help. That is why first-stage recall matters. Second, it adds latency. On my CPU environment, 10 candidates took ~200–215ms per query. In production that is at the top of a 100–400ms budget, so you offload to a managed reranker or a GPU.

On my corpus, reranking changed top-1 for one query — the refund query where hybrid had flipped to the FAQ. On the other five, nothing changed because the first stage already had the right chunk at rank 1."

---

## Q6. How do chunking strategies differ for PDFs, tables, and slides?

**Spoken answer (45 seconds):**

"Policies and plain text: recursive splitter, 800 tokens, 120 overlap — preserves sentence boundaries, overlap protects split thoughts. PDFs with tables: parse tables separately, repeat the header row per chunk — a table split across chunks loses column context. Slides: one chunk per slide, slide title as metadata — slides are already atomic. Long technical docs: section-aware splitting by heading hierarchy — retrieval should return a coherent section, not a mid-sentence fragment.

My corpus is 10 plain-text policy docs at 800 tokens → 14 chunks. No tables or slides, so those strategies are untested — noted as a Day 3 gap."

---

## Q7. What is the difference between a retrieval failure and a faithfulness failure?

**Spoken answer (30 seconds):**

"Retrieval failure: the correct chunk was not in top-k — the model never saw the evidence. Faithfulness failure: the correct chunk was retrieved, but the answer does not follow from it — the model hallucinated or misread. You diagnose retrieval failure by inspecting retrieved chunks. You diagnose faithfulness failure with RAGAS faithfulness on Day 3. They are different metrics and different fixes."

---

## Q8. How would you measure whether hybrid search actually improved retrieval?

**Spoken answer (45 seconds):**

"Build a golden set — question plus expected supporting chunk ID — then measure top-k recall and precision for vector-only, hybrid, and hybrid+rerank on the same queries. Report latency alongside precision. On my 10-doc corpus: vector 5/6 top-1, hybrid 5/6 (one regression, one swap), hybrid+rerank 6/6 — with ~210ms latency cost. That is the measurement, and it is honest about the small-corpus limitation."

---

## Rapid-fire

| Question | One-line answer |
| :--- | :--- |
| Why k=60 in RRF? | Empirically optimal default; smooths rank contributions |
| Why cross-encoder instead of bi-encoder for rerank? | Cross-encoder reads query+chunk together — higher precision, slower |
| What is top-k recall? | Fraction of queries where the correct chunk appears in top-k |
| Why does reranking cost latency? | It runs a forward pass per (query, chunk) pair — O(candidates) |
| What is a candidate pool? | The top-N retrieved chunks passed to the reranker |
| How many candidates for rerank? | 5–10× final top-k; 10–50 typical on small corpora |
| What is semantic ranker? | Azure AI Search's built-in reranker, scores 0–4 |
| Why permission filter before ranking? | The model must never see chunks the user cannot access |
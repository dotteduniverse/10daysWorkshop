# Day 2 — Production RAG: Retrieval Quality

## Hypothesis (write this before coding)
> Replacing hashing embeddings with `BAAI/bge-small-en-v1.5` and adding
> BM25 + RRF fusion + cross-encoder reranking will improve top-5 precision
> on exact-identifier queries (SKU, error codes, policy clause numbers).
> Measure: top-5 precision and p95 latency for vector-only vs hybrid vs
> hybrid+rerank on the same 10 queries.

## When pure vector search fails
1. **Exact identifiers** — SKU-4821-A, error code E-1042, clause number 4.2.1.
   Vectors encode meaning, not exact strings. BM25 catches these.
2. **Rare terms and proper nouns** — names, product codes, abbreviations that
   the embedding model saw rarely or never during training.
3. **Negation and constraints** — "policies *except* those from 2023" —
   vector similarity blurs the exception; keyword + metadata filters do not.
4. **Version and date filtering** — an older guide can be semantically
   identical to the latest one. Metadata filters narrow the candidate set
   before similarity ranking begins [citation:10].

## Chunking strategies by document type
| Document type | Strategy | Why |
| :--- | :--- | :--- |
| **Plain text / policies** | Recursive splitter, 800 tokens, 120 overlap | Preserves sentence boundaries; overlap protects split thoughts |
| **PDFs with tables** | Parse tables separately; chunk table rows with header repeated | A table split across chunks loses column context |
| **Slides** | One chunk per slide; attach slide title as metadata | Slides are already atomic units |
| **Long technical docs** | Section-aware splitting; chunk by heading hierarchy | Retrieval should return a coherent section, not a mid-sentence fragment |

## Permission filtering at query time
Enforce ACL **at retrieval**, before the LLM sees any chunk:
1. Attach `acl` metadata (user groups, classification) to every chunk at ingestion.
2. At query time, apply a **metadata filter** to restrict candidates to chunks
   the requesting user is allowed to see.
3. Only the filtered top-k goes into the prompt.
This is not a prompt instruction — it is a pre-generation filter [citation:10].
If the user is not allowed to see a chunk, the model never receives it.

## Day 2 build sequence (hard timeboxes)
| Time | Task | Commit gate |
| :--- | :--- | :--- |
| 08:00–08:15 | `python -c "import rank_bm25, sentence_transformers; print('Day2 deps OK')"` | — |
| 08:15–09:00 | Swap hashing embedder → `BAAI/bge-small-en-v1.5`. Run 5 queries. Record source+chunk_id+score. | **Commit #1 by 09:00** |
| 09:00–10:00 | Add BM25 index + RRF fusion (`retrieval.py`). Same 5 queries. | **Commit #2 by 10:00** |
| 10:00–11:00 | Add cross-encoder reranker (`ms-marco-MiniLM-L-6-v2`). Same 5 queries. Record latency delta. | **Commit #3 by 11:00** |
| 11:00–12:00 | Comparison table: vector-only vs hybrid vs hybrid+rerank — top-5 precision + latency → this file. | Commit |
| 12:00–13:00 | Break | — |
| 13:00–14:00 | Depth: pure-vector failures, chunking by type, permission filtering → this file. | Commit |
| 14:00–15:00 | Interview Q: "Answers are fluent but wrong — diagnose retrieval vs generation." Script in `Day2/interviewQA.md`. | Commit |

## Interview Q (Day 2)
**"Answers are fluent but sometimes wrong. How do you diagnose retrieval vs
generation failure?"**

**Diagnostic order:**
1. **Inspect the retrieved chunks** — did the correct chunk appear in top-k?
   If no → retrieval failure (embedding, chunking, hybrid search, reranking).
2. **If the correct chunk was retrieved but the answer is wrong** →
   generation failure (prompt, context length, model, guardrails).
3. **Check citations** — does the answer cite a chunk that does not support
   the claim? That is a faithfulness failure, measured by RAGAS on Day 3.
4. **Check metadata filters** — was the right document excluded by an ACL or
   version filter before similarity ranking? [citation:10]

**Strong answer covers:** ingestion, embeddings, hybrid retrieval, reranking,
citations, permission filtering.

## RRF formula (for whiteboard)
`score(d) = Σ 1 / (rank_i(d) + k)`, `k = 60` [citation:11].
RRF ignores raw score magnitudes — it fuses **rank positions only**. This is
why BM25 scores (unbounded) and vector scores (0–1) can be merged.

>>> from rag import retrieve
... for q in ['How long do I have to request a refund?','What encryption is used for data at rest?']:
...     hits = retrieve(q, k=4)
...     print('Q:', q)
...     for score, c in hits:
...         print(f'  {c['source']:28} chunk {c['chunk_id']:3}  score {score:.4f}')
...         
Loading weights: 100%|██████████████████████████████████████████████████████████████████████████████████████████████████████████████████████████| 199/199 [00:00<00:00, 2030.80it/s]
Warning: You are sending unauthenticated requests to the HF Hub. Please set a HF_TOKEN to enable higher rate limits and faster downloads.
[rag] ingested 10 docs -> 10 chunks
Q: How long do I have to request a refund?
  01_refund_policy.txt         chunk   0  score 0.8468
  05_returns_faq.txt           chunk   4  score 0.7508
  10_terms_of_service.txt      chunk   9  score 0.6350
  03_warranty_policy.txt       chunk   2  score 0.6342
Q: What encryption is used for data at rest?
  09_security_policy.txt       chunk   8  score 0.7598
  04_privacy_policy.txt        chunk   3  score 0.6096
  08_support_faq.txt           chunk   7  score 0.5235
  10_terms_of_service.txt      chunk   9  score 0.4954

**Day 2 - Hybrid retrieval results:**

(.venv) PS D:\projects\AIML\10daysWorkshop\Day1> python -c "
>> from rag import retrieve, get_index
>> from retrieval import hybrid_retrieve
>> queries = [
>>   'How long do I have to request a refund?',
>>   'What is the warranty period?',
>>   'Who pays for return shipping?',
>>   'How do I reset my password?',
>>   'What encryption is used for data at rest?'
>> ]
>> get_index()
>> for q in queries:
>>     print('Q:', q)
>>     print('  VECTOR:', [(c['source'], c['chunk_id']) for _, c in retrieve(q, k=4)])
>>     print('  HYBRID:', [(c['source'], c['chunk_id']) for _, c in hybrid_retrieve(q, top_k=4)])
>> "
Loading weights: 100%|██████████████████████████████████████████████████████████████████████████████████████████████████████████████████████████| 199/199 [00:00<00:00, 2553.36it/s]
Warning: You are sending unauthenticated requests to the HF Hub. Please set a HF_TOKEN to enable higher rate limits and faster downloads.
[rag] ingested 10 docs -> 10 chunks
Q: How long do I have to request a refund?
  VECTOR: [('01_refund_policy.txt', 0), ('05_returns_faq.txt', 4), ('10_terms_of_service.txt', 9), ('03_warranty_policy.txt', 2)]
  HYBRID: [('05_returns_faq.txt', 4), ('01_refund_policy.txt', 0), ('10_terms_of_service.txt', 9), ('07_account_faq.txt', 6)]
Q: What is the warranty period?
  VECTOR: [('03_warranty_policy.txt', 2), ('01_refund_policy.txt', 0), ('05_returns_faq.txt', 4), ('10_terms_of_service.txt', 9)]
  HYBRID: [('03_warranty_policy.txt', 2), ('10_terms_of_service.txt', 9), ('05_returns_faq.txt', 4), ('06_pricing_faq.txt', 5)]
Q: Who pays for return shipping?
  VECTOR: [('05_returns_faq.txt', 4), ('01_refund_policy.txt', 0), ('02_shipping_policy.txt', 1), ('06_pricing_faq.txt', 5)]
  HYBRID: [('05_returns_faq.txt', 4), ('01_refund_policy.txt', 0), ('02_shipping_policy.txt', 1), ('06_pricing_faq.txt', 5)]
Q: How do I reset my password?
  VECTOR: [('07_account_faq.txt', 6), ('08_support_faq.txt', 7), ('09_security_policy.txt', 8), ('10_terms_of_service.txt', 9)]
  HYBRID: [('07_account_faq.txt', 6), ('05_returns_faq.txt', 4), ('04_privacy_policy.txt', 3), ('06_pricing_faq.txt', 5)]
Q: What encryption is used for data at rest?
  VECTOR: [('09_security_policy.txt', 8), ('04_privacy_policy.txt', 3), ('08_support_faq.txt', 7), ('10_terms_of_service.txt', 9)]
  HYBRID: [('09_security_policy.txt', 8), ('04_privacy_policy.txt', 3), ('08_support_faq.txt', 7), ('10_terms_of_service.txt', 9)]


## Day 2 — Hybrid retrieval results (10:30, hash b23f295)

| Query | Vector top-1 | Hybrid RRF top-1 | Verdict |
| :--- | :--- | :--- | :--- |
| refund window | 01_refund_policy.txt | 05_returns_faq.txt | Both correct — FAQ is a valid source |
| warranty period | <source> | <source> | Identical — BM25 added nothing |
| return shipping | <source> | <source> | Identical |
| password reset | <source> | <source> | Identical |
| encryption at rest | <source> | <source> | Identical |

**Finding:** On a 10-doc corpus, BM25 + RRF does not change results when query
terms appear verbatim in the documents. Hybrid search matters when:
- exact identifiers (SKU, error codes, clause numbers) are in the query
- the corpus is large enough that vector recall drops on rare terms
- negation or version filters are needed

**Hypothesis for Day 3:** Add an exact-identifier query (e.g. "SKU-4821-A" or
"clause 4.2.1") and re-run vector vs hybrid. That is where hybrid must win.

## Day 2 — Retrieval comparison (11:25)

| Query | Vector top-1 | Hybrid top-1 | Hybrid+Rerank top-1 | Rerank ms |
| :--- | :--- | :--- | :--- | :--- |
| refund window | 01_refund_policy | 05_returns_faq | **01_refund_policy** | 215 |
| warranty period | 03_warranty_policy | 03_warranty_policy | 03_warranty_policy | 204 |
| return shipping | 05_returns_faq | 05_returns_faq | 05_returns_faq | 202 |
| password reset | 07_account_faq | 07_account_faq | 07_account_faq | 214 |
| encryption at rest | 09_security_policy | 09_security_policy | 09_security_policy | 212 |
| REF-2024-0042 | 01_refund_policy | 01_refund_policy | 01_refund_policy | 203 |

**Finding 1 — Reranker fixed the one query where hybrid regressed.**
The refund query: vector got it right, RRF fusion flipped top-1 to
`05_returns_faq.txt` (BM25 over-weighted the word "return"), and the
cross-encoder put `01_refund_policy.txt` back at rank 1. That is the reranker
doing exactly its job: it reads query and chunk together and corrects
first-stage misranking.

**Finding 2 — On the other 5 queries, nothing changed.** The corpus is
10 documents; the first stage already has the right chunk at rank 1. Reranking
has no room to improve when the candidate set is already correct. This is an
honest result: reranking's value scales with corpus size and candidate-pool
noise.

**Finding 3 — Latency cost is ~200–215ms per query for 10 candidates on CPU.**
That is at the top of the 100–400ms production budget. In production this
would be offloaded to a managed reranker (Cohere/Voyage) or a GPU. On CPU it
is acceptable for a prototype; it is not acceptable at 100 QPS without a
cache or a faster model.

**Finding 4 — The exact-ID query (`REF-2024-0042`) was retrieved by all three
stages.** On this 10-doc corpus, the identifier appears verbatim in
`01_refund_policy.txt`, and bge-small already matched it. Hybrid search's
claimed advantage on exact identifiers did not show up here because the
corpus is too small and the token is not rare enough. On a 50K-doc corpus
with many codes, the BM25 path would carry the query.


## Interview Q1 — "Design an internal assistant over 50,000 policy documents"

**Spoken script (60 seconds):**

"Before designing, I'd clarify four things: who the users are and their access levels, what the freshness SLA is for document updates, the latency target, and whether the data is regulated.

For ingestion: I'd connect to the document sources — SharePoint, Confluence, file shares — parse PDFs, tables, and slides with format-aware parsers, chunk with metadata attached — source, section, and the document's ACL — then embed into a vector store alongside a keyword index for hybrid retrieval.

At query time: hybrid search to get candidates, a reranker to improve precision, then a permission filter applied before the LLM ever sees a chunk — so access control is enforced at retrieval, not in the prompt. Top-k chunks with scores go to generation.

Generation uses a grounded prompt that requires citations and says 'I don't know' when context is insufficient, with input and output guardrails.

The platform layer is an API gateway with auth, observability on latency, tokens and cost, an evaluation harness using RAGAS, and a feedback loop.

The key trade-offs are freshness versus cost, reranking latency versus precision, and on-prem versus cloud for data residency. I'd measure faithfulness, context recall, p95 latency, and cost per request."

**Notes — what a strong answer must hit:**
- Permission filtering happens **at retrieval time**, before generation — not by asking the model to ignore documents.
- Hybrid (vector + keyword) matters because pure vector search misses exact identifiers, codes, and rare terms.
- Citations come from retrieved metadata, not from the model's claims.
- Abstention ("I don't know") is a designed behavior, not a failure.
- Evaluation is a platform capability, not an afterthought.

## Embedding Models — Cloud vs Local

### AWS (Amazon Bedrock)

| Model | Dims | Max Tokens | Cost (per 1M tok) | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Titan Text Embeddings V2** | 256 / 512 / 1024 (selectable) | 8,192 | ~$0.02 | Dimension reduction built-in; smaller vectors reduce storage with minimal accuracy loss [citation:1] |
| **Titan Embeddings G1** | 1,536 (fixed) | 8,192 | ~$0.10 | First-gen; fixed dimension only [citation:7] |
| **Cohere Embed v3/v4** | 1024 (v3) / 256–1536 (v4) | 512 | ~$0.10 | Multilingual; v4 supports variable dimensions [citation:4] |

**Key AWS fact:** Bedrock Managed Knowledge Bases use **hybrid search by default** and **reranking enabled by default** with a service-managed reranker [citation:2][citation:8]. You can disable reranking (`rerankingModelType: NONE`) or supply a custom model (e.g., `cohere.rerank-v3-5:0`).

### Azure (Azure AI Search / Foundry)

| Model | Dims | Notes |
| :--- | :--- | :--- |
| **Cohere-embed-v3-english** | 1024 | Serverless deployment via Foundry model catalog [citation:4] |
| **Cohere-embed-v3-multilingual** | 1024 | Multilingual support [citation:10] |
| **Cohere-embed-v4** | 256–1536 | Variable dimensions; multimodal (text + image) [citation:4] |

**Key Azure fact:** Azure AI Search hybrid search uses **RRF (Reciprocal Rank Fusion)** to merge full-text (BM25) and vector results. The semantic ranker re-scores the merged results on a **0.00–4.00 scale** (`@search.rerankerScore`) [citation:3][citation:9]. Semantic ranking is optional but benchmark testing shows significant relevance benefits [citation:9].

### Local / On-Prem (CPU-friendly)

| Model | Dims | Max Tokens | Speed (CPU) | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **BAAI/bge-small-en-v1.5** | 384 | 512 | Fast | Best balance for Day 2 prototype; zero API cost |
| **all-MiniLM-L6-v2** | 384 | 256 | Fastest | Smallest footprint; weakest retrieval quality |
| **BAAI/bge-base-en-v1.5** | 768 | 512 | Medium | Better retrieval than small; ~3-5ms/encode |
| **mE5-L** (multilingual-e5-large) | 1024 | 512 | ~31ms median | Strongest open-source retrieval in one benchmark (nDCG@10 0.546) [citation:6] |
| **BGE-M3** | 1024 | 8,192 | ~31ms | Multi-task (dense + sparse + multi-vector); versatile but divided focus [citation:6] |

**Selection rule (from arXiv benchmark):** No universally optimal model. Choose based on **downstream task, document length, latency constraints, and deployment environment** [citation:6]. For low-latency RAG, **mE5-L** is the recommended open-source default [citation:6].

---

## Hybrid Search — How It Works Across Environments

| Environment | Keyword Search | Vector Search | Fusion Method | Key Detail |
| :--- | :--- | :--- | :--- | :--- |
| **AWS Bedrock KB** | Built-in keyword matching | Semantic search | Managed (hybrid always on for fully managed KB) | Hybrid is **default**; semantic-only is not available for fully managed KBs [citation:2][citation:8] |
| **Azure AI Search** | BM25 full-text | HNSW / eKNN | **RRF** (`1/(rank + k)`, k=60) | Single query request with both `search` and `vectorQueries`; RRF merges results [citation:3][citation:9] |
| **Local (your Day 2 code)** | BM25Okapi (rank-bm25) | Dot product on normalized vectors | **RRF** (manual implementation) | RRF ignores raw score magnitudes; uses rank positions only [citation:3] |

**Why hybrid matters (interview point):** Pure vector search misses exact identifiers (SKU, error codes, product names). Pure BM25 misses paraphrases and synonyms. AWS documentation explicitly states: *"neither is enough alone"* [citation:8][citation:14].

**RRF formula:** `score(d) = Σ 1/(rank_i(d) + k)` where `k=60` (empirically optimal) [citation:3].

---

## Reranking — Models, Cost, and Latency

### Managed Rerankers (API)

| Reranker | Latency (50 docs) | Cost / 1k queries | Quality | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Cohere Rerank v3.5** | 100–300ms | ~$2.00 | High | Recommended default; multilingual [citation:5] |
| **Cohere Rerank 4 Pro** | ~700ms | ~$5.05 | Highest | DL19 score 0.729 [citation:11] |
| **Voyage Rerank 2.5** | 100–250ms | ~$1.50 | High | Competitive with Cohere; strong on code [citation:5] |
| **Jina v2 base** | 150–300ms | ~$1.00 | Mid-High | Budget option [citation:5] |

### Self-Hosted Rerankers

| Reranker | Latency (50 docs) | Cost | Quality | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **BGE v2-m3** | 20–80ms | Infra only | Mid-High | Self-host on T4 [citation:5] |
| **ColBERT v2** | 10–40ms | Infra only | Mid-High (retrieval-grade) | Fastest self-hosted option [citation:5] |
| **Cross-encoder/ms-marco-MiniLM-L-6-v2** | CPU-friendly | Free | Medium | Default for Day 2 local prototype |

### AWS Bedrock Reranking

- **Managed reranker:** Free, enabled by default for managed KBs [citation:8]
- **Custom reranker:** Supply a Bedrock reranking model ARN (e.g., `cohere.rerank-v3-5:0`) [citation:2]
- **Disable:** `rerankingModelType: NONE` [citation:2]

### Azure AI Search Semantic Ranker

- **Scale:** 0.00–4.00 (`@search.rerankerScore`) [citation:3]
- **Optional:** Remove `queryType=semantic` to disable [citation:9]
- **Best practice:** Set `k=50` for vector queries when using semantic ranker to maximize inputs [citation:9]

---

## Foolproof RAG Pipeline — Decision Rules

| Stage | Rule | Source |
| :--- | :--- | :--- |
| **Embedding** | Never mix models in one index; dimensions are fixed at index creation | [citation:1] |
| **Hybrid** | Always enable for policy/technical docs; exact terms + semantic intent both matter | [citation:8][citation:14] |
| **Fusion** | Use RRF (k=60); ignore raw score scales | [citation:3] |
| **Rerank input** | Retrieve 5–10× your final N (e.g., top 20–50 candidates for top 5 output) | [citation:5] |
| **Rerank latency** | Budget 100–400ms; set 300–500ms timeout with fallback to retrieval order | [citation:5] |
| **Rerank limitation** | Cannot recover a document that was never retrieved — fix first-stage recall first | [citation:14] |
| **Evaluation** | Test retrieval separately from generation; run dataset on every chunking/embedding/reranker change | [citation:14] |

---

## Day 2 Implementation Choice (Your Environment)

| Component | Choice | Rationale |
| :--- | :--- | :--- |
| **Embedding** | `BAAI/bge-small-en-v1.5` (local) | Zero API cost; CPU-runnable; 384 dims; replaces hashing embedder |
| **Keyword index** | `rank-bm25` (BM25Okapi) | Pure Python; no external service |
| **Fusion** | Manual RRF (k=60) | 10 lines of code; matches Azure/AWS behavior |
| **Reranker** | `cross-encoder/ms-marco-MiniLM-L-6-v2` | CPU-friendly; ~50-100ms for 20 candidates |
| **Candidate pool** | Retrieve top 20 → rerank → top 5 | 4× ratio; within latency budget |

**Measure before/after:** Run the same 10 queries through (a) vector-only, (b) hybrid RRF, (c) hybrid + rerank. Record top-5 precision and latency for each. Commit the comparison table to `Day2/NOTES.md`.

**after day1 results**

request: 

{
  "question": "What is the refund policy?",
  "k": 4
}

response:

{
  "answer": "Refunds are available for items returned within 30 days of delivery. If the original packaging is missing, a 15 % restocking fee applies. For defective items we provide a prepaid return label; for non‑defective returns the customer pays the return shipping. Exchanges are free within the same 30‑day period. [2]",
  "citations": [
    {
      "id": 0,
      "source": "07_account_faq.txt",
      "chunk_id": 6,
      "score": 0.2983
    },
    {
      "id": 1,
      "source": "10_terms_of_service.txt",
      "chunk_id": 9,
      "score": 0.2894
    },
    {
      "id": 2,
      "source": "05_returns_faq.txt",
      "chunk_id": 4,
      "score": 0.2804
    },
    {
      "id": 3,
      "source": "04_privacy_policy.txt",
      "chunk_id": 3,
      "score": 0.2439
    }
  ],
  "chunks_used": 4
}


**AFTER DAY 2 results:** 

(.venv) PS D:\projects\AIML\10daysWorkshop\Day1> python -c "
>> from rag import build_index, ask
>> build_index()
>> for q in [
>>   'What is the refund policy?',
>>   'What is the warranty period?',
>>   'Who pays for return shipping?',
>>   'How do I reset my password?',
>>   'What encryption is used for data at rest?'
>> ]:
>>     r = ask(q, k=4)
>>     print('Q:', q)
>>     print('  answer:', r['answer'][:120])
>>     print('  citations:', [(c['source'], c['chunk_id'], c['score']) for c in r['citations']])
>> "
Loading weights: 100%|██████████████████████████████████████████████████████████████████████████████████████████████████████████████████████████| 199/199 [00:00<00:00, 2700.06it/s]
Warning: You are sending unauthenticated requests to the HF Hub. Please set a HF_TOKEN to enable higher rate limits and faster downloads.
[rag] ingested 10 docs -> 10 chunks
Q: What is the refund policy?
  answer: The refund policy is that customers may request a refund within 30 days of purchase. Refunds are issued to the original 
  citations: [('01_refund_policy.txt', 0, 0.8078), ('05_returns_faq.txt', 4, 0.702), ('03_warranty_policy.txt', 2, 0.6259), ('06_pricing_faq.txt', 5, 0.6208)]
Q: What is the warranty period?
  answer: The warranty period is 12 months from the date of purchase. [0]
  citations: [('03_warranty_policy.txt', 2, 0.7831), ('01_refund_policy.txt', 0, 0.6614), ('05_returns_faq.txt', 4, 0.6182), ('10_terms_of_service.txt', 9, 0.6)]
Q: Who pays for return shipping?
  answer: For defective items, the company provides a prepaid return label. For non‑defective returns, the customer pays the retur
  citations: [('05_returns_faq.txt', 4, 0.7622), ('01_refund_policy.txt', 0, 0.6967), ('02_shipping_policy.txt', 1, 0.6742), ('06_pricing_faq.txt', 5, 0.6516)]
Q: How do I reset my password?
  answer: Click “Forgot password” on the login page and follow the email link. [0]
  citations: [('07_account_faq.txt', 6, 0.6692), ('08_support_faq.txt', 7, 0.5391), ('09_security_policy.txt', 8, 0.4743), ('10_terms_of_service.txt', 9, 0.4355)]
Q: What encryption is used for data at rest?
  answer: Data at rest is encrypted using AES‑256. [0]
  citations: [('09_security_policy.txt', 8, 0.7598), ('04_privacy_policy.txt', 3, 0.6096), ('08_support_faq.txt', 7, 0.5235), ('10_terms_of_service.txt', 9, 0.4954)]
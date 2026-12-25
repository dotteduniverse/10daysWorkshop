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
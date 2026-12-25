# Day 1 Notes

## Why RAG, not fine-tuning
- RAG grounds answers in current, access-controlled enterprise data without retraining.
- Fine-tuning changes model behavior/style; it is poor at injecting frequently changing facts.
- RAG gives citations and auditability; fine-tuning does not.
- RAG cost scales with retrieval, not with retraining compute.
- Use fine-tuning for format/tone/domain jargon; use RAG for knowledge and freshness.

## The 5 layers of an enterprise LLM platform
1. Data — ingestion, chunking, metadata, permissions, lineage
2. Knowledge — embeddings, vector store, hybrid retrieval, reranking
3. Model — selection, hosting, fine-tuning, guardrails
4. Orchestration — prompts, agents, tool calls, state, evaluation
5. Experience — API, UI, observability, feedback loops, cost controls

## What I built today
- `POST /ask` returning answer + citations over 10 docs
- Groq `openai/gpt-oss-20b` for generation; hashing-trick embeddings (no external embedding API)
- Citations carry `source`, `chunk_id`, and retrieval `score`

## What I would change for production
- Real embedding model (text-embedding-3-small or local MiniLM), not hashing
- Hybrid retrieval + reranking (Day 2)
- Evaluation harness (Day 3)
- Observability and cost logging (Day 4)

## Environment lesson (interview story)
- Python 3.15 + ChromaDB + Pydantic v2 caused 5 hours of dependency conflict.
- Architect takeaway: for a Day-1 prototype, choose the stack with the fewest moving parts.
  Frameworks belong after the concept is proven. I isolated retrieval logic with a
  dependency-free hashing embedder to prove the pipeline end-to-end.
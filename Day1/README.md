# Day 1 — Minimal RAG with Citations

## What this is
A FastAPI endpoint `POST /ask` that retrieves relevant chunks from a small
document corpus and returns an answer with **citations** (`source`, `chunk_id`,
`score`) assembled from retrieved metadata — not from model output.

## Stack
- **Generation:** Groq `openai/gpt-oss-20b` (OpenAI-compatible API)
- **Embeddings:** dependency-free hashing embedder (MD5 token hashing, 256-dim)
- **Vector store:** in-memory numpy cosine similarity (no external DB)
- **API:** FastAPI + uvicorn

## Why this stack (and not LangChain + Chroma)
The environment had Python 3.15 with ChromaDB / Pydantic v2 conflicts that
consumed hours. The architect decision was to **isolate the RAG concept from
infrastructure** and prove the pipeline end-to-end with zero external
dependencies. Real embeddings, hybrid search, and reranking arrive on Day 2.

## Run it

```bash
pip install fastapi uvicorn groq numpy python-dotenv
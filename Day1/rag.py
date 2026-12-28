# Day1/rag.py — dependency-light RAG: Groq generation + local hashing embeddings
import os
import glob
from hashlib import md5
from typing import List, Tuple

import numpy as np
from dotenv import load_dotenv
from groq import Groq

load_dotenv()
DOCS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
CHUNK_SIZE = 800
CHUNK_OVERLAP = 120
#EMBED_DIM = 256
CHAT_MODEL = "openai/gpt-oss-20b"

_client = None
_chunks: List[dict] = []

import json, time, os
from datetime import datetime, timezone

LOG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Day4", "logs.jsonl")

def log_call(record: dict):
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

def _get_client() -> Groq:
    global _client
    if _client is None:
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError("GROQ_API_KEY is not set. Add it to Day1/.env")
        _client = Groq(api_key=api_key)
    return _client
'''

def embed(text: str, dim: int = EMBED_DIM) -> np.ndarray:
    """Dependency-free hashing embedder. Deterministic, offline, no model download."""
    vec = np.zeros(dim, dtype=np.float32)
    for tok in text.lower().split():
        h = int(md5(tok.encode()).hexdigest(), 16)
        vec[h % dim] += 1.0
    norm = np.linalg.norm(vec)
    return vec / norm if norm > 0 else vec
'''

# Day1/rag.py — replace ONLY the embed() function and the _model singleton

from sentence_transformers import SentenceTransformer

_embed_model = None

def _get_embed_model() -> SentenceTransformer:
    global _embed_model
    if _embed_model is None:
        _embed_model = SentenceTransformer("BAAI/bge-small-en-v1.5")
    return _embed_model

def embed(text: str) -> np.ndarray:
    """bge-small-en-v1.5 embedding — 384-dim, normalized."""
    vec = _get_embed_model().encode(text, normalize_embeddings=True)
    return np.asarray(vec, dtype=np.float32)


def load_documents(docs_dir: str = DOCS_DIR) -> List[dict]:
    docs = []
    for path in sorted(glob.glob(os.path.join(docs_dir, "*.txt"))):
        with open(path, encoding="utf-8") as f:
            docs.append({"source": os.path.basename(path), "text": f.read()})
    return docs


def split_documents(docs: List[dict]) -> List[dict]:
    chunks = []
    for doc in docs:
        words = doc["text"].split()
        step = max(1, CHUNK_SIZE - CHUNK_OVERLAP)
        for i in range(0, len(words), step):
            piece = " ".join(words[i:i + CHUNK_SIZE])
            if piece.strip():
                chunks.append({
                    "source": doc["source"],
                    "chunk_id": len(chunks),
                    "text": piece,
                })
    return chunks


def build_index(docs_dir: str = DOCS_DIR) -> List[dict]:
    global _chunks
    docs = load_documents(docs_dir)
    if not docs:
        raise RuntimeError(f"No .txt files found in {docs_dir}")
    _chunks = split_documents(docs)
    for c in _chunks:
        c["vec"] = embed(c["text"])
    print(f"[rag] ingested {len(docs)} docs -> {len(_chunks)} chunks")
    return _chunks


def get_index() -> List[dict]:
    global _chunks
    if not _chunks:
        return build_index()
    return _chunks


def retrieve(question: str, k: int = 4) -> List[Tuple[float, dict]]:
    qv = embed(question)
    scored = [(float(np.dot(qv, c["vec"])), c) for c in get_index()]
    scored.sort(key=lambda x: -x[0])
    return scored[:k]


def generate(question: str, hits: List[Tuple[float, dict]]) -> dict:
    context = "\n\n".join(f"[{i}] {c['text']}" for i, (_, c) in enumerate(hits))
    prompt = (
        "You are a careful assistant. Answer the question using ONLY the context below.\n"
        "Cite sources using [n] after each claim. If the context does not contain the answer, "
        "say exactly: \"I don't know.\"\n\n"
        f"Context:\n{context}\n\nQuestion: {question}\n\nAnswer:"
    )
    resp = _get_client().chat.completions.create(
        model=CHAT_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    usage = getattr(resp, "usage", None)
    citations = [
        {
            "id": i,
            "source": c["source"],
            "chunk_id": c["chunk_id"],
            "score": round(score, 4),
        }
        for i, (score, c) in enumerate(hits)
    ]
    return {
        "answer": resp.choices[0].message.content,
        "citations": citations,
        "chunks_used": len(hits),
        "prompt_tokens": usage.prompt_tokens if usage else None,
        "completion_tokens": usage.completion_tokens if usage else None,
    }

'''
def ask(question: str, k: int = 4) -> dict:
    hits = retrieve(question, k=k)
    if not hits:
        return {"answer": "No documents ingested.", "citations": [], "chunks_used": 0}
    return generate(question, hits)
    '''
def ask(question: str, k: int = 4) -> dict:
    t0 = time.perf_counter()
    chunks = retrieve(question, k=k)
    if not chunks:
        result = {"answer": "No documents ingested.", "citations": [], "chunks_used": 0}
    else:
        result = generate(question, chunks)
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)

    log_call({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "question": question,
        "model": CHAT_MODEL,
        "prompt_tokens": result.get("prompt_tokens"),
        "completion_tokens": result.get("completion_tokens"),
        "latency_ms": latency_ms,
        "retrieved_chunk_ids": [c["chunk_id"] for _, c in chunks],
        "citation_count": len(result.get("citations", [])),
        "answer_length": len(result.get("answer", "")),
        "chunks_used": result.get("chunks_used", 0),
    })
    return result
# Day1/rag_minimal.py — zero framework, Groq + Groq-compatible embeddings
import os, glob, json
import numpy as np
from dotenv import load_dotenv
from groq import Groq
from fastapi import FastAPI
from pydantic import BaseModel

load_dotenv()
client = Groq(api_key=os.environ["GROQ_API_KEY"])

# ---- embedding: use a tiny local model via sentence-transformers OR
# ---- if that's not installed, use Groq's free text-embedding endpoint
# Groq does NOT have embeddings. Use the "all-MiniLM-L6-v2" via ST only if already installed.
# Fallback: TF-IDF-style bag-of-words hashing (no model, no download, works offline).
from hashlib import md5

def embed(text: str, dim: int = 256) -> np.ndarray:
    """Hashing trick: map tokens -> fixed-dim vector. No dependencies, no API, no download."""
    vec = np.zeros(dim, dtype=np.float32)
    for tok in text.lower().split():
        h = int(md5(tok.encode()).hexdigest(), 16)
        vec[h % dim] += 1.0
    n = np.linalg.norm(vec)
    return vec / n if n > 0 else vec

# ---- ingestion
def load_chunks(docs_dir="./docs", chunk_size=800, overlap=120):
    chunks = []
    for path in sorted(glob.glob(os.path.join(docs_dir, "*.txt"))):
        text = open(path, encoding="utf-8").read()
        words = text.split()
        for i in range(0, len(words), chunk_size - overlap):
            piece = " ".join(words[i:i + chunk_size])
            if piece:
                chunks.append({
                    "source": os.path.basename(path),
                    "chunk_id": len(chunks),
                    "text": piece,
                    "vec": embed(piece),
                })
    return chunks

CHUNKS = load_chunks()

def retrieve(question: str, k: int = 4):
    qv = embed(question)
    scored = [(float(np.dot(qv, c["vec"])), c) for c in CHUNKS]
    scored.sort(key=lambda x: -x[0])
    return scored[:k]

def generate(question: str, hits):
    context = "\n\n".join(f"[{i}] {c['text']}" for i, (_, c) in enumerate(hits))
    prompt = (
        "Answer ONLY from context. Cite [n]. If not in context say 'I don't know'.\n\n"
        f"Context:\n{context}\n\nQuestion: {question}\nAnswer:"
    )
    resp = client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    return {
        "answer": resp.choices[0].message.content,
        "citations": [
            {"id": i, "source": c["source"], "chunk_id": c["chunk_id"], "score": round(s, 4)}
            for i, (s, c) in enumerate(hits)
        ],
        "chunks_used": len(hits),
    }

app = FastAPI()

class AskRequest(BaseModel):
    question: str
    k: int = 4

@app.post("/ask")
def ask(req: AskRequest):
    hits = retrieve(req.question, req.k)
    if not hits:
        return {"answer": "No docs ingested.", "citations": [], "chunks_used": 0}
    return generate(req.question, hits)
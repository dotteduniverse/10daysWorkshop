# Day2/retrieval.py
import numpy as np
from rank_bm25 import BM25Okapi
from rag import get_index, embed
import time
import numpy as np
from sentence_transformers import CrossEncoder


class BM25Index:
    def __init__(self, chunks):
        self.chunks = chunks
        tokenized = [c["text"].lower().split() for c in chunks]
        self.bm25 = BM25Okapi(tokenized)

    def search(self, query, k=10):
        tokens = query.lower().split()
        scores = self.bm25.get_scores(tokens)
        top_idx = np.argsort(scores)[::-1][:k]
        return [(float(scores[i]), self.chunks[i]) for i in top_idx if scores[i] > 0]
class Reranker:
    def __init__(self, model_name="cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.model = CrossEncoder(model_name)

    def rerank(self, query: str, candidates: list, top_k: int = 4):
        """
        candidates: [(score, chunk_dict), ...] from hybrid_retrieve
        Returns: [(ce_score, chunk_dict), ...] top_k
        """
        if not candidates:
            return []
        pairs = [[query, c["text"]] for _, c in candidates]
        t0 = time.perf_counter()
        scores = self.model.predict(pairs)
        latency_ms = (time.perf_counter() - t0) * 1000
        scores = np.asarray(scores)
        ranked_indices = scores.argsort()[::-1][:top_k]
        reranked = [(float(scores[i]), candidates[i][1]) for i in ranked_indices]
        return reranked, latency_ms

def vector_search(query, chunks, k=10):
    qv = embed(query)
    scored = [(float(np.dot(qv, c["vec"])), c) for c in chunks]
    scored.sort(key=lambda x: -x[0])
    return scored[:k]


def rrf_fuse(results_list, k=60, top_k=10):
    fused = {}
    for results in results_list:
        for rank, (_, chunk) in enumerate(results):
            cid = chunk["chunk_id"]
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (k + rank + 1)
            fused[f"{cid}_chunk"] = chunk
    ranked = sorted(
        [(score, fused[f"{cid}_chunk"])
         for cid, score in fused.items()
         if not str(cid).endswith("_chunk")],
        key=lambda x: -x[0]
    )
    return ranked[:top_k]


def hybrid_retrieve(query, k=10, top_k=10):
    chunks = get_index()
    bm25 = BM25Index(chunks)
    bm25_hits = bm25.search(query, k=k)
    vec_hits = vector_search(query, chunks, k=k)
    return rrf_fuse([bm25_hits, vec_hits], k=60, top_k=top_k)

def hybrid_retrieve(query, k=10, top_k=10, reranker=None, rerank_top_k=4):
    chunks = get_index()
    bm25 = BM25Index(chunks)
    bm25_hits = bm25.search(query, k=k)
    vec_hits = vector_search(query, chunks, k=k)
    fused = rrf_fuse([bm25_hits, vec_hits], k=60, top_k=top_k)
    
    if reranker is not None:
        reranked, latency_ms = reranker.rerank(query, fused, top_k=rerank_top_k)
        return reranked, latency_ms
    return fused, 0.0
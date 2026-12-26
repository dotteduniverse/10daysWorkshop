# Day2/retrieval.py
import numpy as np
from rank_bm25 import BM25Okapi
from rag import get_index, embed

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
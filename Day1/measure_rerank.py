# Day2/measure_rerank.py
import time
from rag import get_index, retrieve
from retrieval import hybrid_retrieve, Reranker

queries = [
    "How long do I have to request a refund?",
    "What is the warranty period?",
    "Who pays for return shipping?",
    "How do I reset my password?",
    "What encryption is used for data at rest?",
    "What does REF-2024-0042 mean?",  # exact-ID query
]

get_index()
reranker = Reranker()

print(f"{'Query':45} | {'Hybrid top1':30} | {'Rerank top1':30} | {'Rerank ms':>10}")
print("-" * 120)

for q in queries:
    # Hybrid without rerank
    fused, _ = hybrid_retrieve(q, top_k=10)
    hybrid_top1 = fused[0][1]["source"] if fused else "NONE"
    
    # Hybrid + rerank
    reranked, latency = hybrid_retrieve(q, top_k=10, reranker=reranker, rerank_top_k=4)
    rerank_top1 = reranked[0][1]["source"] if reranked else "NONE"
    
    print(f"{q[:45]:45} | {hybrid_top1:30} | {rerank_top1:30} | {latency:>10.1f}")
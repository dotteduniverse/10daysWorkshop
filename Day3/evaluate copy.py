# Day3/evaluate.py — runs /ask on the golden dataset and writes rag_outputs.json
import json
import os
import sys
import time





DATASET_PATH = os.path.join(os.path.dirname(__file__), "golden_dataset.json")
OUTPUT_PATH = os.path.join(os.path.dirname(__file__), "rag_outputs.json")
import sys, os, json, time
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "Day1"))
from rag import ask, retrieve

def main():
    with open(DATASET_PATH, encoding="utf-8") as f:
        dataset = json.load(f)

    print(f"Loaded {len(dataset)} questions from {DATASET_PATH}")
    outputs = []

    for i, item in enumerate(dataset):
        q = item["question"]
        print(f"[{i + 1}/{len(dataset)}] {q[:60]}")
        t0 = time.perf_counter()
        try:
            r = ask(q, k=4)
            latency_ms = (time.perf_counter() - t0) * 1000
            hits = retrieve(q, k=4)
            r = ask(q, k=4)
            outputs.append({
                "question": q,
                "answer": r["answer"],
                "citations": r["citations"],
                "retrieved_contexts": [c["text"] for _, c in hits],
                "chunks_used": r["chunks_used"],
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "reference_answer": item.get("reference_answer"),
                "expected_source": item.get("expected_source"),
                })
        except Exception as e:
            print(f"  ERROR: {e}")
            outputs.append({
                "question": q,
                "answer": "",
                "citations": [],
                "chunks_used": 0,
                "latency_ms": 0,
                "error": str(e),
            })

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(outputs, f, indent=2, ensure_ascii=False)

    print(f"\nWrote {len(outputs)} outputs to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
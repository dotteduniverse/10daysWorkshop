# Day4/log_analyzer.py — reads logs.jsonl and prints LLM observability metrics
import json
import os
from statistics import median

LOG_PATH = os.path.join(os.path.dirname(__file__), "logs.jsonl")


def load_logs(path=LOG_PATH):
    if not os.path.exists(path):
        raise FileNotFoundError(f"No log file at {path}")
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def pct(values, p):
    if not values:
        return 0.0
    values = sorted(values)
    idx = min(len(values) - 1, int(round((p / 100) * (len(values) - 1))))
    return values[idx]


def main():
    logs = load_logs()
    n = len(logs)
    latencies = [l["latency_ms"] for l in logs if l.get("latency_ms") is not None]
    prompt_tokens = [l.get("prompt_tokens") or 0 for l in logs]
    completion_tokens = [l.get("completion_tokens") or 0 for l in logs]
    total_tokens = [p + c for p, c in zip(prompt_tokens, completion_tokens)]
    citations = [l.get("citation_count", 0) for l in logs]
    errors = [l for l in logs if l.get("error")]

    print(f"Total calls:          {n}")
    print(f"Errors:               {len(errors)}")
    print(f"p50 latency (ms):     {median(latencies):.1f}")
    print(f"p95 latency (ms):     {pct(latencies, 95):.1f}")
    print(f"Total tokens:         {sum(total_tokens)}")
    print(f"Avg tokens/call:      {sum(total_tokens) / n:.1f}")
    print(f"Avg prompt tokens:    {sum(prompt_tokens) / n:.1f}")
    print(f"Avg completion tokens:{sum(completion_tokens) / n:.1f}")
    print(f"Avg citations/call:   {sum(citations) / n:.1f}")
    print("\nSlowest 3 calls:")
    for l in sorted(logs, key=lambda x: -(x.get("latency_ms") or 0))[:3]:
        print(f"  {l['latency_ms']:7.1f} ms | {l['question'][:60]}")


if __name__ == "__main__":
    main()
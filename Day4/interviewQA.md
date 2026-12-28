# Day 4 — Interview QA (Observability, Cost, LLMOps)

---

## Q1. What is the difference between MLOps and LLMOps?

**Spoken answer (60 seconds):**

"MLOps manages model training, data pipelines, and feature stores. LLMOps
manages prompt versions, knowledge base quality, and token cost. The artifacts
are different — datasets and weights in MLOps, prompts and retrieval indexes in
LLMOps. The drift types are different — data and concept drift in MLOps,
retrieval and prompt drift in LLMOps. And the cost driver is different —
training compute in MLOps, inference tokens in LLMOps.

In my Day 4 build, LLMOps means logging every `/ask` call: prompt tokens,
completion tokens, latency, retrieved chunk IDs, citation count. That is the
observability layer that MLOps tooling does not give you for free."

**Strong answer covers:** artifacts, drift types, cost driver, evaluation method.

---

## Q2. What are the four golden signals for LLM apps?

**Spoken answer (45 seconds):**

"Latency — p50/p95, TTFT, ITL. Traffic — QPS, requests per model, per user.
Errors — 429 rate limits, timeouts, guardrail blocks, empty retrievals.
Saturation — token budget usage, rate-limit headroom, vector store latency.

It is the Google SRE four golden signals adapted for LLM workloads. The one
that is LLM-specific is saturation: token budget and rate-limit headroom matter
more than CPU or memory because the provider enforces the limit, not your
infrastructure."

---

## Q3. What is TTFT and ITL?

**Spoken answer (30 seconds):**

"TTFT is time to first token — how long until the first streamed token arrives.
ITL is inter-token latency — the gap between consecutive tokens. Streaming
improves perceived latency even when total latency is unchanged, because the
user sees the first token faster."

**Follow-up: "Why not just measure total latency?"**
Total latency hides the user experience. A 3-second total with 200ms TTFT feels
fast; a 3-second total with 2.8s TTFT feels broken.

---

## Q4. How do you manage API key rotation and secrets for OpenAI/Anthropic?

**Spoken answer (60 seconds):**

"Never commit keys — `.env` is in `.gitignore`, secrets live in a vault or
cloud secret manager. Rotate on a schedule and on incident. Use short-lived
tokens where the provider supports them. In production, route through an
enterprise LLM gateway that holds the keys — the application never sees them.
Log key usage and alert on anomalous patterns.

In my repo, `Day3/.env` was a near-miss — I checked `git ls-files` to confirm
it was not tracked, and removed any secrets from tracking immediately."

---

## Q5. How do you trace a multi-step agent run end-to-end?

**Spoken answer (60 seconds):**

"Every agent step gets a trace ID and a span: planning, tool call, observation,
refinement. The trace records the prompt, tool name, arguments, result, latency,
and token count for each step. You need this because an agent failure is often
a wrong tool call or a wrong observation, not a wrong final answer. Without
per-step traces you cannot tell which step failed.

This is Day 5 work in my build — the LangGraph/ReAct loop will emit one trace
per step, and the Day 4 logging schema extends to include `step`, `tool_name`,
and `trace_id`."

---

## Q6. What would you log for an LLM application?

**Spoken answer (45 seconds):**

"Timestamp, question, model, prompt tokens, completion tokens, latency,
retrieved chunk IDs, citation count, answer length, and any error. From Day 4
of my build: those fields go to a JSONL file and a Streamlit dashboard shows
p95 latency, total tokens, and slowest calls.

The schema is deliberately flat JSONL — easy to ship to Loki, CloudWatch, or
BigQuery without transformation."

---

## Q7. How does observability connect to evaluation?

**Spoken answer (45 seconds):**

"Evaluation is offline — golden dataset, RAGAS, regression on change.
Observability is online — sampled live traffic, latency, tokens, errors, drift.

My Day 3 RAGAS run failed silently because there was no logging. The logging
from Day 4 would have shown the 429 rate climbing in real time. Offline
evaluation catches regressions before deployment; online observability catches
distribution shift after deployment. Both are needed."

---

## Q8. What is cost per request and how do you reduce it?

**Spoken answer (45 seconds):**

"Cost per request = prompt_tokens × input price + completion_tokens × output
price, plus retrieval cost. Levers: fewer retrieved chunks (`k`), smaller
prompt, caching repeated questions, and a cheaper model for routing or
classification with a fallback to the larger model.

In my Day 4 logs, the refund question used 487 prompt tokens and the warranty
question used 334 — the difference is the number of chunks in context. Each
extra chunk costs ~150 prompt tokens."

---

## Q9. What is rate-limit saturation and how do you alert on it?

**Spoken answer (30 seconds):**

"Saturation is how close you are to the provider's rate limit. Alert when
usage crosses 70–80% of the RPM or RPD budget. In my Day 3 RAGAS run, Groq's
100 RPD free tier was exhausted at 50% completion — an alert at 80% would have
told me to stop and switch judge models before the run failed."

---

## Q10. Why use an LLM gateway?

**Spoken answer (45 seconds):**

"Keys never reach the application; the gateway holds them. Central logging and
rate limiting across all apps. Model routing and fallback in one place. Cost
attribution per team. And audit — every request passes through one choke point
that can log and enforce policy."

---

## Rapid-fire

| Question | One-line answer |
| :--- | :--- |
| What is a golden signal? | Latency, traffic, errors, saturation |
| What is token budget saturation? | How close you are to the provider's rate limit |
| Why log retrieved chunk IDs? | To debug retrieval failures and measure retrieval drift |
| What is cost per request? | prompt_tokens × input price + completion_tokens × output price |
| Why use a gateway? | Keys never reach the app; central logging and rate limits |
| What is TTFT? | Time to first token — perceived responsiveness |
| What is ITL? | Inter-token latency — perceived generation speed |
| What is retrieval drift? | The index no longer matches the query distribution |
| Why JSONL for logs? | Flat, append-only, easy to ship to any log store |
| What is p95 latency? | The latency below which 95% of requests fall |
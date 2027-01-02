# Day 7 — On-Prem vLLM: Concept + Local Stand-In

**Date:** 2 Jan
**Commit (Day 6 HEAD):** 187637e793fbda62f183e6f67ca0b037c0549e98
**Artifact:** `Day7/vllm_stub_server.py` (OpenAI-compatible local stand-in)
**Format:** delivery + retention (one artifact, NOTES, interviewQA, 20-min aloud pass)
**Quota:** stub LLM for all mechanics; ≤1 live Groq call to prove wiring; ≤10 live calls/day

---

## 1. Why this day exists

Forward Deployed Engineers and AI Solution Architects are routinely asked:
"Can we run this model inside our VPC / on-prem / air-gapped?" The answer is
almost never "yes, just call the API" — it is a serving-stack conversation.
vLLM is the default open-source answer to "how do we serve an LLM ourselves
with decent throughput?" You do not need to operate a GPU cluster to *design*
this; you need to be able to explain the moving parts, the trade-offs, and
the failure modes, and to prove you understand the wire protocol a client
actually speaks to a served model.

This day builds the smallest honest stand-in: a local HTTP server that speaks
the OpenAI Chat Completions wire format, so the *same client code* that points
at `https://api.groq.com/openai/v1` or at a vLLM endpoint
(`http://<host>:8000/v1`) also points at your stub. That is the transferable
skill: the endpoint is config, not code.

---

## 2. Concept — vLLM in one page

**What it is:** an open-source, high-throughput LLM inference and serving
engine. It exposes an **OpenAI-compatible HTTP API** (default port 8000,
`/v1/chat/completions`, `/v1/completions`, `/v1/embeddings`, `/v1/models`).
Because the API is OpenAI-shaped, clients written against OpenAI/Groq work
against vLLM with only `base_url` (and usually `api_key="EMPTY"`) changed.

**The core idea — PagedAttention:** KV-cache memory is managed in fixed-size
blocks (pages), like OS virtual memory, instead of one contiguous allocation
per sequence. Effect: far less KV-cache fragmentation and waste, so many more
concurrent sequences fit in the same GPU memory. This is the headline reason
vLLM gets high throughput. You should be able to say this in one sentence:
*"vLLM's PagedAttention treats the KV cache as paged memory, which cuts
fragmentation and raises concurrent throughput."*

**Other levers you should name (not all need hands-on):**
- **Continuous batching** — new requests join an in-flight batch instead of
  waiting for the whole batch to finish (vs. static batching).
- **Prefix caching** — reuse KV blocks for a shared prompt prefix (big win for
  RAG/system-prompt-heavy workloads).
- **Quantization** — FP8/INT8/AWQ/GPTQ to fit larger models / more concurrency
  in the same GPU memory (trade quality vs. cost).
- **Tensor parallelism** — shard one model across multiple GPUs when it does
  not fit on one.
- **Scheduling / admission** — `--max-num-seqs`, `--max-num-batched-tokens`,
  `--gpu-memory-utilization` are the knobs an operator actually tunes.

**Deployment shapes (the interview-relevant map):**
- Single GPU, one process: `vllm serve <model> --port 8000`.
- Multi-GPU single node: tensor parallel (`--tensor-parallel-size N`).
- Multi-node: Ray-backed distributed serving.
- Managed/adjacent: Ray Serve, KServe, or plain Kubernetes + a Deployment/Service
  in front of the vLLM process; an ingress/gateway terminates TLS and auth.
- Air-gapped: model weights and container images mirrored into an internal
  registry; no egress; auth done at the gateway (vLLM itself is not an auth
  system — `--api-key` is a shared static token, not RBAC).

**What vLLM is NOT (say this in interviews):**
- Not an authn/authz system (static shared key at best; put a gateway in front).
- Not a model router/fallback layer by itself (you add LiteLLM/OpenRouter/gateway
  or your own routing — note: LiteLLM is quarantined in *our* env, not a
  statement about production).
- Not an agent framework; it is the serving layer under your app.
- Not a guarantee of safety — guardrails are your app's job (Day 8).

**The wire contract you must know cold:** a chat completion is
`POST /v1/chat/completions` with `{model, messages, temperature, max_tokens, stream}`
and returns `{id, object:"chat.completion", choices:[{message:{role,content}, finish_reason}], usage:{prompt_tokens, completion_tokens, total_tokens}}`.
Streaming returns SSE chunks (`data: {...}\n\n`, terminated by `data: [DONE]`).
That shape is identical across OpenAI, Groq, and vLLM — which is *why* the
stand-in is valid.

---

## 3. The artifact and what it proves

`Day7/vllm_stub_server.py` — a stdlib-only (no new installs) HTTP server on
`127.0.0.1:8000` exposing:
- `GET /v1/models` → a model list (so client discovery works),
- `POST /v1/chat/completions` → a deterministic, stubbed chat completion in the
  exact OpenAI response shape (non-streaming; streaming optional/stretch),
- optional `POST /v1/embeddings` stub if time allows (stretch).

**What it proves (the retention point):**
1. The client talks to `base_url` — nothing else changes between stub, Groq,
   and a real vLLM. *Endpoint is config.*
2. You can name the OpenAI wire contract and the `usage`/`finish_reason`
   fields cold.
3. You understand where vLLM sits: your client → (optional gateway) → vLLM →
   GPU(s). The stub occupies exactly the vLLM box in the diagram.

**One live call (≤1):** after the stub works, point the *same* client at Groq
`https://api.groq.com/openai/v1` with model `openai/gpt-oss-120b` (note the
CrewAI string was `openai/openai/gpt-oss-120b` — different layer, different
string) and confirm the identical client code path returns a real completion.
That single call is the wiring proof. Do not burn quota beyond it.

**Deliberate breakage (Day 5+ rule — not happy-path only):**
- Break 1: make the stub return a 500 / non-JSON body → client raises a clear
  error; confirm your client surfaces it (this is the "model server is down"
  failure mode an FDE must explain).
- Break 2: return a response missing `usage` or with `finish_reason: null` →
  observe what your client does (tolerant vs. crashing). Record it.
- Break 3 (if time): wrong `model` name in request → decide: 400 vs. 404 vs.
  silently ignore; document the contract you chose.

---

## 4. Interview Q&A (say these aloud in the 20-min pass)

**Q1. Why would a customer run vLLM on-prem instead of calling an API?**
Data residency/compliance, air-gapped or no-egress environments, cost at high
sustained volume, latency/network control, and model/data sovereignty. Trade-off:
you now own GPU capacity, upgrades, and ops. vLLM is the serving engine; you
still owe the platform around it (gateway, auth, monitoring).

**Q2. What makes vLLM fast?**
PagedAttention for KV-cache memory management (less fragmentation → more
concurrency), continuous batching, prefix caching, quantization, and tensor
parallelism for multi-GPU. The one-liner: *paged KV cache + continuous batching.*

**Q3. Is vLLM OpenAI-compatible? What changes in my client?**
Yes — it serves the OpenAI Chat Completions shape. Client change is `base_url`
(and an `api_key`, often `"EMPTY"`). The same code that hits OpenAI/Groq hits
vLLM. That is exactly why our stub is a faithful stand-in.

**Q4. How do you put auth in front of it?**
vLLM's `--api-key` is a static shared token, not RBAC. In production you front
it with a gateway / reverse proxy (TLS, per-tenant keys, rate limits) and keep
vLLM on a private network. Auth is the platform's job, not vLLM's.

**Q5. What is the failure mode when the model server is down or returns garbage?**
Client gets connection refused / 5xx / malformed body. You must surface it
clearly, retry idempotent calls with backoff, and have a fallback or graceful
degrade. Our breakage tests (500, missing `usage`) make this concrete.

**Q6. Where does vLLM sit relative to guardrails / agents?**
Bottom of the stack: your agent/app → gateway → vLLM → GPU. Guardrails and
routing live in the app/gateway layers above it. vLLM does not do safety.

**Q7. What knobs does an operator tune and why?**
`--gpu-memory-utilization`, `--max-num-seqs`, `--max-num-batched-tokens`
(throughput vs. latency), tensor parallel size (fit the model), quantization
(memory/quality trade), prefix caching (shared-prompt workloads).

**Q8. Air-gapped deployment — what do you have to mirror?**
Model weights, the vLLM container image, any dependencies — into an internal
registry; no egress; TLS/auth terminated internally; updates become an
air-gapped release process.

**Q9. Why not just use the Groq/OpenAI API?**
At small/medium scale you would; the on-prem conversation is triggered by
compliance, sovereignty, egress, or sustained-cost constraints. Being able to
frame *when* on-prem wins is the architect answer.

**Q10. What would you measure to know the serving stack is healthy?**
Latency (p50/p95/p99 TTFT and end-to-end), throughput (tokens/sec), queue depth
/ admission rejections, GPU memory utilization, error rate by class (5xx,
timeouts), and per-tenant usage. Name these — FDEs live in these numbers.

---

## 5. Close-the-loop (20 min, aloud)

Read Q1–Q10 aloud, no notes except this file. Then state in one breath:
*"On-prem LLM = vLLM serving engine, OpenAI-compatible wire contract, PagedAttention
+ continuous batching for throughput; my client only changes base_url; auth and
guardrails are layers above; I proved the contract with a local stand-in and one
live call; I broke it three ways and recorded the failure modes."*
If you can say that without reading, Day 7 is closed.

---

## 6. Tomorrow (Day 8, 3 Jan) — first thing
**Morning block first: CrewAI closure** (NOT started — owed before Day 8
hands-on). Then security/guardrails: threat model, input/output guardrails,
prompt injection, tool-use safety, policy enforcement (reuse Day 6 AgentCore
policy-block/breakage facts). Owed, non-blocking: LangGraph 12-field diff.

**Carried debt:** 90-min applications block (confirm if done → I'll clear it).
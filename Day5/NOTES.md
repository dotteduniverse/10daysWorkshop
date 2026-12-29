# Day 5 — Agentic Loop: Planning → Tool Call → Observation → Refinement

> Day 5a: single-agent ReAct loop, built twice (hand-rolled + LangGraph), with 3 tools, step cap, idempotency, and pre/post-execution audit logging.
> Day 5b: multi-agent with CrewAI, single vs multi-agent decision framework, framework comparison.

---

## 1. What we built

| File | What it is | Control flow |
| :--- | :--- | :--- |
| `Day5/agent_react.py` | Hand-rolled ReAct agent over `Day1/rag.py retrieve()` | Explicit `for` loop: Thought → Action → Observation → Refinement |
| `Day5/agent_langgraph.py` | Same agent as a LangGraph `StateGraph` | Explicit graph: `think → route → act → route → think …` |
| `Day5/agent_live.py` | One live Groq smoke test | Same loop, real LLM, capped calls |

**Three tools, same schema in both implementations:**

| Tool | Purpose | When the model should use it |
| :--- | :--- | :--- |
| `search_docs(query, k)` | Wraps `Day1.rag.retrieve()` → clean text chunks with scores | Any policy/rule/eligibility/citation question |
| `calculator(expression)` | Safe arithmetic (whitelist chars, no builtins) | Any numeric computation |
| `lookup(key)` | Static reference table (gst_rate, standard_tier, refund_window_days) | Only when the question names a known reference key |

**Guardrails enforced in code:**

| Guardrail | Mechanism | Where |
| :--- | :--- | :--- |
| Runaway loop | `max_steps` hard cap → `stop_reason="max_steps"` | loop / `route_after_think` |
| Duplicate side effects | Idempotency key = hash(`tool` + canonical `args`); store replays cached result | `IdempotencyStore` |
| Unknown tool | Rejected before execution; observation returned to model | `TOOL_REGISTRY` check |
| Unsafe arithmetic | Character whitelist + `__builtins__` empty | `tool_calculator` |
| Audit | `pre_execution` written **before** tool runs; `post_execution` after | `log_step` |
| Traceability | `trace_id` per run, `step` per iteration | every log line |

---

## 2. How do you prevent runaway loops and unintended actions?

**Runaway loops — four layers, cheapest first:**

1. **Hard step cap (`max_steps`).** Non-negotiable. When hit, `stop_reason="max_steps"`, `answer=null`, the run is logged and surfaced — not silently swallowed. Default 6 for this agent; production default 10–15 depending on task depth. This is the layer that *always* works.
2. **Wall-clock timeout.** `max_steps` bounds iterations, not time. A slow tool (bad API) can still blow a latency budget. Wrap the loop in a deadline; on expiry, stop with `stop_reason="timeout"`.
3. **Token budget.** Every LLM call has `prompt_tokens + completion_tokens`. Track cumulative tokens per trace; stop at a ceiling. Prevents the "it looped 6 times and each prompt grew by the whole history" cost explosion.
4. **Cycle detection.** If the same idempotency key appears more than N times in a trace, stop — the model is stuck repeating a call. Our `IdempotencyStore` already exposes the keys; a counter is one line.

**Unintended actions — separate the read/write boundary:**

- **Read tools** (`search_docs`, `calculator`, `lookup`) are safe to retry and safe to run unattended.
- **Write tools** (send email, create ticket, charge card) must carry an idempotency key **and** be gated by approval (see §3). The model's word alone never executes a write.
- **Least privilege.** The agent gets the minimum tool set for the task. A policy-answering agent does not get a `send_email` tool "just in case." Every tool is an attack surface and a failure mode.
- **Kill switch.** A global flag (env var or config) that short-circuits `node_act` / the tool dispatch to return `"HALTED"` — deployable without a code change. In incident review, "we could stop it in under a minute" is the answer.
- **Observability closes the loop.** Every step is logged with `pre_execution` and `post_execution`. You can reconstruct exactly what ran, in what order, with what latency — which is how you *detect* an unintended action after the fact.

---

## 3. Which actions need human approval, and how do you design that checkpoint?

**Classification (design the boundary before you build the agent):**

| Action class | Example | Approval? | Why |
| :--- | :--- | :--- | :--- |
| Read / retrieve | `search_docs` | No | No side effect, cheap to replay |
| Compute | `calculator` | No | Deterministic, no external state |
| Read external API | `lookup` | No | Read-only, rate-limited |
| Low-value write | add internal note | Audit only, no gate | Reversible, low blast radius |
| High-value write | create ticket, update record | **Yes** | Changes state others see |
| Irreversible / financial | refund, charge, delete | **Yes + idempotency** | Cannot undo; needs accountability |
| External communication | send email / message | **Yes** | Reputation + cannot recall |

**Checkpoint design — the pattern, not a checkbox:**

1. **Pause, don't poll.** When a tool needs approval, the agent emits a `pre_execution` record with `"requires_approval": true` and **stops the loop** — it does not retry. The run is persisted (graph state checkpoint or a pending-actions table) and marked `awaiting_approval`.
2. **Compare-and-set on approval.** Two approvers clicking at once must not both execute. Approval is a state transition `awaiting_approval → approved`, executed exactly once, guarded by a conditional update (version/compare-and-set), not a read-then-write.
3. **Approval binds to the exact call.** The approval carries the idempotency key of the specific tool + args. If the model proposes different args next time, it's a new approval. No blanket "approve all refunds."
4. **Show the human the diff.** The approval UI shows: tool name, exact args, the observation history that led here, and what will change. Approving a blank check is not approval.
5. **Expiry.** Pending approvals expire (e.g. 15 min). An approved action that is never executed does not sit armed forever.
6. **Denial is a first-class outcome.** On denial, write `post_execution` with `"approved": false`, return an observation to the model ("action denied by reviewer"), let it refine or stop. Denial is logged — evidence that the gate was *enforced*, not merely configured.

**The interview one-liner:** *"Reads run unattended; writes are gated by an approval that is bound to a specific call's idempotency key, is compare-and-set so it executes once, and is logged whether approved or denied."*

---

## 4. How do you design tool schemas so the model uses them reliably?

**The rule: optimizing tools is more impactful than optimizing the prompt.** A well-designed tool eliminates a whole class of bad calls before the model even reasons about it.

**Schema rules (each one earned by a real failure mode):**

| Rule | Bad | Good | Failure it prevents |
| :--- | :--- | :--- | :--- |
| **Name = action, not mechanism** | `math_helper` | `calculate_proration` | Model can't infer when to use it |
| **Description = what + WHEN** | "Searches documents" | "Search policy corpus. Use when the question involves policy content, rules, eligibility, or needs a citation." | Missing trigger condition → model never calls it, or calls it for math |
| **Every field typed** | `args: object` | `{"query": {"type": "string"}, "k": {"type": "integer", "default": 4}}` | Malformed args, type coercion guesswork |
| **Constraints stated** | "k is a number" | "k: integer 1–8, default 4" | Out-of-range values |
| **Required fields explicit** | (omitted) | `"required": ["query"]` | Missing args |
| **Enums over free text** | `priority: string` | `priority: enum[low, medium, high]` | Invented values |
| **Return shape predictable** | raw numpy floats | joined text with `[doc_id | score]` headers | Model mis-parses observations, retries unnecessarily |
| **Few tools, distinct jobs** | 12 overlapping tools | 3 tools, no overlap | Model picks the wrong one; tool-choice entropy |

**The description is the trigger.** Most "the model didn't use my tool" bugs are missing *when*, not missing *what*. Write the description as: one sentence what it does + one sentence when to use it (+ when NOT to, if there's a tempting wrong case).

**Validate at the boundary.** The tool wrapper validates args (clamp `k` to 1–8, reject non-whitelist calculator chars) before execution. A tool that defends itself against the model is a tool that survives a bad model.

**Our three schemas** (`TOOLS_SPEC` in `agent_react.py`) follow every row of that table — that's the artifact to point at in the interview.

---

## 5. ReAct loop vs Plan-Execute vs LangGraph state machine

| Dimension | ReAct (hand-rolled) | Plan-Execute | LangGraph state machine |
| :--- | :--- | :--- | :--- |
| **How it works** | Loop: Thought → Action → Observation → Repeat, one step at a time | Model writes a full plan up front, then executes steps (re-plan on failure) | Explicit graph: nodes = steps, edges = control flow, conditional routing |
| **Control flow visibility** | Implicit in the `for` loop | Explicit plan object | Explicit graph edges — inspectable, visualizable |
| **Adaptability** | High — re-decides every step | Low until re-plan; good when plan is stable | Medium — branching encoded in edges; dynamic re-plan is a node you add |
| **Token cost** | Higher — full history to model every step | Lower — plan amortizes reasoning | Medium — depends on graph shape |
| **Debugging** | Read one function | Read the plan + step trace | Read the graph + state transitions; checkpoint/resume |
| **Checkpoint / resume** | None natively — you build it | Plan object is the checkpoint | Native — graph state is the checkpoint boundary |
| **Human-in-the-loop** | Edit the loop body | Insert a step in the plan | Insert an approval node between edges — no loop surgery |
| **Best for** | Linear single-agent, learning, whiteboarding | Well-understood multi-step tasks with stable structure | Branching workflows, approval gates, resumability, audit-heavy compliance |
| **Weakness** | No native checkpoint; unbounded unless capped | Brittle when the world changes mid-task | Framework/version surface area; abstraction tax |

**When to reach for which:**

- **ReAct** — single agent, few tools, short horizon, you want zero abstraction and full whiteboard clarity.
- **Plan-Execute** — the task decomposes cleanly, steps are stable, cost matters (plan once, execute cheaply).
- **LangGraph** — branching, approval gates, checkpointing/resume, or an auditor asking "show me the state machine."

**Our honest position:** we built ReAct and LangGraph on the same tools so we can defend either. In production: LangGraph for anything with branching/approval/resume; hand-rolled ReAct for linear single-agent loops (fewer moving parts, no version risk).

---

## 6. Step limits, max tokens, timeout, kill switch, idempotency keys — the guardrail table

| Guardrail | What it bounds | Where it lives | Failure mode it stops |
| :--- | :--- | :--- | :--- |
| `max_steps` | Iterations | Loop counter / `route_after_think` | Runaway loop, cost blowup |
| Wall-clock timeout | Time per trace | Deadline check each iteration | Hanging tool / slow API |
| Token budget | Cost per trace | Cumulative `prompt+completion` tokens | Growing-history cost explosion |
| Cycle detection | Repeated identical calls | Idempotency-key counter | Model stuck repeating itself |
| Kill switch | Everything, now | Global flag short-circuits tool dispatch | Incident response |
| Idempotency key | Duplicate side effects | Hash(`tool` + canonical `args`) → `IdempotencyStore` | Double refund / double ticket |
| Approval gate | Write actions | Pause at `awaiting_approval`, compare-and-set | Unintended / irreversible action |
| Least privilege | Tool surface | `TOOL_REGISTRY` per agent | Blast radius of a bad decision |

**Idempotency in one paragraph:** the key is a deterministic function of `(tool, args)`. The same call twice in a trace → same key → second call returns the cached observation (`latency_ms: 0.0`, `deduped: true` in the log) instead of re-executing. For write tools, the key is also the dedupe key at the external system (payment API, ticket API), so a retry after a network blip never double-charges. Proven in both `agent_react.py` and `agent_langgraph.py` — see the `calculator:c80b12c5` log lines: `deduped: false` (executed, 0.1 ms) then `deduped: true` (cached, 0.0 ms).

---

## 7. Audit logs — what to record per step for compliance

**The non-negotiable:** a write to external state must be **preceded** by a `pre_execution` record. A denial logged only after execution is no evidence that the denial was enforced.

**Per-step schema (what we actually log):**

| Field | Why it's there |
| :--- | :--- |
| `timestamp` (UTC, ISO) | Timeline reconstruction, ordering across services |
| `trace_id` | Tie every step of one run together; survives across services |
| `step` | Position in the run |
| `record_phase` | `pre_execution` / `post_execution` — the enforcement evidence |
| `event` | `tool_call` / `tool_result` / `final_answer` / `max_steps_reached` / `llm_error` |
| `tool_name` | Which tool, for aggregation and policy checks |
| `args` | Exact inputs — what was asked, not just that something was asked |
| `idempotency_key` | Dedupe proof; links pre/post of the same call |
| `deduped` | Whether this call actually executed or replayed cache |
| `latency_ms` | Per-tool latency; feeds p50/p95 (Day 4 tooling) |
| `observation_length` | Cheap proxy for response size; cost/sanity |
| `answer_length` | Final answer size |
| `error` | On `llm_error` / tool exceptions |
| `approved` / `requires_approval` (Day 8+) | Human-gate evidence |

**Compliance properties to state in the interview:**

- **Pre/post pairing** — every `pre_execution` has a matching `post_execution` by `idempotency_key`; an unpaired `pre` is a crash/incident signal.
- **Tamper-evidence (Day 8 extension)** — chain a `prev_hash` into each record so a deleted/modified line is detectable. Our schema has the fields to add it without restructuring.
- **Retention + access** — audit logs are append-only, retained per policy, and read by compliance, not the agent.
- **PII discipline** — args may contain PII; redact at write time (Day 8 guardrails), not at read time.

---

## 8. Open items carried forward

| Item | Day |
| :--- | :--- |
| `agent_live.py` — one live Groq smoke test (≤10 calls, quota full) | Day 5a |
| `Day5/README.md`, `Day5/interviewQA.md` | Day 5a |
| CrewAI sequential + hierarchical Crew, single vs multi-agent decision framework, framework comparison | Day 5b |
| Tamper-evident audit chain (`prev_hash`) | Day 8 |
| PII redaction at log-write time | Day 8 |
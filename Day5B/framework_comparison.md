# Day 5 — Framework Comparison: Hand-rolled ReAct vs LangGraph vs CrewAI

Measured in this repo, not copied from vendor pages. Every number below comes from a run you did on Days 5a / 5b.

---

## 1. The three implementations

| | Hand-rolled ReAct | LangGraph | CrewAI |
| :--- | :--- | :--- | :--- |
| File | `Day5/agent_react.py` | `Day5/agent_langgraph.py` | `Day5B/crew_sequential_prod.py`, `Day5B/crew_hierarchical.py` |
| Abstraction | none — a `for` loop | state graph: nodes + conditional edges | roles + tasks + process |
| Who owns the control flow | you, line by line | you, as explicit edges | framework (sequential) or a manager agent (hierarchical) |
| Unit of design | iteration | state transition | role / task handoff |
| Tools | 3 (search_docs, calculator, lookup) | same 3 | worker tools / StubLLM |
| Guardrails | `max_steps`, idempotency, unknown-tool reject | same | task guardrail + `max_retries`; manager is its own loop |
| Audit logging | pre/post_execution + trace_id | same | structured `llm_call`/`llm_result` per agent; no pre/post tool pairing built in |
| Checkpoint / resume | none natively | native graph-state boundary | none natively (task outputs only) |
| Human-in-the-loop | edit the loop | insert an approval node between edges | custom guardrail / manager instruction |
| Debugging | read one function | read the graph + state | read the manager's delegation trace |
| Version risk | none | framework/version surface | framework/version surface, plus provider quirks |

---

## 2. Measured numbers (same repo, same day)

| Measurement | Hand-rolled ReAct | LangGraph | CrewAI sequential | CrewAI hierarchical |
| :--- | :--- | :--- | :--- | :--- |
| Steps / iterations | 5 steps, 4 observations | 5 steps, 4 observations | 2 tasks | 2 tasks |
| LLM calls (stub) | scripted 5 responses | scripted 5 responses | 3 calls (researcher 2, writer 1) | researcher 1, writer 1 |
| Guardrail retry proven | n/a | n/a | `researcher_calls: 2` (first rejected) | n/a |
| Idempotency dedupe proven | `calculator:c80b12c5` 0.11 ms → 0.0 ms | same key, same pattern | not built in | not built in |
| Step-cap proof | `max_steps=2` → `stop_reason: max_steps`, `answer: null` | same (`route_after_think`) | `max_iter`/`max_retries` configured | manager `max_iter` configured |
| Wall latency | not measured (mocked) | not measured (mocked) | **~18 s for 3 stub calls** | **10 s (manager auto persona), 15.3 s (explicit manager_agent)** |
| Structured output | raw text observation | raw text observation | `output_pydantic` → `window_days=30 confidence='high'` | manager's prose |
| Determinism | high (scripted) | high (scripted) | high (sequential order fixed) | **low — manager decides the path** |

**Key reading of the latency rows:** the 18 s and 10–15 s are **framework overhead** (prompt scaffolding, telemetry, task bookkeeping, manager LLM calls), not worker LLM time — the workers were stubs that return in microseconds. Framework cost is real and measurable.

---

## 3. The A/B finding that matters: manager persona is the control surface

Same hierarchical crew, same tasks, one variable changed:

| Manager setup | `researcher_calls` | `writer_calls` | What the manager did |
| :--- | :--- | :--- | :--- |
| `manager_llm=` only (CrewAI auto-creates a generic "Crew Manager") | 1 | **0** | delegated research, then **wrote the answer itself** |
| `manager_agent=` with explicit persona: "never write user-facing answers yourself" + `allow_delegation=True` | 1 | **1** | delegated both tasks correctly |

**Interview statement:** *"In hierarchical CrewAI the manager's persona is not decoration — it is the control surface. With the default auto-manager it absorbed the second task; with an explicit 'never write final answers' manager persona it delegated. You hand control to the manager, so you must design the manager."*

**Also measured:** `gpt-oss-20b` emits tool calls even when tools are not declared → Groq 400 `tool_use_failed` (Day 5a live test parked). `llama-3.3-70b-versatile` retired for free tier (404). Free-tier manager model used: `openai/gpt-oss-120b` via `custom_openai=True` + `base_url="https://api.groq.com/openai/v1"`. With `custom_openai=True` CrewAI strips one leading `openai/` prefix — the model string must be `openai/openai/gpt-oss-120b` so Groq receives `openai/gpt-oss-120b`.

---

## 4. When to choose which

| Situation | Choice | Why |
| :--- | :--- | :--- |
| Linear single-agent loop, few tools, short horizon | **Hand-rolled ReAct** | Zero abstraction, full whiteboard clarity, no version risk |
| Branching flow, approval gates, checkpoint/resume, audit-heavy compliance | **LangGraph** | Explicit state machine, native checkpoint boundary, insert an approval node without loop surgery |
| Work decomposes into specialist roles with clear handoffs; fast prototype | **CrewAI sequential** | Role/task scaffolding, deterministic order |
| Routing genuinely depends on task content and cannot be predetermined | **CrewAI hierarchical** | Manager decides — accept nondeterminism, cap `max_iter`, design manager persona |
| Cost-sensitive, many steps | Hand-rolled or Plan-Execute | Framework overhead measured at 10–18 s + token scaffolding per run |

---

## 5. Single-agent vs multi-agent — the decision framework

| Dimension | Single agent | Multi-agent |
| :--- | :--- | :--- |
| Best when | Bounded task, one domain, few tools | Genuinely different domains; permission isolation; independent scaling |
| Tool-choice accuracy | OK with ≤ ~10 tools | Better when each agent sees only its own tool subset |
| Permissions | One context holds all credentials | Least-privilege per agent |
| Debugging | One function / one graph | Orchestrator trace + per-agent traces |
| Token cost | Lower | Higher — manager calls, re-context, handoffs |
| Failure mode | Wrong tool, runaway loop | Manager loop, mis-delegation, compounding error |
| Compounding error | one trajectory | 0.95^15 ≈ 46% reliability over 15 steps |

**Decision rule: single-agent is the default. Multi-agent needs a concrete reason — domain span, permission isolation, or independent scaling. "More advanced" is not a reason.**

**When you do go multi-agent:** step cap on the manager, `allow_delegation=False` on workers (prevents delegation trees), idempotency on every write, pre/post audit logging, and an explicit manager persona.

---

## 6. Spoken one-liners for the interview

| Question | One-liner |
| :--- | :--- |
| LangGraph vs CrewAI? | "LangGraph is a control-flow abstraction — you own every edge. CrewAI is a role-and-task abstraction — you describe roles, the framework or a manager owns the path." |
| Why build all three? | "So I can defend either choice: the hand-rolled loop proves I understand ReAct mechanics; LangGraph proves the framework abstraction and its trade-offs; CrewAI proves role-based orchestration and its costs." |
| What does CrewAI cost you? | "~18 seconds of framework overhead on a 3-call stub crew, and nondeterminism in hierarchical mode — measured, not assumed." |
| How do you prevent runaway loops in an agent framework? | "Same as hand-rolled: `max_iter` on every agent including the manager, `max_retries` on tasks, idempotency on writes, pre/post audit logs, and a kill switch." |
| When multi-agent? | "Only when domain span, permission isolation, or independent scaling genuinely forces it — single agent is the default, and errors compound multiplicatively." |
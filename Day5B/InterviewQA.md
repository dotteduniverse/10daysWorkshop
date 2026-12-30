# Day 5b — Interview Q&A: CrewAI & Multi-Agent (Part A — Sequential)

> Spoken scripts. Read aloud. 30–45 seconds each. Follow-up is what they push on next.

---

## Q1. What is CrewAI, and when do you reach for it vs LangGraph?

**Answer:**
"CrewAI is a role-and-task abstraction for multi-agent systems. You describe who each agent is — role, goal, backstory — and what each task needs. The framework generates the prompts and runs the loop. LangGraph is the opposite bet: you own every edge, the control flow is an explicit graph.

So the choice is about who owns the control flow. LangGraph when the flow is complex, branching, needs checkpointing or approval gates, or an auditor asks to see the state machine. CrewAI when the work decomposes into specialist roles with clear handoffs — a researcher feeding a writer, a triage agent handing to two specialist agents — and I want the role scaffolding without hand-writing the orchestration.

The honest trade-off: CrewAI gives you fast, readable role definitions and loses determinism — the framework owns more of the path. LangGraph gives you determinism and costs you more code."

**Follow-up:** *"Can you do multi-agent in LangGraph?"* → "Yes — supervisor graph, agents as nodes, routing edges. CrewAI is faster to prototype; LangGraph is easier to audit and debug when it goes wrong."

**Follow-up:** *"What's the cost of the CrewAI abstraction?"* → "Measured 18 seconds of framework overhead for a 3-call stub crew — telemetry, prompt scaffolding, task bookkeeping. Real, not free."

---

## Q2. Sequential vs hierarchical process — what's the difference and when do you pick which?

**Answer:**
"Sequential is what it says: tasks run in the order I declare them, each task's output becomes context for the next. Deterministic, easy to debug — I read the task list and I know the path. I assign the agent explicitly on each Task.

Hierarchical adds a manager agent that decides who does what and delegates. It requires a manager_llm or manager_agent — and that manager is the source of nondeterminism. It's right when the routing decision depends on the task content and I can't know it up front. It's wrong when I can write the order myself.

My default is sequential. I move to hierarchical only when the routing genuinely can't be predetermined — and I'd add a max delegation depth and step cap, because a manager agent can loop or mis-delegate just like any other agent."

**Follow-up:** *"What fails in hierarchical?"* → "Manager loops, mis-delegation, token blowup. That's why the first guard I add is a step cap on the manager."

**Follow-up:** *"Can you mix?"* → "Yes — sequential with a hierarchical sub-crew for one task. Complexity goes up fast; usually not worth it unless the sub-routing is real."

---

## Q3. How do you do structured output in CrewAI?

**Answer:**
"Two ways. `output_pydantic` on the Task gives you a Pydantic model — CrewAI forces the model to return JSON matching it and hands back `task.output.pydantic` as a parsed object, not a string. `output_json` does the same with a JSON schema if you don't want a Pydantic class.

The reason I use `output_pydantic` is downstream: the next task or my code gets a typed object — `window_days: int`, `confidence: Literal['high','medium','low']` — instead of parsing prose. Validation is the schema, not a regex.

One gotcha I hit: when a task also has a guardrail, CrewAI may not populate `output.pydantic` before the guardrail runs. So the guardrail has to fall back to parsing `output.raw` with the same Pydantic model — otherwise you get `None` inside the guardrail and a confusing error."

**Follow-up:** *"What if the model returns invalid JSON?"* → "CrewAI retries within max_retry_limit. If it still fails, the task fails — which is the right outcome, not a silently wrong answer."

---

## Q4. How do guardrails work, and what's the gotcha?

**Answer:**
"A guardrail is a function on a Task that runs after the LLM response. It returns a tuple — `(True, result)` to accept, `(False, reason)` to reject and force a retry, up to `max_retries`.

Two things I learned the hard way. First — **the success return cannot be `(True, None)`**. CrewAI raises 'guardrail returned None as result'. The success path must return a non-None value, typically the parsed object. Second — **`from __future__ import annotations` breaks the guardrail annotation check**. CrewAI's Pydantic validator inspects the return annotation eagerly; with postponed annotations it becomes the string `'Tuple[bool, Any]'` and the Task constructor fails with a validation error. Remove the future import and the identical annotation works.

So the guardrail is a validation gate, not a safety net. It catches bad structure and bad values; it doesn't stop a plausible-but-wrong answer — that's what evals are for."

**Follow-up:** *"Where do you put PII redaction — guardrail or tool?"* → "Tool boundary and log-write time. A guardrail that redacts after the model sees it is too late."

---

## Q5. How do you test a CrewAI crew without burning quota?

**Answer:**
"A StubLLM — a `BaseLLM` subclass whose `call` returns scripted responses. The contract that trips people: `call` must accept `from_task`, `from_agent`, `response_model` and `**kwargs`, or CrewAI raises a TypeError on the first LLM call.

With a stub I get determinism: response one is deliberately bad, response two is good. Then I assert — `researcher_calls == 2` proves the guardrail rejected and retried; `writer_calls == 1`; the Pydantic object equals what I expect. Assertions, not eyeballing printed output.

That's the same discipline as Day 5a: fake the LLM for all loop and logic testing, then one live call at the end to prove wiring. The stub exercises every real code path — prompt building, placeholder interpolation, task context, guardrail retry, Pydantic conversion — with zero quota."

**Follow-up:** *"What doesn't the stub test?"* → "Model behavior — tool choice, hallucination, format drift. Those need a live model and an eval set, which is a different test suite."

---

## Numbers to have ready

| Fact | Value |
| :--- | :--- |
| Part A stages | simple → complex (guardrail retry) → prod (assertions, structured logs) |
| Guardrail retry proof | `researcher_calls: 2`, first rejected, second accepted |
| Structured output | `window_days=30 confidence='high'` via `output_pydantic` |
| Framework overhead | ~18s latency for 3 stub calls — CrewAI overhead, not LLM time |
| StubLLM contract | `call` must accept `from_task`, `from_agent`, `response_model`, `**kwargs` |
| Two guardrail gotchas | success return can't be `None`; no `from __future__ import annotations` |

---

# Day 5b — Part B: Hierarchical Crew & Framework Comparison

> Spoken scripts. Read aloud. 30–45 seconds each.

---

## Q6. Sequential vs hierarchical — when do you use each?

**Answer:**
"Sequential when I can write the task order myself — deterministic, every task goes to the agent I assigned, easy to debug. Hierarchical when the routing decision depends on task content and I can't know it up front — a manager agent decides who does what.

I default to sequential. Hierarchical means handing control to a manager, and the manager is itself a ReAct loop — so it needs the same guardrails: `max_iter` on the manager, `allow_delegation=False` on workers so you don't get delegation trees, and observability on every delegation.

I measured the cost of that handover in my repo: same crew, `manager_llm=` gave me `writer_calls: 0` — the auto-manager absorbed the second task and wrote the answer itself. With an explicit `manager_agent=` persona saying 'never write user-facing answers yourself', it delegated correctly, `writer_calls: 1`. So the manager's persona is the control surface — it's not decoration."

**Follow-up:** *"Does the manager reorder tasks?"* → "No — the task list is still walked in order. What the manager controls is who executes each task, not the sequence."

**Follow-up:** *"What fails in hierarchical?"* → "Manager absorbs tasks, mis-delegation, loops, token blowup. First guard I add is `max_iter` on the manager."

---

## Q7. LangGraph vs CrewAI vs hand-rolled — how do you choose?

**Answer:**
"LangGraph is a control-flow abstraction — you own every edge. CrewAI is a role-and-task abstraction — you describe roles and the framework, or a manager, owns the path. Hand-rolled ReAct is neither — it's the loop itself, with zero abstraction.

So: hand-rolled when the loop is linear and I want whiteboard clarity and no version risk. LangGraph when the flow branches, needs checkpoint/resume, approval gates, or an auditor wants to see the state machine. CrewAI when the work decomposes into specialist roles with clear handoffs and I want the role scaffolding fast.

I built all three on the same task so I can defend either choice. And I measured the framework cost: about 18 seconds of overhead for a 3-call stub crew in sequential, 10–15 seconds hierarchical — that's prompt scaffolding, telemetry, task bookkeeping, manager LLM calls. Real, not free."

**Follow-up:** *"Which would you put in production?"* → "LangGraph for anything with branching, approval, or resume. Hand-rolled for a simple linear loop. CrewAI sequential for role-based prototypes where the order is fixed."

**Follow-up:** *"What's the one thing all three must have?"* → "Step caps, idempotency on writes, pre/post audit logs. The framework doesn't give you those — you add them."

---

## Q8. How do you decide single-agent vs multi-agent?

**Answer:**
"Single-agent is the default. Multi-agent needs a concrete reason — one of three: domain span, meaning genuinely different domains with separate tools and prompts; permission isolation, meaning an elevated-credential step must not sit in the same context as read-only reasoning; or independent scaling and failure isolation.

'More advanced' is not a reason. Multi-agent multiplies steps and adds an orchestration layer that can itself fail. If each step is 95% reliable, a 15-step trajectory is about 0.95 to the 15 — roughly 46% reliable. So single-agent first.

And if I do go multi-agent: step cap on the manager, `allow_delegation=False` on workers, idempotency on every write, pre/post audit logging, and an explicit manager persona — I measured that the default manager persona absorbs tasks instead of delegating."

**Follow-up:** *"How many tools before you split?"* → "Tool-choice accuracy degrades as the tool count grows — roughly beyond ten tools with overlapping jobs I'd consider splitting by domain. It's a measurable, not a rule of thumb."

**Follow-up:** *"Routing between agents?"* → "Rules first — more debuggable. LLM routing only when rules get too branchy, and then it needs its own eval."

---

## Q9. What did you learn about LLM providers and model availability?

**Answer:**
"Two lessons, both measured. First — model retirement is real and undocumented. `llama-3.3-70b-versatile` was in the docs, and returned 404 on my free key — Groq retired it for free/developer tiers. Always confirm a model with one call before building a run around it.

Second — provider routing quirks cost time if you don't know them. Groq isn't a native CrewAI provider; the `groq/` prefix routes to LiteLLM, which is quarantined — so I used CrewAI's native OpenAI-compatible path with `custom_openai=True` and Groq's base URL. Then the prefix gotcha: with `custom_openai=True` CrewAI strips one leading `openai/`, so the model string has to be `openai/openai/gpt-oss-120b` for Groq to receive `openai/gpt-oss-120b`.

And the `gpt-oss-20b` quirk — it emits tool calls even when tools are not declared, and Groq rejects with 400 `tool_use_failed`. Workaround is `tool_choice='none'` with tools declared, or switch model. I parked the live smoke test and documented the workaround rather than burning quota fighting it."

**Follow-up:** *"How do you avoid this in production?"* → "Pin the model, one smoke test in CI before deploy, and a provider fallback list. Model availability is an external dependency like any other."

---

## Q10. How do you prevent runaway loops in an agent framework?

**Answer:**
"Same discipline as hand-rolled, translated to the framework's knobs. `max_iter` on every agent including the manager, `max_retries` on tasks, `max_rpm` and `max_execution_time` as rate and wall-clock guards, `allow_delegation=False` on workers to prevent delegation trees, idempotency on every write, and pre/post audit logging — which CrewAI does not give you built in, so I add it in a `BaseLLM` wrapper.

The guardrail is not a loop guard — it validates structure and values, and it retries the model, so it can actually *add* calls. That's why `max_retries` is explicit, not a default."

**Follow-up:** *"What's the kill switch?"* → "A flag that short-circuits tool dispatch and delegation. In CrewAI that's a custom tool wrapper or a task guardrail that rejects. You want it deployable without a code change."

**Follow-up:** *"How do you prove the caps work?"* → "Assertions in a harness, not eyeballing — I set `max_iter` low on a stub crew and asserted the call count, same as the Day 5a `max_steps=2` test."

---

## Numbers to have ready (Part B)

| Fact | Value |
| :--- | :--- |
| Manager A/B | auto-manager `writer_calls: 0` → explicit persona `writer_calls: 1` |
| Sequential latency | ~18 s (3 stub calls, framework overhead) |
| Hierarchical latency | 10 s (auto persona), 15.3 s (explicit `manager_agent`) |
| Manager model | `openai/gpt-oss-120b` via `custom_openai=True`, model string `openai/openai/gpt-oss-120b` |
| Compounding error | 0.95¹⁵ ≈ 46% |
| Delegation rule | `allow_delegation=False` on workers, `True` on manager |
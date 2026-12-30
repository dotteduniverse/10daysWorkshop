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
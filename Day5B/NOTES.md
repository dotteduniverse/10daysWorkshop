# Day 5b — CrewAI & Multi-Agent (Part A: Sequential Crew)

> Part A covers: CrewAI mental model, sequential Crew, structured output, guardrails, StubLLM testing, production-shaped code.
> Part B (owed): hierarchical Crew, single vs multi-agent decision framework, framework comparison table.

---

## 1. What CrewAI is — and what it is not

CrewAI is a **role-and-task abstraction** for multi-agent orchestration. You declare *who* each agent is and *what* each task needs; the framework builds the prompts and runs the loop.

| Framework | Abstraction it bets on | Who owns the control flow |
| :--- | :--- | :--- |
| Hand-rolled ReAct (Day 5a) | None — you write the loop | You, line by line |
| LangGraph (Day 5a) | Graph of nodes + edges | You, as explicit edges |
| **CrewAI (Day 5b)** | **Roles + tasks + process** | **The framework, from your declaration** |

**The interview line:** LangGraph is a *control-flow* abstraction; CrewAI is a *role-and-task* abstraction. Choosing between them is choosing who owns the path.

**What CrewAI is not:** it is not a replacement for guardrails, evals, or observability. It orchestrates; it does not make an agent safe or correct.

---

## 2. The mental model — four objects

| Object | Carries | Notes |
| :--- | :--- | :--- |
| **Agent** | `role`, `goal`, `backstory`, `llm`, `tools`, `max_iter`, `max_rpm`, `max_retry_limit`, `allow_delegation`, `verbose` | The persona scaffold. Backstory is not cosmetic — it shapes the prompt |
| **Task** | `description`, `expected_output`, `agent`, `context`, `output_pydantic` / `output_json`, `guardrail`, `max_retries` | The unit of work and its contract |
| **Crew** | `agents`, `tasks`, `process` | The team + execution strategy |
| **Process** | `Process.sequential` or `Process.hierarchical` | How tasks are sequenced |

**Execution:** `Crew.kickoff()` → tasks run per the process → each task output becomes context for the next → `CrewOutput` returns `.raw`, `.tasks_output`, `.token_usage`, and (with structured output) `.pydantic` / `.json_dict`.

---

## 3. The concept that bridges Day 5a → Day 5b

**A CrewAI Agent is itself a ReAct loop.** Under the hood each agent runs thought → action → observation with tools, bounded by `max_iter`, `max_execution_time`, `max_rpm`, `max_retry_limit`.

So the Day 5a concepts did not disappear — they moved one level down:

| Day 5a concept | CrewAI equivalent |
| :--- | :--- |
| `max_steps` | `max_iter` on the Agent |
| Idempotency / dedupe | Not built in — you add it at the tool boundary |
| Pre/post-execution logging | Not built in — you add it in a `BaseLLM` wrapper or tool wrapper |
| Tool schema design | CrewAI `tools` + docstrings; same "name = action, description = what + when" rule |
| Approval gates | Not built in — hierarchical manager or a custom task guardrail |
| `stop_reason` | CrewAI surfaces errors/exceptions, not a stop reason — you wrap `kickoff()` |

This mapping is the strongest answer to "you used a framework — do you understand what it does?" Yes: it does the same loop, with the loop hidden.

---

## 4. Sequential vs hierarchical

| Dimension | `Process.sequential` | `Process.hierarchical` |
| :--- | :--- | :--- |
| Who assigns tasks | You (`agent=` on each Task) | A manager agent |
| Order | Task list order | Manager decides |
| Extra requirement | None | `manager_llm` or `manager_agent` **must** be set |
| Determinism | High | Lower |
| Debugging | Read the task list | Read the manager's delegation trace |
| Failure modes | Ambiguous description, bad `expected_output` | Manager loops, mis-delegation, token blowup |

**Default is sequential.** Hierarchical is right only when routing genuinely cannot be predetermined — and then it needs the same guardrails as any agent: step cap on the manager, delegation depth limit, observability on delegation.

---

## 5. Structured output

| Mechanism | What you get |
| :--- | :--- |
| `output_pydantic=Model` | `task.output.pydantic` is a parsed Pydantic instance, not a string |
| `output_json=Schema` | JSON-schema forced output, `.json_dict` on the output |

**Why `output_pydantic`:** downstream code gets typed fields (`window_days: int`, `confidence: Literal['high','medium','low']`) instead of prose that needs parsing. The schema *is* the validation.

**Gotcha hit in practice:** when a task also has a `guardrail`, `task.output.pydantic` may not be populated *before* the guardrail runs. The guardrail must fall back to parsing `output.raw` with the same model:

```python
parsed = getattr(output, "pydantic", None)
if not isinstance(parsed, RefundPolicy):
    parsed = RefundPolicy.model_validate_json(output.raw)
---
Without that fallback, the guardrail sees None and the failure message is confusing.

## 6. Guardrails — and the two gotchas that bit

A guardrail is a function attached to a Task, run after the LLM response. Return (True, result) to accept, (False, reason) to reject → CrewAI retries up to max_retries.

Gotcha 1 — success cannot be (True, None).
CrewAI raises: Task guardrail returned None as result. This is not allowed. The success path must return a non-None value — typically the parsed object. return True, parsed.

Gotcha 2 — from __future__ import annotations breaks the guardrail.
CrewAI validates the guardrail's return annotation eagerly at Task construction. With postponed annotations, -> Tuple[bool, Any] becomes the string "Tuple[bool, Any]", and the Pydantic validator fails:

''' text
Value error, If return type is annotated, it must be Tuple[bool, Any]
'''

Fix: remove from __future__ import annotations from the module that defines the guardrail. The identical annotation then works. (Known CrewAI issue; not a Pydantic bug you can config your way around.)

What a guardrail is and is not: it validates structure and values. It does not catch a plausible-but-wrong answer. That is what evals are for.

7. Testing with a StubLLM — the contract
StubLLM(BaseLLM) with call() returning scripted responses. The contract that trips people:

python
def call(self, messages, tools=None, callbacks=None, available_functions=None,
         from_task=None, from_agent=None, response_model=None, **kwargs):
Miss from_task / from_agent / response_model and CrewAI raises TypeError: call() got an unexpected keyword argument 'from_task' on the first LLM call.

What the stub exercises (all real code paths): prompt building, {placeholder} interpolation, task context injection, guardrail retry, Pydantic conversion, task sequencing.

What the stub does not test: model behaviour — tool choice, hallucination, format drift. Those need a live model plus an eval set.

The pattern we used: response 1 deliberately bad → guardrail rejects → response 2 good → accepted. Then assert, don't eyeball:

Assertion	Proves
researcher_calls == 2	guardrail rejected and CrewAI retried
writer_calls == 1	no spurious extra LLM calls
task.output.pydantic == RefundPolicy(30, 'high')	structured output parsed
"30" in result.raw	final answer reached the CrewOutput
That is the Day 4/5a discipline carried forward: assertions in the harness, not printed output you squint at.

8. Production-shaped configuration
Setting	Where	What it bounds
max_iter	Agent	Loop iterations per agent
max_rpm	Agent	Requests per minute
max_retry_limit	Agent	Agent-level retries on failure
max_execution_time	Agent	Wall-clock per agent
max_retries	Task	Guardrail-driven retries
allow_delegation	Agent	Whether it can hand work to others
verbose	Agent/Crew	Framework logging — noisy, off in prod
Defaults vary by version; set them explicitly rather than relying on defaults, and drive them from env (CREW_MAX_ITER etc.) so limits change without a code edit.

Failure path: wrap kickoff() in try/except, log the error with trace_id and latency, return non-zero exit. Do not let a crew failure look like a successful run.

9. Measured numbers
Measurement	Value	Interpretation
Simple sequential crew (2 tasks, 2 stub calls)	completes, RAW correct	baseline wiring works
Complex (guardrail retry)	researcher_calls: 2	rejection → retry proven
Prod harness	assertions_passed: true	assertions, not eyeballing
Latency, 3 stub calls, 2 agents	~18 s	CrewAI framework overhead — telemetry, prompt scaffolding, task bookkeeping. Not LLM time.
Token usage with stub	total_tokens=0	expected — stub reports no usage
The 18-second number is the interview gold. Framework overhead is real and measurable. It is the concrete answer to "what does CrewAI cost you?"

10. Failure modes hit (and fixes)
Failure	Root cause	Fix
Task guardrail returned None as result	guardrail returned (True, None) on success	return (True, parsed) — non-None
Value error, If return type is annotated, it must be Tuple[bool, Any]	from __future__ import annotations stringifies the annotation	remove the future import from that module
TypeError: call() got an unexpected keyword argument 'from_task'	StubLLM signature incomplete	accept from_task, from_agent, response_model, **kwargs
SyntaxWarning: invalid escape sequence '\c'	Windows path in a non-raw docstring	prefix docstring with r
11. Single agent vs multi-agent — the decision framework (preview of Part B)
Dimension	Single agent	Multi-agent
Best when	Bounded task, one domain, few tools	Genuinely different domains, permission isolation, independent scaling
Advantages	Simpler to debug, fewer moving parts, lower token cost	Modular, specialist prompts, least-privilege per agent
Disadvantages	Tool-choice accuracy degrades as tool count grows	Orchestration complexity, harder tracing, compounding error
Failure mode	Wrong tool / runaway loop	Manager loop, mis-delegation, token blowup
The compounding-error point (say this in interviews): if each step is 95% reliable, a 15-step trajectory is roughly 0.95¹⁵ ≈ 46% reliable. Multi-agent multiplies steps and adds an orchestration layer that can itself fail. Single-agent is the default; multi-agent needs a concrete reason — domain span, permission isolation, or independent scaling. Not "it sounds more advanced."

---

# Day 5b — Part B: Hierarchical Crew & Framework Comparison

> Part B covers: hierarchical process, the manager agent, the measured manager-persona A/B finding, provider/routing quirks, and the three-framework comparison.

---

## 1. What changes in hierarchical mode

| | Sequential (Part A) | Hierarchical (Part B) |
| :--- | :--- | :--- |
| `agent=` on Task | **Required** — you assign each task | **Omitted** — the manager assigns |
| Crew requirement | none extra | **`manager_llm` or `manager_agent` must be set** |
| Who owns the path | your task list | the manager agent |

The manager is a CrewAI agent with built-in internal tools (`Delegate work to coworker`, `Ask question to coworker`). At kickoff it reads the task list and the workers' role/goal/backstory, emits delegation tool calls, receives worker outputs as observations, decides next steps, and validates.

**Consequence to state in an interview:** the manager is itself a ReAct loop. It needs the same guardrails as any agent — `max_iter` on the manager, `allow_delegation=False` on workers (prevents delegation trees), and observability on every delegation.

---

## 2. The measured finding — manager persona is the control surface

Same crew, same tasks, one variable changed:

| Manager setup | `researcher_calls` | `writer_calls` | What the manager did |
| :--- | :--- | :--- | :--- |
| `manager_llm=` only (CrewAI auto-creates a generic "Crew Manager") | 1 | **0** | delegated research, then wrote the answer itself |
| `manager_agent=` with explicit persona ("never write user-facing answers yourself") + `allow_delegation=True` | 1 | **1** | delegated both tasks correctly |

**Why it happened:** with `manager_llm=`, CrewAI creates a manager internally with a generic default persona — nothing tells it to delegate the writing rather than do it itself. With `manager_agent=`, the persona explicitly forbids writing final answers and sets `allow_delegation=True` (required for a manager to delegate). 

**Interview statement:** *"In hierarchical CrewAI the manager's persona is not decoration — it is the control surface. The default auto-manager absorbed the second task; an explicit 'never write final answers' manager persona delegated it. You hand control to the manager, so you must design the manager."*

**Note:** in `Process.hierarchical` the task list is still walked in order — what the manager controls is *who executes each task*, not the task order. `_run_hierarchical_process()` calls `_execute_tasks(self.tasks)`. The nondeterminism is in delegation, not sequencing.

---

## 3. Provider / routing quirks hit (and fixes)

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| `Unable to initialize LLM with model 'groq/llama-3.3-70b-versatile' ... LiteLLM fallback package is not installed` | Groq is not a CrewAI native provider; `groq/` is a LiteLLM route. LiteLLM is quarantined — avoid installing it | Use the OpenAI-compatible path: `LLM(model=..., custom_openai=True, base_url="https://api.groq.com/openai/v1", api_key=os.environ["GROQ_API_KEY"])` |
| `The model llama-3.3-70b-versatile does not exist` (404) | Groq retired it for free/developer tiers (enterprise-only now) | Use a free-tier model: `openai/gpt-oss-120b` or `qwen/qwen3.6-27b` |
| `Model gpt-oss-120b not found ... pass the full model_id including any prefixes` | Groq needs the full ID `openai/gpt-oss-120b` | Include the prefix |
| Same 404 after adding the prefix | With `custom_openai=True` CrewAI **strips one leading `openai/`** before sending | Double it: `model="openai/openai/gpt-oss-120b"` → Groq receives `openai/gpt-oss-120b` |
| `400 tool_use_failed: Tool choice is none, but model called a tool` (Day 5a live test) | `gpt-oss-20b` emits tool calls even when tools are not declared; Groq rejects | Declare tools with `tool_choice="none"`, or switch model. Live smoke test parked |

**General lesson:** "free tier" model availability changes without notice — a model can be listed in docs and still 404 on a free key. Always confirm with one call before building a run around it.

---

## 4. Three-framework comparison (summary; full table in `framework_comparison.md`)

| | Hand-rolled ReAct | LangGraph | CrewAI |
| :--- | :--- | :--- | :--- |
| Abstraction | none | control-flow graph | roles + tasks + process |
| Who owns path | you | you (edges) | framework (seq) / manager (hier) |
| Determinism | high | high | high (seq), **low (hier)** |
| Checkpoint / resume | none natively | native | none natively |
| Structured output | manual | manual | `output_pydantic` / `output_json` |
| Measured overhead | none | none (mocked) | **~18 s (seq, 3 stub calls); 10–15 s (hier)** |
| Best for | linear single-agent, whiteboard | branching, approval gates, audit-heavy | role-based prototypes, clear handoffs |

**One-liner:** *"LangGraph is a control-flow abstraction — you own every edge. CrewAI is a role-and-task abstraction — you describe roles and the framework or a manager owns the path. I built all three so I can defend either choice."*

---

## 5. Single-agent vs multi-agent — decision rule

**Single-agent is the default. Multi-agent needs a concrete reason:**

1. **Domain span** — genuinely different domains, separate tool sets and prompts.
2. **Permission isolation** — an elevated-credential step must not sit in the same context as read-only reasoning.
3. **Independent scaling / failure isolation.**

**Not a reason:** "it sounds more advanced."

**Compounding error (say this):** if each step is 95% reliable, a 15-step trajectory is 0.95¹⁵ ≈ 46% reliable. Multi-agent multiplies steps *and* adds an orchestration layer that can itself fail.

**If you do go multi-agent:** step cap on the manager, `allow_delegation=False` on workers, idempotency on every write, pre/post audit logging, explicit manager persona.

---

## 6. Failure modes hit in Part B (and fixes)

| Failure | Root cause | Fix |
| :--- | :--- | :--- |
| `Unable to initialize LLM ... LiteLLM fallback not installed` | non-native provider prefix | `custom_openai=True` + Groq `base_url` |
| 404 model not found (retired) | Groq retired 70b for free tier | `openai/gpt-oss-120b` |
| 404 model not found (prefix) | bare model ID | add `openai/` prefix |
| 404 again after prefix | CrewAI strips one `openai/` with `custom_openai=True` | `openai/openai/gpt-oss-120b` |
| `writer_calls: 0`, manager wrote the answer | auto-created manager has generic persona | `manager_agent=` with explicit "never write final answers" persona + `allow_delegation=True` |

---

## 7. Owed after Day 5b

| Item | Status |
| :--- | :--- |
| `Day5B/README.md` | Owed |
| `Day5B/interviewQA.md` Part B scripts | Owed (next file) |
| Day 5a revisit: LangGraph re-learn pass (theory → concept → simple → complex → prod) | Owed |
| Day 5a revisit: `agent_live.py` — Groq `tool_use_failed` workaround | Owed |
| `Day5/README.md` — regenerate | Owed |
| Day 6 — AWS Bedrock AgentCore | Next day |
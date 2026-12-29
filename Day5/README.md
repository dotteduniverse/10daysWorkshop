---START COPY BELOW---

Day 5 — Agentic Loop: Planning → Tool Call → Observation → Refinement
A single-agent ReAct loop built twice — hand-rolled and LangGraph — over the Day 1 RAG retrieve() function, with three tools, a hard step cap, idempotency dedupe, and pre/post-execution audit logging.

What's in this folder
File	What it is
agent_react.py	Hand-rolled ReAct loop (for loop, messages list). FakeLLM for free repeatable tests; GroqLLM for one live call.
agent_langgraph.py	Same agent as a LangGraph StateGraph (think → route → act → route → think …). Reuses the exact tool + idempotency code from agent_react.py.
agent_live.py	One live Groq smoke test (≤10 calls, quota-aware).
NOTES.md	Depth analysis: runaway loops, approval gates, tool schema design, ReAct vs Plan-Execute vs LangGraph, guardrails, audit log schema.
interviewQA.md	Spoken scripts for the five core interview questions.
agent_logs.jsonl	Runtime log from agent_react.py (gitignored).
agent_langgraph_logs.jsonl	Runtime log from agent_langgraph.py (gitignored).
The three tools
Tool	Purpose	When the model should use it
search_docs(query, k)	Wraps Day1/rag.py retrieve() → clean text chunks with [doc_id | score] headers	Any policy, rule, eligibility, or citation question
calculator(expression)	Safe arithmetic — character whitelist, no builtins	Any numeric computation
lookup(key)	Static reference table (gst_rate, standard_tier, refund_window_days)	Only when the question names a known reference key
How to run
powershell
# Hand-rolled loop, mocked (free, repeatable)
python Day5\agent_react.py

# LangGraph state machine, mocked
python Day5\agent_langgraph.py

# One live Groq call (uses quota — ≤10 calls)
python Day5\agent_live.py
Expected mocked output (both files):

json
{
  "trace_id": "…",
  "stop_reason": "final_answer",
  "steps_used": 5,
  "answer": "Refund window is 30 days; 1200*0.18 = 216.",
  "observations": 4
}
Guardrails enforced in code
Guardrail	Mechanism	Where
Runaway loop	max_steps hard cap → stop_reason="max_steps", answer=null	loop / route_after_think
Duplicate side effects	Idempotency key = hash(tool + canonical args); IdempotencyStore replays cached result	IdempotencyStore
Unknown tool	Rejected before execution; observation returned to model	TOOL_REGISTRY check
Unsafe arithmetic	Character whitelist + __builtins__ empty	tool_calculator
Audit	pre_execution written before tool runs; post_execution after	log_step
Traceability	trace_id per run, step per iteration	every log line
Verified behavior (log evidence)
Step cap fires visibly. With max_steps=2 on a 4-step task:

json
{"stop_reason": "max_steps", "steps_used": 2, "answer": null, "observations": 2}
Idempotency dedupes. Same calculator call twice → same key calculator:c80b12c5:

Phase	Step	deduped	latency_ms
pre_execution	3	false	—
post_execution	3	—	0.1
pre_execution	4	true	—
post_execution	4	—	0.0
One execution, one cached replay — proven in both agent_react.py and agent_langgraph.py.

Hand-rolled loop vs LangGraph — the trade-off
Dimension	agent_react.py	agent_langgraph.py
Control flow	for loop, implicit in the function body	Explicit graph: nodes + conditional edges
Debugging	Read one function	Read the graph + state transitions
Checkpoint / resume	None natively — you build it	Native graph-state checkpoint boundary
Human-in-the-loop	Edit the loop body	Insert an approval node between edges
Visualization	None	graph.get_graph().draw_mermaid()
Abstraction tax	Zero	Framework/version surface area
Best for	Linear single-agent, whiteboarding, learning	Branching, approval gates, resumability, audit-heavy compliance
Both produce identical behavior on the same scripted input — same steps, same observations, same dedupe pattern. That's the point: the framework is a control-flow choice, not a capability upgrade.

What's next (Day 5b)
CrewAI sequential Crew (researcher + analyst) and hierarchical comparison

Single-agent vs multi-agent decision framework

Framework comparison table (LangGraph vs CrewAI: token cost, latency, complexity)

Day5b/NOTES.md + Day5b/interviewQA.md

Environment
Windows, PowerShell, .venv (Python 3.13), repo root D:\projects\AIML\10daysWorkshop

LLM: Groq openai/gpt-oss-20b (free tier 100 RPD — mocked by default, live only on explicit --live / agent_live.py)

Embeddings: local BAAI/bge-small-en-v1.5 (via Day 1's embed())

LangChain 1.x (langchain_core paths), LangGraph installed

Vectors: in-memory numpy (no ChromaDB)
---END COPY ABOVE---
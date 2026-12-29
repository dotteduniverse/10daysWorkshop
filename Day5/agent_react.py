"""
Day5/agent_react.py
Hand-rolled ReAct agent loop over Day1/rag.py retrieve().

Design goals (interview-defensible):
  - Explicit Thought -> Action -> Observation -> Refinement states (no hidden magic)
  - Three tools with strict schemas: search_docs, calculator, lookup
  - Hard step cap (max_steps) -> prevents runaway loops
  - Idempotency key per tool call -> dedupes repeat write-like calls
  - Step logging: trace_id, step, tool_name, record_phase, latency_ms
  - FakeLLM for free, repeatable loop testing; one live Groq call at the end

Run:
    python Day5/agent_react.py            # mocked (default)
    python Day5/agent_react.py --live     # one real Groq call (quota!)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

# --- make Day1 importable from repo root -------------------------------------
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from Day1.rag import retrieve  # returns List[Tuple[float, dict]]


# =============================================================================
# 1. LOGGING  (extend Day4 schema: step, tool_name, trace_id, record_phase)
# =============================================================================

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent_logs.jsonl")


def log_step(entry: Dict[str, Any]) -> None:
    """Append one JSON line. pre_execution and post_execution both land here."""
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def _base_log(trace_id: str, step: int, record_phase: str) -> Dict[str, Any]:
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trace_id": trace_id,
        "step": step,
        "record_phase": record_phase,  # pre_execution | post_execution
    }


# =============================================================================
# 2. TOOL SCHEMAS  (name = action, description = what + WHEN to use, typed args)
# =============================================================================

TOOLS_SPEC = [
    {
        "name": "search_docs",
        "description": (
            "Search the policy document corpus for passages relevant to the question. "
            "Use this whenever the user asks about policy content, rules, refunds, "
            "eligibility, or anything that needs a citation from the documents."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural-language search query."},
                "k": {"type": "integer", "description": "Number of chunks to return (1-8).", "default": 4},
            },
            "required": ["query"],
        },
    },
    {
        "name": "calculator",
        "description": (
            "Evaluate a basic arithmetic expression (+, -, *, /, parentheses). "
            "Use this whenever the user asks for a numeric computation; do NOT do math in your head."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {"type": "string", "description": "e.g. '(1200 * 0.18) + 50'"},
            },
            "required": ["expression"],
        },
    },
    {
        "name": "lookup",
        "description": (
            "Look up a static reference value by key (e.g. a tax rate or a service tier). "
            "Use this only when the question names a known reference key; otherwise use search_docs."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Reference key to look up."},
            },
            "required": ["key"],
        },
    },
]


# =============================================================================
# 3. TOOL IMPLEMENTATIONS
# =============================================================================

_LOOKUP_TABLE = {
    "gst_rate": 0.18,
    "standard_tier": "Silver",
    "refund_window_days": 30,
}


def tool_search_docs(query: str, k: int = 4) -> str:
    """Wrap Day1.retrieve() -> clean text for the LLM."""
    k = max(1, min(int(k), 8))
    results = retrieve(query, k=k)
    if not results:
        return "NO_RESULTS: the corpus returned nothing for this query."
    parts = []
    for score, chunk in results:
        text = chunk.get("text", "") if isinstance(chunk, dict) else str(chunk)
        doc_id = chunk.get("doc_id", "unknown") if isinstance(chunk, dict) else "unknown"
        parts.append(f"[{doc_id} | score={score:.3f}]\n{text.strip()}")
    return "\n\n---\n\n".join(parts)


def tool_calculator(expression: str) -> str:
    """Safe arithmetic only — no names, no calls, no attributes."""
    allowed = set("0123456789+-*/(). %")
    if not set(expression) <= allowed:
        return f"ERROR: expression contains disallowed characters: {expression!r}"
    try:
        # eval on a character whitelist is acceptable for a demo; note the limit in NOTES
        value = eval(expression, {"__builtins__": {}}, {})  # noqa: S307
        return str(value)
    except Exception as e:  # noqa: BLE001
        return f"ERROR: could not evaluate {expression!r}: {e}"


def tool_lookup(key: str) -> str:
    if key in _LOOKUP_TABLE:
        return json.dumps({"key": key, "value": _LOOKUP_TABLE[key]})
    return f"NOT_FOUND: no reference entry for key {key!r}. Available: {sorted(_LOOKUP_TABLE)}"


TOOL_REGISTRY: Dict[str, Callable[..., str]] = {
    "search_docs": tool_search_docs,
    "calculator": tool_calculator,
    "lookup": tool_lookup,
}


# =============================================================================
# 4. IDEMPOTENCY  (stable key per validated call; dedupe repeats)
# =============================================================================

def make_idempotency_key(tool_name: str, args: Dict[str, Any]) -> str:
    """Stable for the same (tool, args). Same call twice -> same key -> deduped."""
    canonical = json.dumps({"tool": tool_name, "args": args}, sort_keys=True)
    return f"{tool_name}:{hash(canonical) & 0xFFFFFFFF:08x}"


@dataclass
class IdempotencyStore:
    seen: Dict[str, str] = field(default_factory=dict)  # key -> cached result

    def get(self, key: str) -> Optional[str]:
        return self.seen.get(key)

    def put(self, key: str, result: str) -> None:
        self.seen[key] = result


# =============================================================================
# 5. LLM INTERFACE  (FakeLLM for tests, GroqLLM for the single live call)
# =============================================================================

@dataclass
class ToolCall:
    name: str
    args: Dict[str, Any]


@dataclass
class LLMResponse:
    thought: str
    tool_call: Optional[ToolCall] = None
    final_answer: Optional[str] = None


class FakeLLM:
    """Scripted responses. Returns them in order; raises if the script runs dry."""

    def __init__(self, script: List[LLMResponse]):
        self._script = list(script)
        self._i = 0

    def invoke(self, messages: List[Dict[str, Any]]) -> LLMResponse:
        if self._i >= len(self._script):
            raise RuntimeError("FakeLLM script exhausted — agent looped more than scripted.")
        resp = self._script[self._i]
        self._i += 1
        return resp


class GroqLLM:
    """One-shot live call. Kept minimal on purpose — quota is scarce."""

    def __init__(self, model: str = "openai/gpt-oss-20b"):
        from langchain_groq import ChatGroq
        from langchain_core.messages import HumanMessage, SystemMessage

        self._llm = ChatGroq(model=model, temperature=0, max_retries=0)
        self._llm_with_tools = self._llm.bind_tools(
            [{"type": "function", "function": t} for t in TOOLS_SPEC],
            tool_choice="auto",
        )
        self._SystemMessage = SystemMessage
        self._HumanMessage = HumanMessage
        self._model = model

    def invoke(self, messages: List[Dict[str, Any]]) -> LLMResponse:
        lc_msgs = []
        for m in messages:
            if m["role"] == "system":
                lc_msgs.append(self._SystemMessage(content=m["content"]))
            else:
                lc_msgs.append(self._HumanMessage(content=m["content"]))
        #msg = self._llm.invoke(lc_msgs)
        msg = self._llm_with_tools.invoke(lc_msgs) 
        if getattr(msg, "tool_calls", None):
            tc = msg.tool_calls[0]
            return LLMResponse(
                thought="(live)",
                tool_call=ToolCall(name=tc["name"], args=tc.get("args", {})),
            )
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        # Minimal parsing: expect the model to answer directly in this live smoke test.
        return LLMResponse(thought="(live)", final_answer=content.strip())


# =============================================================================
# 6. THE AGENT LOOP  (Thought -> Action -> Observation -> Refinement)
# =============================================================================

SYSTEM_PROMPT = (
    "You are a policy assistant. At each step respond with JSON only, one of:\n"
    '  {"thought": "...", "tool_call": {"name": "...", "args": {...}}}\n'
    '  {"thought": "...", "final_answer": "..."}\n'
    f"Available tools:\n{json.dumps(TOOLS_SPEC, indent=2)}"
)


@dataclass
class AgentResult:
    trace_id: str
    answer: Optional[str]
    steps_used: int
    stop_reason: str  # "final_answer" | "max_steps" | "error"
    observations: List[Dict[str, Any]] = field(default_factory=list)


def run_agent(
    question: str,
    llm: Any,
    max_steps: int = 6,
    trace_id: Optional[str] = None,
) -> AgentResult:
    trace_id = trace_id or uuid.uuid4().hex[:12]
    idem = IdempotencyStore()
    messages: List[Dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    observations: List[Dict[str, Any]] = []

    for step in range(1, max_steps + 1):
        try:
            resp: LLMResponse = llm.invoke(messages)
        except Exception as e:  # noqa: BLE001
            log_step({**_base_log(trace_id, step, "post_execution"),
                      "event": "llm_error", "error": str(e)})
            return AgentResult(trace_id, None, step, "error", observations)

        if resp.final_answer is not None:
            log_step({**_base_log(trace_id, step, "post_execution"),
                      "event": "final_answer", "answer_length": len(resp.final_answer)})
            return AgentResult(trace_id, resp.final_answer, step, "final_answer", observations)

        if resp.tool_call is None:
            log_step({**_base_log(trace_id, step, "post_execution"),
                      "event": "no_tool_no_answer"})
            continue

        tc = resp.tool_call
        if tc.name not in TOOL_REGISTRY:
            obs = f"ERROR: unknown tool {tc.name!r}. Valid: {sorted(TOOL_REGISTRY)}"
            observations.append({"step": step, "tool": tc.name, "observation": obs})
            messages.append({"role": "assistant", "content": resp.thought or ""})
            messages.append({"role": "user", "content": f"Observation: {obs}"})
            continue

        idem_key = make_idempotency_key(tc.name, tc.args)
        cached = idem.get(idem_key)

        # pre_execution record — BEFORE the tool runs
        log_step({**_base_log(trace_id, step, "pre_execution"),
                  "event": "tool_call", "tool_name": tc.name,
                  "args": tc.args, "idempotency_key": idem_key,
                  "deduped": cached is not None})

        if cached is not None:
            obs = cached
            latency_ms = 0.0
        else:
            t0 = time.perf_counter()
            try:
                obs = TOOL_REGISTRY[tc.name](**tc.args)
            except Exception as e:  # noqa: BLE001
                obs = f"ERROR: tool {tc.name} raised: {e}"
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            idem.put(idem_key, obs)

        # post_execution record — AFTER the tool runs
        log_step({**_base_log(trace_id, step, "post_execution"),
                  "event": "tool_result", "tool_name": tc.name,
                  "latency_ms": latency_ms, "observation_length": len(obs),
                  "idempotency_key": idem_key})

        observations.append({"step": step, "tool": tc.name, "observation": obs})
        messages.append({"role": "assistant", "content": resp.thought or ""})
        messages.append({"role": "user", "content": f"Observation: {obs}"})

    log_step({**_base_log(trace_id, max_steps, "post_execution"),
              "event": "max_steps_reached"})
    return AgentResult(trace_id, None, max_steps, "max_steps", observations)


# =============================================================================
# 7. DEMO  (mocked by default; --live does ONE real Groq call)
# =============================================================================

def _demo_mock() -> None:
    question = "What is the refund window and what does 1200 * 0.18 equal?"
    script = [
        LLMResponse(thought="Need policy facts.", tool_call=ToolCall("search_docs", {"query": "refund window", "k": 3})),
        LLMResponse(thought="Get GST rate.", tool_call=ToolCall("lookup", {"key": "gst_rate"})),
        LLMResponse(thought="Compute 1200 * 0.18.", tool_call=ToolCall("calculator", {"expression": "1200 * 0.18"})),
        LLMResponse(thought="Repeat the same calculation to double-check.", tool_call=ToolCall("calculator", {"expression": "1200 * 0.18"})),
        LLMResponse(thought="Done.", final_answer="Refund window is 30 days; 1200*0.18 = 216."),
    ]
    result = run_agent(question, FakeLLM(script), max_steps=6)
    print(json.dumps({
        "trace_id": result.trace_id,
        "stop_reason": result.stop_reason,
        "steps_used": result.steps_used,
        "answer": result.answer,
        "observations": len(result.observations),
    }, indent=2))


def _demo_live() -> None:
    question = "What is the refund window?"
    result = run_agent(question, GroqLLM(), max_steps=2)
    print(json.dumps({
        "trace_id": result.trace_id,
        "stop_reason": result.stop_reason,
        "steps_used": result.steps_used,
        "answer": result.answer,
    }, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--live", action="store_true", help="ONE real Groq call (uses quota)")
    args = p.parse_args()
    if args.live:
        _demo_live()
    else:
        _demo_mock()
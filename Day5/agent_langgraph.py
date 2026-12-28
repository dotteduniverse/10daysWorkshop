"""
Day5/agent_langgraph.py
Same agent as agent_react.py, expressed as a LangGraph StateGraph.

Why both files exist:
  - agent_react.py      -> proves you understand ReAct mechanics (for-loop, messages list)
  - agent_langgraph.py  -> proves you know the framework abstraction + trade-offs
Interview answer: "LangGraph makes control flow explicit as a graph; the hand-rolled
loop makes the mechanics explicit. I built both so I can defend either choice."

Run:
    python Day5/agent_langgraph.py
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, TypedDict

# --- make Day1 importable ----------------------------------------------------
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# Reuse the exact tool implementations + idempotency from agent_react.py
# so the ONLY difference between the two files is the control flow.
from Day5.agent_react import (
    TOOLS_SPEC,
    TOOL_REGISTRY,
    IdempotencyStore,
    make_idempotency_key,
    tool_search_docs,
    tool_calculator,
    tool_lookup,
)

from langgraph.graph import StateGraph, END


# =============================================================================
# 1. LOGGING  (identical schema to agent_react.py)
# =============================================================================

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent_langgraph_logs.jsonl")


def log_step(entry: Dict[str, Any]) -> None:
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def _base_log(trace_id: str, step: int, record_phase: str) -> Dict[str, Any]:
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trace_id": trace_id,
        "step": step,
        "record_phase": record_phase,
    }


# =============================================================================
# 2. GRAPH STATE
# =============================================================================

class AgentState(TypedDict, total=False):
    question: str
    trace_id: str
    step: int
    max_steps: int
    messages: List[Dict[str, Any]]
    observations: List[Dict[str, Any]]
    idem: IdempotencyStore
    answer: Optional[str]
    stop_reason: Optional[str]
    pending_tool: Optional[Dict[str, Any]]   # {"name":..., "args":...}
    pending_thought: str
    llm:any


# =============================================================================
# 3. NODES
# =============================================================================

def node_think(state: AgentState) -> AgentState:
    """Call the LLM once. Decide: tool call or final answer."""
    step = state.get("step", 0) + 1
    llm = state["llm"]  # type: ignore[typeddict-item]
    try:
        resp = llm.invoke(state["messages"])
    except Exception as e:  # noqa: BLE001
        log_step({**_base_log(state["trace_id"], step, "post_execution"),
                  "event": "llm_error", "error": str(e)})
        return {**state, "step": step, "stop_reason": "error", "answer": None}

    if resp.final_answer is not None:
        log_step({**_base_log(state["trace_id"], step, "post_execution"),
                  "event": "final_answer", "answer_length": len(resp.final_answer)})
        return {**state, "step": step, "answer": resp.final_answer,
                "stop_reason": "final_answer", "pending_tool": None,
                "pending_thought": resp.thought or ""}

    if resp.tool_call is None:
        log_step({**_base_log(state["trace_id"], step, "post_execution"),
                  "event": "no_tool_no_answer"})
        return {**state, "step": step, "pending_tool": None,
                "pending_thought": resp.thought or ""}

    return {**state, "step": step,
            "pending_tool": {"name": resp.tool_call.name, "args": resp.tool_call.args},
            "pending_thought": resp.thought or ""}


def node_act(state: AgentState) -> AgentState:
    """Execute the pending tool (or replay cached result). Append observation."""
    step = state["step"]
    tc = state["pending_tool"]
    idem: IdempotencyStore = state["idem"]
    messages = list(state["messages"])
    observations = list(state["observations"])

    assert tc is not None
    name, args = tc["name"], tc["args"]

    if name not in TOOL_REGISTRY:
        obs = f"ERROR: unknown tool {name!r}. Valid: {sorted(TOOL_REGISTRY)}"
        log_step({**_base_log(state["trace_id"], step, "post_execution"),
                  "event": "unknown_tool", "tool_name": name})
    else:
        idem_key = make_idempotency_key(name, args)
        cached = idem.get(idem_key)

        log_step({**_base_log(state["trace_id"], step, "pre_execution"),
                  "event": "tool_call", "tool_name": name, "args": args,
                  "idempotency_key": idem_key, "deduped": cached is not None})

        if cached is not None:
            obs, latency_ms = cached, 0.0
        else:
            t0 = time.perf_counter()
            try:
                obs = TOOL_REGISTRY[name](**args)
            except Exception as e:  # noqa: BLE001
                obs = f"ERROR: tool {name} raised: {e}"
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            idem.put(idem_key, obs)

        log_step({**_base_log(state["trace_id"], step, "post_execution"),
                  "event": "tool_result", "tool_name": name,
                  "latency_ms": latency_ms, "observation_length": len(obs),
                  "idempotency_key": idem_key})

    observations.append({"step": step, "tool": name, "observation": obs})
    messages.append({"role": "assistant", "content": state.get("pending_thought", "")})
    messages.append({"role": "user", "content": f"Observation: {obs}"})

    return {**state, "messages": messages, "observations": observations,
            "pending_tool": None}


def node_stop(state: AgentState) -> AgentState:
    """Terminal node for max_steps. Logs and returns."""
    log_step({**_base_log(state["trace_id"], state["step"], "post_execution"),
              "event": "max_steps_reached"})
    return {**state, "answer": None, "stop_reason": "max_steps"}


# =============================================================================
# 4. CONDITIONAL EDGE  (this is LangGraph's control flow — explicit + auditable)
# =============================================================================

def route_after_think(state: AgentState) -> str:
    if state.get("stop_reason") == "final_answer":
        return "end"
    if state.get("stop_reason") == "error":
        return "end"
    if state.get("pending_tool") is not None:
        return "act"
    # no tool, no answer -> loop again if under cap
    if state.get("step", 0) >= state.get("max_steps", 6):
        return "stop"
    return "think"


def route_after_act(state: AgentState) -> str:
    if state.get("step", 0) >= state.get("max_steps", 6):
        return "stop"
    return "think"


# =============================================================================
# 5. BUILD THE GRAPH
# =============================================================================

def build_graph():
    g = StateGraph(AgentState)
    g.add_node("think", node_think)
    g.add_node("act", node_act)
    g.add_node("stop", node_stop)

    g.set_entry_point("think")
    g.add_conditional_edges("think", route_after_think,
                            {"act": "act", "think": "think", "stop": "stop", "end": END})
    g.add_conditional_edges("act", route_after_act, {"think": "think", "stop": "stop"})
    g.add_edge("stop", END)
    return g.compile()


# =============================================================================
# 6. RUNNER
# =============================================================================

def run_agent_graph(question: str, llm: Any, max_steps: int = 6) -> Dict[str, Any]:
    trace_id = uuid.uuid4().hex[:12]
    graph = build_graph()
    initial: AgentState = {
        "question": question,
        "trace_id": trace_id,
        "step": 0,
        "max_steps": max_steps,
        "messages": [
            {"role": "system", "content": (
                "You are a policy assistant. At each step respond with JSON only, one of:\n"
                '  {"thought": "...", "tool_call": {"name": "...", "args": {...}}}\n'
                '  {"thought": "...", "final_answer": "..."}\n'
                f"Available tools:\n{json.dumps(TOOLS_SPEC, indent=2)}"
            )},
            {"role": "user", "content": question},
        ],
        "observations": [],
        "idem": IdempotencyStore(),
        "answer": None,
        "stop_reason": None,
    }
    final = graph.invoke({**initial, "llm": llm})
    return {
        "trace_id": trace_id,
        "stop_reason": final.get("stop_reason"),
        "steps_used": final.get("step"),
        "answer": final.get("answer"),
        "observations": len(final.get("observations", [])),
    }


# =============================================================================
# 7. DEMO  (same script as agent_react.py, including the repeat-calculator call)
# =============================================================================

if __name__ == "__main__":
    from Day5.agent_react import FakeLLM, LLMResponse, ToolCall

    question = "What is the refund window and what does 1200 * 0.18 equal?"
    script = [
        LLMResponse(thought="Need policy facts.",
                    tool_call=ToolCall("search_docs", {"query": "refund window", "k": 3})),
        LLMResponse(thought="Get GST rate.",
                    tool_call=ToolCall("lookup", {"key": "gst_rate"})),
        LLMResponse(thought="Compute 1200 * 0.18.",
                    tool_call=ToolCall("calculator", {"expression": "1200 * 0.18"})),
        LLMResponse(thought="Repeat to double-check.",
                    tool_call=ToolCall("calculator", {"expression": "1200 * 0.18"})),
        LLMResponse(thought="Done.", final_answer="Refund window is 30 days; 1200*0.18 = 216."),
    ]
    result = run_agent_graph(question, FakeLLM(script), max_steps=6)
    print(json.dumps(result, indent=2))
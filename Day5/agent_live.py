"""
Day5/agent_live.py
Live Groq smoke test: real LLM -> tool call -> tool execution -> observation -> real LLM -> final answer.

Makes exactly TWO live Groq calls (one tool-selection, one final answer).
Proves the full agent round trip against the real model, not just auth.

Run:
    python Day5/agent_live.py
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from Day5.agent_react import (
    GroqLLM,
    SYSTEM_PROMPT,
    TOOL_REGISTRY,
    make_idempotency_key,
)

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent_live_logs.jsonl")


def log(entry: Dict[str, Any]) -> None:
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def base(trace_id: str, step: int, phase: str) -> Dict[str, Any]:
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trace_id": trace_id,
        "step": step,
        "record_phase": phase,
    }


def main() -> None:
    trace_id = uuid.uuid4().hex[:12]
    question = "What is the refund window and what is 1200 * 0.18?"

    messages: List[Dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]

    llm = GroqLLM()

    # ---- LLM call 1: tool selection -----------------------------------------
    log({**base(trace_id, 1, "pre_execution"), "event": "live_llm_call", "call": 1})
    t0 = time.perf_counter()
    try:
        resp = llm.invoke(messages)
    except Exception as e:  # noqa: BLE001
        log({**base(trace_id, 1, "post_execution"), "event": "live_llm_error",
             "latency_ms": round((time.perf_counter() - t0) * 1000, 2), "error": str(e)})
        print(json.dumps({"trace_id": trace_id, "error": str(e)}, indent=2))
        sys.exit(1)
    latency1 = round((time.perf_counter() - t0) * 1000, 2)
    log({**base(trace_id, 1, "post_execution"), "event": "live_llm_result",
         "call": 1, "latency_ms": latency1,
         "has_tool_call": resp.tool_call is not None})

    if resp.tool_call is None:
        # Model answered directly — no tool round trip needed.
        print(json.dumps({"trace_id": trace_id, "latency_ms": latency1,
                          "steps": 1, "answer": resp.final_answer}, indent=2))
        return

    # ---- execute the tool ----------------------------------------------------
    tc = resp.tool_call
    idem_key = make_idempotency_key(tc.name, tc.args)
    log({**base(trace_id, 2, "pre_execution"), "event": "tool_call",
         "tool_name": tc.name, "args": tc.args, "idempotency_key": idem_key})

    if tc.name not in TOOL_REGISTRY:
        obs = f"ERROR: unknown tool {tc.name!r}. Valid: {sorted(TOOL_REGISTRY)}"
    else:
        try:
            obs = TOOL_REGISTRY[tc.name](**tc.args)
        except Exception as e:  # noqa: BLE001
            obs = f"ERROR: tool {tc.name} raised: {e}"

    log({**base(trace_id, 2, "post_execution"), "event": "tool_result",
         "tool_name": tc.name, "observation_length": len(obs),
         "idempotency_key": idem_key})

    messages.append({"role": "assistant", "content": resp.thought or ""})
    messages.append({"role": "user", "content": f"Observation: {obs}"})

        # ---- LLM call 2: final answer (NO tools bound -> model must answer) -----
    log({**base(trace_id, 3, "pre_execution"), "event": "live_llm_call", "call": 2})
    t1 = time.perf_counter()
    from langchain_groq import ChatGroq
    from langchain_core.messages import HumanMessage, SystemMessage

    plain_llm = ChatGroq(model="openai/gpt-oss-20b", temperature=0, max_retries=0)
    #lc_msgs = []
    lc_msgs = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": (
            f"Question: {question}\n\n"
            f"Tool result ({tc.name}): {obs}\n\n"
            "Based on the above, answer the question directly in plain text."
        )},
    ]
    for m in messages:
        if m["role"] == "system":
            lc_msgs.append(SystemMessage(content=m["content"]))
        else:
            lc_msgs.append(HumanMessage(content=m["content"]))

    try:
        msg2 = plain_llm.invoke(lc_msgs)   # no tools bound -> must answer
    except Exception as e:  # noqa: BLE001
        log({**base(trace_id, 3, "post_execution"), "event": "live_llm_error",
             "latency_ms": round((time.perf_counter() - t1) * 1000, 2), "error": str(e)})
        print(json.dumps({"trace_id": trace_id, "error": str(e)}, indent=2))
        sys.exit(1)
    latency2 = round((time.perf_counter() - t1) * 1000, 2)
    answer2 = msg2.content if isinstance(msg2.content, str) else str(msg2.content)
    answer2 = answer2.strip()

    log({**base(trace_id, 3, "post_execution"), "event": "live_llm_result",
         "call": 2, "latency_ms": latency2, "answer_length": len(answer2)})

    print(json.dumps({
        "trace_id": trace_id,
        "tool_called": tc.name,
        "latency_ms_call1": latency1,
        "latency_ms_call2": latency2,
        "steps": 3,
        "answer": answer2,
    }, indent=2))

if __name__ == "__main__":
    main()
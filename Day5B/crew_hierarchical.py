r"""
Day5B/crew_hierarchical.py
Part B: Hierarchical Crew — manager agent decides delegation.

Key differences from sequential:
  - No `agent=` on Task — the manager assigns who does what
  - Crew requires `manager_llm` (or `manager_agent`)
  - Process.hierarchical
  - The manager emits CrewAI's internal "Delegate work to coworker" tool calls

Testing split (pragmatic, documented):
  - Manager: real Groq LLM (llama-3.3-70b-versatile) — needs real tool calling, ~4-6 calls
  - Workers: StubLLM — deterministic outputs, zero quota

Why not stub the manager: the manager must emit tool calls to delegate;
BaseLLM stubs return plain strings, and scripting ReAct-format delegation
text is fragile and teaches CrewAI internals, not agent architecture.

Requires GROQ_API_KEY in env.

Run:
    python Day5B\crew_hierarchical.py
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from crewai import Agent, Task, Crew, Process, BaseLLM, LLM
import numpy as np
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

TRACE_ID = uuid.uuid4().hex[:12]
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "crew_hierarchical_logs.jsonl")


def log(event: str, **fields: Any) -> None:
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trace_id": TRACE_ID,
        "event": event,
        **fields,
    }
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str) + "\n")


# ---------------------------------------------------------------------------
# Worker StubLLM — deterministic leaf outputs
# ---------------------------------------------------------------------------
class StubLLM(BaseLLM):
    model: str = "stub"

    def __init__(self, responses: List[str], name: str):
        super().__init__(model="stub")
        self._responses = list(responses)
        self._name = name
        self.calls = 0

    def call(
        self,
        messages,
        tools=None,
        callbacks=None,
        available_functions=None,
        from_task=None,
        from_agent=None,
        response_model=None,
        **kwargs,
    ):
        self.calls += 1
        log("worker_llm_call", worker=self._name, call_number=self.calls)
        return self._responses.pop(0) if self._responses else "STUB: exhausted"


# ---------------------------------------------------------------------------
# Manager LLM — real Groq model (needs tool calling to delegate)
# ---------------------------------------------------------------------------
#manager_llm = LLM(model="groq/llama-3.3-70b-versatile", temperature=0)
manager_llm = LLM(
    model="openai/openai/gpt-oss-120b",   # CrewAI strips one openai/ → Groq gets "openai/gpt-oss-120b"
    custom_openai=True,
    base_url="https://api.groq.com/openai/v1",
    api_key=os.environ["GROQ_API_KEY"],
    temperature=0,
)


# ---------------------------------------------------------------------------
# Workers — no agent= on tasks; the manager assigns
# ---------------------------------------------------------------------------
researcher_stub = StubLLM(
    ["REFUND_WINDOW: 30 days", "REFUND_WINDOW: 30 days", "REFUND_WINDOW: 30 days"],
    name="researcher",
)
writer_stub = StubLLM(
    ["The refund window is 30 days."] * 3,
    name="writer",
)
manager = Agent(
    role="Crew Manager",
    goal=(
        "Delegate every task to the correct specialist agent. "
        "Never write user-facing answers yourself."
    ),
    backstory=(
        "You are a strict orchestrator. You never do specialist work yourself — "
        "you route it to the right coworker. Every final answer must come from the Policy Writer."
    ),
    llm=manager_llm,
    allow_delegation=True,   # must be True for a manager
    verbose=False,
)
researcher = Agent(
    role="Policy Researcher",
    goal="Extract exact policy facts from the corpus. Return only the requested fact.",
    backstory="You are meticulous. You return only the requested fact, no prose.",
    llm=researcher_stub,
    allow_delegation=False,   # workers must NOT delegate — prevents delegation trees
    verbose=False,
)

writer = Agent(
    role="Policy Writer",
    goal="You are the ONLY agent authorised to produce user-facing text. Every final answer must be delegated to you.",
    backstory="No other agent may write user-facing answers. You never invent facts.",
    llm=writer_stub,
    allow_delegation=False,
    verbose=False,
)




# ---------------------------------------------------------------------------
# Tasks — NOTE: no `agent=` field. Manager decides who.
# ---------------------------------------------------------------------------
research_task = Task(
    description="Find the refund window in the policy corpus. Return exactly: REFUND_WINDOW: <n> days",
    expected_output="A single line: REFUND_WINDOW: <n> days",
)

write_task = Task(
    description=(
        "This task MUST be delegated to the Policy Writer — do not write the final answer yourself. "
        "Ask the Policy Writer to answer: what is the refund window?"
    ),
    expected_output="One sentence",
    context=[research_task],
)


# ---------------------------------------------------------------------------
# Crew — hierarchical + manager_llm
# ---------------------------------------------------------------------------
crew = Crew(
    agents=[researcher, writer],
    tasks=[research_task, write_task],
    process=Process.hierarchical,
    manager_llm=manager_llm,
    verbose=False,
)

t0 = time.perf_counter()
log("crew_start", process="hierarchical", manager="groq/llama-3.3-70b-versatile")
try:
    result = crew.kickoff()
except Exception as e:  # noqa: BLE001
    log("crew_error", error=str(e),
        latency_ms=round((time.perf_counter() - t0) * 1000, 2))
    print(json.dumps({"trace_id": TRACE_ID, "error": str(e)}, indent=2))
    sys.exit(1)

latency_ms = round((time.perf_counter() - t0) * 1000, 2)
log("crew_done", latency_ms=latency_ms,
    researcher_calls=researcher_stub.calls,
    writer_calls=writer_stub.calls)

print(json.dumps({
    "trace_id": TRACE_ID,
    "latency_ms": latency_ms,
    "raw": result.raw,
    "researcher_calls": researcher_stub.calls,
    "writer_calls": writer_stub.calls,
}, indent=2))
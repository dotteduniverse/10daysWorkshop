r"""
Day5B/crew_sequential_prod.py
Part A, Stage 3: production-shaped sequential Crew.

Teaches:
  - config from env (no hardcoded limits)
  - guardrail + retry ceiling
  - structured per-agent logging (same discipline as Day 4)
  - failure path: crew error logged + non-zero exit, not swallowed
  - test harness: assertions instead of eyeballing output

Run:
    python Day5B\crew_sequential_prod.py
"""

#from __future__ import annotations

import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from pydantic import BaseModel, Field
from crewai import Agent, Task, Crew, Process, BaseLLM
from crewai.tasks.task_output import TaskOutput


# ---------------------------------------------------------------------------
# 0. Config from env
# ---------------------------------------------------------------------------
CONFIG = {
    "max_iter": int(os.getenv("CREW_MAX_ITER", "3")),
    "max_rpm": int(os.getenv("CREW_MAX_RPM", "10")),
    "max_retry_limit": int(os.getenv("CREW_MAX_RETRY", "1")),
    "log_path": os.getenv(
        "CREW_LOG_PATH",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "crew_prod_logs.jsonl"),
    ),
}

TRACE_ID = uuid.uuid4().hex[:12]


def log(event: str, **fields) -> None:
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trace_id": TRACE_ID,
        "event": event,
        **fields,
    }
    with open(CONFIG["log_path"], "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str) + "\n")


# ---------------------------------------------------------------------------
# 1. Output schema
# ---------------------------------------------------------------------------
class RefundPolicy(BaseModel):
    window_days: int = Field(..., ge=1, le=365)
    confidence: str = Field(..., pattern="^(high|medium|low)$")


# ---------------------------------------------------------------------------
# 2. Guardrail — must return (True, <non-None>) or (False, reason)
# ---------------------------------------------------------------------------
def guardrail_refund(output: TaskOutput) -> Tuple[bool, Any]:
    parsed = getattr(output, "pydantic", None)
    if not isinstance(parsed, RefundPolicy):
        #return False, f"expected RefundPolicy, got {type(parsed).__name__}"
        if not isinstance(parsed, RefundPolicy):
            try:
             parsed = RefundPolicy.model_validate_json(output.raw)
            except Exception as e:  # noqa: BLE001
                return False, f"expected RefundPolicy JSON: {e}"
    if not (1 <= parsed.window_days <= 365):
        return False, f"window_days={parsed.window_days} out of range"
    return True, parsed


# ---------------------------------------------------------------------------
# 3. Stub LLM with per-call logging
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
        log("llm_call", agent=self._name, call_number=self.calls,
            task=getattr(from_task, "description", None),
            messages_len=len(messages) if messages else 0)
        t0 = time.perf_counter()
        out = self._responses.pop(0) if self._responses else "STUB: exhausted"
        log("llm_result", agent=self._name, call_number=self.calls,
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            output_length=len(out))
        return out


# ---------------------------------------------------------------------------
# 4. Build Crew
# ---------------------------------------------------------------------------
def build_crew() -> Tuple[Crew, StubLLM, StubLLM]:
    r_llm = StubLLM(
        [
            '{"window_days": 0, "confidence": "low"}',   # guardrail rejects
            '{"window_days": 30, "confidence": "high"}',  # accepted
        ],
        name="researcher",
    )
    w_llm = StubLLM(["The refund window is 30 days."], name="writer")

    researcher = Agent(
        role="Policy Researcher",
        goal="Extract the refund window as JSON.",
        backstory="JSON only, no prose.",
        llm=r_llm,
        max_iter=CONFIG["max_iter"],
        max_rpm=CONFIG["max_rpm"],
        allow_delegation=False,
        verbose=False,
    )
    writer = Agent(
        role="Policy Writer",
        goal="Write one sentence from the validated window.",
        backstory="Use only validated input.",
        llm=w_llm,
        max_iter=CONFIG["max_iter"],
        max_rpm=CONFIG["max_rpm"],
        allow_delegation=False,
        verbose=False,
    )

    research_task = Task(
        description="Return the refund window as JSON matching RefundPolicy.",
        expected_output="JSON: {window_days: int, confidence: 'high'|'medium'|'low'}",
        agent=researcher,
        output_pydantic=RefundPolicy,
        guardrail=guardrail_refund,
        max_retries=CONFIG["max_retry_limit"],
    )
    write_task = Task(
        description="Write one sentence answering: what is the refund window?",
        expected_output="One sentence",
        agent=writer,
        context=[research_task],
    )

    crew = Crew(
        agents=[researcher, writer],
        tasks=[research_task, write_task],
        process=Process.sequential,
        verbose=False,
    )
    return crew, r_llm, w_llm


# ---------------------------------------------------------------------------
# 5. Run + failure path + assertions
# ---------------------------------------------------------------------------
def main() -> int:
    crew, r_llm, w_llm = build_crew()
    t0 = time.perf_counter()
    log("crew_start", config=CONFIG)
    try:
        result = crew.kickoff()
    except Exception as e:  # noqa: BLE001
        log("crew_error", error=str(e),
            latency_ms=round((time.perf_counter() - t0) * 1000, 2))
        print(json.dumps({"trace_id": TRACE_ID, "error": str(e)}, indent=2))
        return 1
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    log("crew_done", latency_ms=latency_ms,
        researcher_calls=r_llm.calls, writer_calls=w_llm.calls,
        raw_length=len(result.raw or ""))

    # ---- assertions (test harness, not eyeball) ----------------------------
    failures: List[str] = []
    if r_llm.calls != 2:
        failures.append(f"researcher_calls expected 2, got {r_llm.calls}")
    if w_llm.calls != 1:
        failures.append(f"writer_calls expected 1, got {w_llm.calls}")
    parsed = getattr(crew.tasks[0].output, "pydantic", None)
    if not isinstance(parsed, RefundPolicy):
        failures.append(f"task1 pydantic invalid: {parsed!r}")
    elif parsed.window_days != 30 or parsed.confidence != "high":
        failures.append(f"task1 values wrong: {parsed}")
    if not result.raw or "30" not in result.raw:
        failures.append(f"raw missing '30': {result.raw!r}")

    print(json.dumps({
        "trace_id": TRACE_ID,
        "latency_ms": latency_ms,
        "researcher_calls": r_llm.calls,
        "writer_calls": w_llm.calls,
        "raw": result.raw,
        "task1_pydantic": str(parsed) if parsed else None,
        "assertions_passed": len(failures) == 0,
        "failures": failures,
    }, indent=2))
    return 0 if not failures else 2


if __name__ == "__main__":
    sys.exit(main())
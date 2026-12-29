r"""
Day5B/crew_sequential_complex.py
Part A, Stage 2: structured output, guardrails, deliberate failure, token accounting.

Concepts taught:
  - output_pydantic: force JSON -> Pydantic, not free text
  - guardrail: validate output, retry on rejection (max_retry_limit)
  - deliberate failure: the guardrail REJECTS the first response, retry succeeds
  - token usage: where CrewOutput exposes it
  - task context: how the researcher output flows into the writer prompt

Run:
    python Day5B\crew_sequential_complex.py
"""

from typing import Any, Tuple
from pydantic import BaseModel, Field

from crewai import Agent, Task, Crew, Process, BaseLLM
from crewai.tasks.task_output import TaskOutput


# ---------------------------------------------------------------------------
# 1. Structured output model — the shape the researcher must return.
# ---------------------------------------------------------------------------
class RefundPolicy(BaseModel):
    window_days: int = Field(..., ge=1, le=365)
    confidence: str = Field(..., pattern="^(high|medium|low)$")


# ---------------------------------------------------------------------------
# 2. Guardrail — runs AFTER the LLM response is parsed.
#    Returns (True, ...) to accept, (False, "reason") to reject -> retry.
# ---------------------------------------------------------------------------
def validate_refund(output: TaskOutput) -> Tuple[bool, Any]:
    parsed = getattr(output, "pydantic", None)
    if not isinstance(parsed, RefundPolicy):
        return False, f"not a RefundPolicy: {type(parsed).__name__}"
    if parsed.window_days < 1 or parsed.window_days > 365:
        return False, f"window_days={parsed.window_days} outside 1..365"
    return True, parsed


# ---------------------------------------------------------------------------
# 3. StubLLM — returns a BAD response first, GOOD response second.
#    The guardrail will reject the first and force a retry.
# ---------------------------------------------------------------------------
class StubLLM(BaseLLM):
    model: str = "stub"

    def __init__(self, responses):
        super().__init__(model="stub")
        self._responses = list(responses)
        self.calls = []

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
        self.calls.append({"from_task": getattr(from_task, "description", None)})
        if not self._responses:
            return "STUB: exhausted"
        return self._responses.pop(0)


# Researcher: first response violates the guardrail (window_days=0), second valid.
researcher_llm = StubLLM([
    '{"window_days": 0, "confidence": "low"}',      # guardrail rejects
    '{"window_days": 30, "confidence": "high"}',    # guardrail accepts
])

# Writer: answer the user from the validated Pydantic.
writer_llm = StubLLM([
    "The refund window is 30 days.",
])


researcher = Agent(
    role="Policy Researcher",
    goal="Extract the refund window as structured JSON.",
    backstory="You return JSON only. You never add prose.",
    llm=researcher_llm,
    verbose=False,
    allow_delegation=False,
)

writer = Agent(
    role="Policy Writer",
    goal="Write one sentence from the validated refund window.",
    backstory="You never invent facts. You use only the input given.",
    llm=writer_llm,
    verbose=False,
    allow_delegation=False,
)


research_task = Task(
    description="Return the refund window as JSON matching RefundPolicy.",
    expected_output="JSON: {window_days: int, confidence: 'high'|'medium'|'low'}",
    agent=researcher,
    output_pydantic=RefundPolicy,
    guardrail=validate_refund,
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

result = crew.kickoff()

print("RAW:", result.raw)
print("RESEARCHER ATTEMPTS:", len(researcher_llm.calls))
print("RESEARCHER CALL LOG:", researcher_llm.calls)
print("TASK 1 PYDANTIC:", research_task.output.pydantic)
print("TASK 2 RAW:", result.tasks_output[1].raw)
print("TOKEN USAGE:", getattr(result, "token_usage", None))
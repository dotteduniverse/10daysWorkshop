r"""
Day5b/crew_sequential_simple.py
Part A, Stage 1: minimal sequential Crew, mocked with a StubLLM.

Two agents (researcher -> writer), two tasks, Process.sequential.
No API key, no quota, deterministic output.

Run:
    python Day5b\crew_sequential_simple.py
"""

from crewai import Agent, Task, Crew, Process, BaseLLM


# ---------------------------------------------------------------------------
# 1. Stub LLM — BaseLLM subclass. `call` MUST accept from_task/from_agent/
#    response_model or CrewAI raises TypeError at the first LLM call.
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
        self.calls.append({
            "messages": messages,
            "from_task": getattr(from_task, "description", None),
            "response_model": response_model,
        })
        if not self._responses:
            return "STUB: response queue exhausted"
        return self._responses.pop(0)


# ---------------------------------------------------------------------------
# 2. Agents — role / goal / backstory is the persona scaffold.
#    allow_delegation=False keeps sequential deterministic.
# ---------------------------------------------------------------------------
researcher_llm = StubLLM(["REFUND_WINDOW: 30 days"])
writer_llm = StubLLM(["The refund window is 30 days."])

researcher = Agent(
    role="Policy Researcher",
    goal="Find the exact refund window from the policy corpus.",
    backstory="You are meticulous. You return only the requested fact, no prose.",
    llm=researcher_llm,
    verbose=False,
    allow_delegation=False,
)

writer = Agent(
    role="Policy Writer",
    goal="Turn the researcher's fact into one clear sentence.",
    backstory="You write short, direct answers. You never invent facts.",
    llm=writer_llm,
    verbose=False,
    allow_delegation=False,
)


# ---------------------------------------------------------------------------
# 3. Tasks — description + expected_output + agent. context passes the
#    researcher's output into the writer's prompt.
# ---------------------------------------------------------------------------
research_task = Task(
    description="Find the refund window. Return exactly: REFUND_WINDOW: <n> days",
    expected_output="A single line: REFUND_WINDOW: <n> days",
    agent=researcher,
)

write_task = Task(
    description="Using the research output, write one sentence answering the user.",
    expected_output="A one-sentence answer",
    agent=writer,
    context=[research_task],
)


# ---------------------------------------------------------------------------
# 4. Crew — sequential, in the task order above.
# ---------------------------------------------------------------------------
crew = Crew(
    agents=[researcher, writer],
    tasks=[research_task, write_task],
    process=Process.sequential,
    verbose=False,
)

result = crew.kickoff()

print("RAW:", result.raw)
print("TASKS:", [t.raw for t in result.tasks_output])
print("RESEARCHER CALLS:", len(researcher_llm.calls))
print("WRITER CALLS:", len(writer_llm.calls))
print("WRITER SAW CONTEXT:", "REFUND_WINDOW" in str(writer_llm.calls[0]["messages"]))
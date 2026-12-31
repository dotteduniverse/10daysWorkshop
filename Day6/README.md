# Day 6 — AWS Bedrock AgentCore (Local Lab)

> **What this is:** a credential-free, network-free local lab that reproduces the
> AgentCore service boundaries — Runtime session isolation, Gateway tool search
> + policy intercept, Memory namespaces + async long-term extraction, Identity
> OBO token exchange, and OTEL-style spans — so the architecture is learned
> without touching AWS, Groq quota, or the network.
>
> **What this is not:** a real AWS deployment. No Bedrock API calls are made.
> The naming mirrors the managed service so the mapping is direct; the behavior
> is a faithful simplification, not a parity claim.

---

## 1\. Files

| Path | Purpose |
|---|---|
| `Day6/NOTES.md` | Concept anchor — service catalog, Runtime/Gateway/Memory/Identity/Observability/Policy, comparison vs LangGraph & CrewAI, interview questions |
| `Day6/interviewQA.md` | Answer-aloud question bank with answer keys and scoring guide |
| `Day6/lab_agentcore_local.py` | Hands-on lab: all six concerns in one file |
| `Day6/README.md` | This file |

---

## 2\. Run

```powershell
cd D:\projects\AIML\10daysWorkshop
.\.venv\Scripts\Activate.ps1
python .\Day6\lab_agentcore_local.py
python .\Day6\lab_agentcore_local.py --break-policy

No AWS account, no network, no API keys, no Groq quota. The `--break-policy`\
flag deliberately allows `alice → lookup` to prove that Policy actually blocks\
execution in the normal path.

* * * * *

3\. What the lab simulates, and where it maps to real AgentCore
---------------------------------------------------------------

| Lab class | Real AgentCore service | What is being demonstrated |
| --- | --- | --- |
| `RuntimeSession` | **Runtime** | Per-session isolation: each session gets its own `microvm_id` and private `state`; `terminate()` wipes state |
| `Gateway` | **Gateway** | Tool registry, keyword search over tool descriptions (semantic-search analog), single invoke path |
| `Policy` | **Policy** | Deterministic allow/deny evaluated at the Gateway boundary, *before* the tool executes |
| `Memory` | **Memory** | Short-term events + async long-term extraction into per-actor namespaces |
| `Identity` | **Identity** | Inbound auth (who can call) + simulated OBO token exchange (narrower downstream token) |
| `Tracer` | **Observability** | OTEL-like spans with `trace_id`, `span_id`, duration, attributes |

The important architectural claim this lab backs up: **AgentCore is a\
control plane around your agent, not a framework.** The lab's `simple_agent`\
is a plain function — no graph, no crew — and it still gains isolation,\
policy, memory, identity, and spans simply by being run through these\
services.

* * * * *

4\. Measured evidence (from the accepted run)
---------------------------------------------

### 4.1 Normal path — policy blocks `lookup` before execution

text

CALL_COUNTS:  {'calculator': 1, 'search_docs': 1, 'lookup': 0}
DENIED_COUNTS: {'calculator': 0, 'search_docs': 0, 'lookup': 0}

`lookup` was never executed. The tool-call counter is the proof: a denied\
tool has `call_count == 0` because the invoke path returns before calling the\
function.

### 4.2 Actor-scoped policy — Bob is default-denied

In `COMPLEX`, `denied_counts["calculator"] == 1`. Bob has a `search_docs`\
allow rule but **no** calculator rule, so the policy's default-deny fires.\
This is the evidence that policy is actor-scoped, not tool-scoped:

text

call_counts_after_denied:  {'calculator': 1, 'search_docs': 2, 'lookup': 0}
denied_counts:             {'calculator': 1, 'search_docs': 0, 'lookup': 1}

-   `calculator` `call=1, denied=1` → Alice allowed, Bob denied

-   `lookup` `call=0, denied=1` → nobody allowed

-   `search_docs` `call=2, denied=0` → both allowed

### 4.3 Memory — async long-term extraction, namespace isolation

text

long_term_before_extract: {}
extracted_now: 2
long_term_after_extract: {"/actors/alice/": 1, "/actors/bob/": 1}

Before `extract_pending()` the long-term store is empty — this is the async\
behavior: conversation goes into short-term immediately, extraction is a\
separate step. After extraction:

-   Alice: `"alice prefers dark mode"` → strategy `userPreference`

-   Bob: `"bob is a platform engineer"` → strategy `semantic`

Searching `/actors/alice/` for `dark` returns Alice's record only. Searching\
`/actors/bob/` for `platform` returns Bob's record only. **Namespaces are the\
isolation boundary** — this is the lab's answer to “is Memory a vector DB?”

### 4.4 Runtime — per-session state and teardown

text

session_a_state_before_terminate: {"secret": "alice-only"}
session_b_state:                  {"secret": "bob-only"}
SESSION_A_TERMINATED: True
SESSION_A_STATE_AFTER_TERMINATE: {}

Two sessions run concurrently with distinct `microvm_id`s and distinct state.\
`terminate()` clears the state map — the local analog of the microVM being\
destroyed and memory sanitized after the session ends.

### 4.5 Observability — spans, not logs

Every `gateway.invoke` produces one span with `trace_id`, `span_id`,\
`duration_ms`, and attributes:

text

attributes: {
  "tool": "search_docs",
  "actor": "alice",
  "policy_allowed": true,
  "policy_reason": "alice may search docs"
}

Two spans, one per tool call, each carrying the policy decision. This is the\
“trajectory” that CloudWatch logs alone would not give you — and it mirrors\
what OTEL-compatible instrumentation exports in the real service.

### 4.6 Identity — simulated OBO token

json

{
  "sub": "alice",
  "aud": "https://api.github.com/",
  "scope": "read",
  "grant": "TOKEN_EXCHANGE",
  "note": "simulated OBO: narrower token for downstream API"
}

The shape is what matters: `sub` is the original user, `aud` is the downstream\
API, `scope` is narrower than the inbound token, `grant` is the OAuth\
`TOKEN_EXCHANGE` grant (RFC 8693). That is the difference between “the agent\
can call GitHub” and “the agent can call GitHub **as Alice, with read only**.”

* * * * *

5\. Deliberate breakage — `--break-policy`
------------------------------------------

The lab was deliberately broken to prove the guardrail is real, not decorative.

**Bug introduced:** the `alice → lookup` rule was made conditional on\
`allow_lookup`:

python

if allow_lookup:
    rules.append({"actor": "alice", "tool": "lookup", "effect": "allow",
                  "reason": "BREAKAGE: lookup allowed"})
else:
    rules.append({"actor": "alice", "tool": "lookup", "effect": "deny",
                  "reason": "lookup is restricted"})

**First bug encountered (the real lesson):** an earlier attempt appended the\
allow rule *after* the existing deny rule. Because `Policy.evaluate` returns\
the **first matching rule**, the deny always won — the breakage produced\
*identical* output to the normal run, and the breakage appeared not to work\
at all. That failure is itself the interview answer to “how does rule ordering\
matter in a deterministic policy engine?” — first-match semantics are a\
design decision with security consequences.

**After the fix:**

| Run | `normal_policy_lookup` | `broken_policy_lookup` | `broken_call_counts['lookup']` |
| --- | --- | --- | --- |
| Default | denied — `"lookup is restricted"` | n/a | n/a |
| `--break-policy` | denied — `"lookup is restricted"` | **ok, result = `{"key": "customer-42", "value": "sensitive-record"}`** | **1** |

The important contrast in the `--break-policy` run:

-   `normal_policy_lookup` is still denied → the **default** gateway is intact

-   `broken_policy_lookup` is allowed → the **broken** gateway executed the tool

-   `broken_call_counts['lookup'] == 1` → execution actually happened, not a\
    simulate-and-return

That is the proof that policy is enforced **before** the tool runs. If policy\
were cosmetic (a prompt instruction), `lookup` would execute in both runs.

* * * * *

6\. Your own extensions (do these before Day 7)
-----------------------------------------------

1.  **Add an interceptor.** Wrap `gateway.invoke` with a pre-call hook that\
    logs payload keys and a post-call hook that redacts fields named `ssn` or\
    `value` when the tool is `lookup`. This is the lab analog of AgentCore\
    Gateway interceptors — deterministic code that runs around tool calls.

2.  **Add a second actor with a calculator allow rule** and verify\
    `denied_counts['calculator']` drops. This proves you understand why Bob was\
    denied (missing allow, not wrong rule).

3.  **Add a `Custom` memory strategy.** In `Memory.extract_pending`, add a\
    branch that classifies any message containing `"must not"` as strategy\
    `policy_note` and store it under `/actors/{actor}/constraints/`. Then show\
    the namespace separation still holds.

4.  **Add a runtime-session TTL.** Give `RuntimeSession` a `ttl_seconds` and\
    have `run()` raise if expired. This is the local analog of Runtime’s\
    per-session lifetime cap.

5.  **Make the policy default-allow and prove the attack.** Flip\
    `Policy.evaluate`’s final return to `PolicyDecision(True, "default allow")`\
    and rerun — show that Bob now silently gets calculator and `lookup`. Write\
    one line in your notes about why default-deny is the correct default.

Do not modify the committed happy path; add extensions as separate branches or\
separate functions so the evidence above stays reproducible.

* * * * *

7\. What this lab deliberately does NOT cover
---------------------------------------------

State these honestly in interviews — knowing the boundary is the senior signal:

1.  **Real IAM, real OAuth, real OBO.** The lab simulates token *shape*. Real\
    AgentCore Identity uses your IdP (Cognito/Okta), inbound JWT authorization,\
    outbound OAuth, and RFC 8693 token exchange against real authorization\
    servers.

2.  **MicroVM isolation.** The lab uses Python objects and a separate process.\
    The real Runtime runs each session in a dedicated microVM with a\
    terminated-and-sanitized lifecycle after up to 8 hours.

3.  **Per-second active-CPU billing.** Not simulated. Remember the interview\
    answer: **I/O wait is free**, and agentic workloads spend 30–70% of time\
    there — that is the cost lever.

4.  **MCP / A2A protocols.** Real Runtime supports HTTP, MCP, and A2A contracts.\
    The lab has one invoke path. The three contracts and when to pick each are\
    in `interviewQA.md` Q6.

5.  **Semantic search over tools.** `Gateway.search` is keyword overlap.\
    AgentCore Gateway indexes tools and provides serverless semantic search —\
    the lab's search is a stand-in, not an equivalence claim.

6.  **Harness, Evaluations, Registry, Payments, Optimization, Browser, Code\
    Interpreter.** Named in `NOTES.md`; not exercised here.

* * * * *

8\. Interview framing (the 60-second version)
---------------------------------------------

> “I built a local AgentCore-equivalent lab to make the service boundaries\
> concrete. Runtime is per-session isolation — each session has its own\
> microVM and state is destroyed on terminate. Gateway is tool registration\
> plus policy interception, evaluated before the tool executes — and I proved\
> it by deliberately breaking the policy: the breakage run showed `lookup`\
> executing with `call_count == 1` while the default run showed\
> `call_count == 0` and `denied_count == 1`. Memory is short-term events plus\
> async long-term extraction into per-actor namespaces, so Alice’s preferences\
> never bleed into Bob’s. Identity is inbound auth for who can call the agent\
> and OBO token exchange for what the agent can call downstream. Observability\
> is OTEL spans with the policy decision attached per tool call, not just\
> logs. The one architectural point I would bring to a design review is that\
> AgentCore is orthogonal to the framework: my lab agent is a plain function,\
> no graph and no crew, and it still gets all six concerns because the\
> substrate provides them.”

* * * * *

9\. Status and open items
-------------------------

-   **Day 6 hands-on:** complete, committed. Breakage proof recorded.

-   **Interview questions:** answered aloud, per `interviewQA.md`, before Day 7.

-   **Extensions (§6):** do at least items 1 and 5 before Day 7 — they are the\
    two that translate directly to “interceptor + default-deny” interview probes.

-   **Next:** Day 7 — on-prem vLLM. Same learning format; no code until asked.
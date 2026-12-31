# Day 6 — AWS Bedrock AgentCore
## interviewQA.md — answer aloud first, then check

> How to use this file: cover the answer column with your hand.
> Say the answer out loud. Then read. Then mark yourself
> confident / shaky / blank. Shaky and blank go into
> your Day 10 mock-interview revision list.

---

## SECTION A — What AgentCore is (the framing questions)

### Q1. What is Bedrock AgentCore, in one sentence, to a CTO?
**Answer key:** AgentCore is AWS’s managed control plane and
execution substrate for production AI agents — it does not
replace your orchestration framework; it wraps it with
serverless isolation, identity, memory, tool gateways,
observability, and policy so you can run agents for many users
safely and at scale.

**Why this matters:** The #1 junior mistake is saying
“AgentCore is a framework.” It is not. AWS’s own positioning is
“any framework, any model” — Runtime explicitly works with
LangGraph, Strands, CrewAI, and custom agents that use no
framework at all. [reference:0]

---

### Q2. What problem does AgentCore solve that a working
prototype does not?
**Answer key:** A prototype proves “model → tool → answer.”
Production needs: per-session isolation, user-scoped identity
and OAuth token exchange, cross-session memory with namespaces,
governed tool integration, OTEL traces of every step, and
deterministic policy that blocks tool calls before execution —
outside the agent’s own code.

**The architectural insight:** these concerns are *orthogonal*
to your orchestration framework. You bring the graph/crew/loop;
AgentCore brings the substrate around it.

---

### Q3. What are the core services in the AgentCore stack?
**Answer key (name them cold):**
Runtime, Memory, Identity, Gateway, Observability, Browser,
Code Interpreter — the original seven.

Expansion set: Harness, Evaluations, Policy, Registry,
Payments, Optimization, Web Search.

**Framing sentence:** “AgentCore is a modular stack — you adopt
the one piece you need first, not the whole thing.”

---

### Q4. When did AgentCore preview and when did it reach GA?
**Answer key:** Preview at AWS Summit New York, **16 July 2025**;
general availability **13 October 2025**. [reference:1]

**Why it matters:** quoting dates shows you track the product’s
maturity, not just its feature list.

---

## SECTION B — Runtime (the piece you will be asked about most)

### Q5. What is AgentCore Runtime?
**Answer key:** A secure, serverless, purpose-built hosting
environment for agents and tools. Each user session runs in a
dedicated **microVM** with isolated CPU, memory, and filesystem.
After the session ends, the entire microVM is terminated and
memory is sanitized — deterministic security even though the
agent’s reasoning is non-deterministic. [reference:2]

**Framework-agnostic:** transforms local agent code to
cloud-native deployments “with a few lines of code” regardless
of whether you use LangGraph, Strands, CrewAI, or a custom
loop. [reference:3]

---

### Q6. What are the three Runtime protocol contracts, and
when do you pick each?
**Answer key:**

| Protocol | When to use it |
|---|---|
| **HTTP** | simplest path; standard invoke/stream contract |
| **MCP** | your agent or tool is MCP-native; stateful MCP is supported |
| **A2A** | agent-to-agent interoperability (Agent2Agent protocol) |

**Session header detail:** MCP uses `Mcp-Session-Id`; HTTP uses
`X-Amzn-Bedrock-AgentCore-Runtime-Session-Id`. Clients must
capture the returned session ID and include it on every
subsequent request — otherwise requests can land on a new
microVM and incur cold-start latency. [reference:4]

---

### Q7. Explain the Runtime billing model and why it matters
for agentic workloads.
**Answer key:** Consumption-based, **per-second**, based on
actual CPU consumed and peak memory. **I/O wait and idle time
are free** when no background process is running. Agentic
workloads typically spend **30–70% of time in I/O wait**
(waiting for LLM responses, tool/API calls, DB queries) — with
pre-allocated compute you pay for that idle CPU; AgentCore
does not charge for it. [reference:5]

**Minimums:** 1-second minimum; memory billed from **128 MB**
minimum; system overhead is included in usage; container
deployment requires ECR storage billed separately. [reference:6]

**Interview signal:** if you cannot connect the pricing model to
the I/O-wait statistic, you have not understood why Runtime is
architecturally different from EC2.

---

### Q8. What is the difference between microVMs and Instances
in Runtime?
**Answer key:** microVMs = fully managed, serverless sessions
that start instantly and scale on demand; sessions run up to
**8 hours**. Instances = AWS-managed EC2 infrastructure in your
own account; support persistent multi-day sessions (up to
**14 days**), GPU-accelerated workloads, and multiple
collaborating agents on a shared instance. [reference:7]

---

### Q9. Is session isolation the same as tenant isolation?
**Answer key:** **No.** Per-session microVM isolation is a real
security boundary, but you still own tenant partitioning,
authorization, input validation, and data-handling policy. This
is a classic “seniority check” question — candidates who say
“AgentCore handles isolation” fail the follow-up.

---

## SECTION C — Gateway (tool integration)

### Q10. How does Gateway turn an existing API or Lambda into
an agent tool?
**Answer key:** Gateway supports multiple target types:
**Lambda** functions, **OpenAPI** schemas, and **Smithy**
models. It converts them into agent-compatible tools exposed
via **MCP**, so agents can discover and call them through a
standardized protocol. [reference:8]

It can also connect to **existing MCP servers** and
automatically discovers/indexes their tools through
synchronization. [reference:9]

---

### Q11. What is Gateway’s “semantic search over tools” and why
does it matter?
**Answer key:** Gateway automatically indexes tools and provides
serverless semantic search matching tools to agent tasks. It
**reduces the context passed to the LLM**, improving accuracy,
speed, and cost — instead of stuffing every tool description
into the prompt, the agent retrieves only relevant tools. [reference:10]

**Interview trap:** “Gateway is just an API proxy” is wrong.
The indexing/search layer is the differentiator.

---

### Q12. What credential mechanisms can Gateway targets use?
**Answer key:** Targets can have their own credential providers
— **IAM, API Key, or OAuth** — enabling secure access to
external services. [reference:11]

**Pricing anchor (verify live before quoting):** Gateway is
billed per tool API invocation and per search query; indexing
is billed per 100 tools per month. Do not quote exact numbers
without checking the live pricing page — pricing changes
between preview and GA.

---

## SECTION D — Memory (the most misunderstood service)

### Q13. What are the two layers of AgentCore Memory?
**Answer key:**

1. **Short-term** — immutable raw interaction events, timestamped
   and grouped by `actorId` + `sessionId`; gives in-session
   context continuity.
2. **Long-term** — structured insights **asynchronously**
   extracted from raw interactions; retrieved via semantic search
   across sessions. [reference:12]

**Key sentence:** short-term memory is *material*; long-term
memory is *knowledge*. Extraction + consolidation turns one
into the other. [reference:13]

---

### Q14. Name the long-term memory extraction strategies.
**Answer key:** Built-in strategies: **Semantic** (facts),
**User Preference**, **Summary**, **Episodic**, and **Custom**.
There are three tiers: built-in (fully automatic), built-in
with overrides (custom prompt/model), and self-managed (full
control of the pipeline). [reference:14]

**Consolidation detail:** the pipeline includes Extraction,
Consolidation (dedupe/conflict update against existing memory),
and Reflection (episodic only). [reference:15]

---

### Q15. What are namespaces and why do they exist?
**Answer key:** Namespaces logically group and organize
long-term memories; every extracted memory is saved under the
namespace you set, so memories are scoped to that namespace and
cannot mix across users or sessions. Use hierarchical
slash-separated format, e.g. `/actors/alice/`. [reference:16]

**Interview signal:** saying “Memory is a vector DB” misses
namespaces, extraction strategies, and asynchronous
consolidation — all three.

---

### Q16. Why can’t you write a long-term memory and read it
back immediately?
**Answer key:** Long-term extraction is **asynchronous**.
Conversation is stored in short-term memory, then background
extraction and consolidation runs — typically completing within
**20–40 seconds**. Design around eventual consistency; do not
assume read-after-write. [reference:17]

---

### Q17. Is AgentCore Memory a replacement for your
idempotency store?
**Answer key:** **No.** Memory is conversation memory, not a
transactional idempotency store. Your Day 5 `IdempotencyStore`
(key `calculator:c80b12c5`, 0.11 ms → 0.0 ms proof) solves a
different problem: preventing duplicate side effects on retry.
In an AgentCore system you still need application-level
idempotency. Naming this gap is a senior move.

---

## SECTION E — Identity (the hardest interview area)

### Q18. What is the difference between inbound auth and
outbound auth?
**Answer key:** **Inbound** = who is allowed to invoke the
agent (JWT Bearer via OIDC discovery URL; IdP-agnostic —
Cognito, Okta, Entra ID; this is the path for human-initiated
calls). **Outbound** = what the agent is allowed to call
(OAuth or API keys to third-party services like Slack, Zoom,
GitHub). [reference:18][reference:19]

**One-liner:** inbound answers “who can call me?”; outbound
answers “what can I call?”.

---

### Q19. What is on-behalf-of (OBO) token exchange and why does
it exist?
**Answer key:** OBO exchanges an inbound user access token for a
new, scoped access token whose `sub` is the original caller and
whose `aud` is the downstream API — so the agent can act *as
the authenticated user* against protected resources without
triggering an extra consent flow. It uses the OAuth
**TOKEN_EXCHANGE** grant type (RFC 8693) or JWT authorization
grant (RFC 7523), depending on the IdP. [reference:20][reference:21]

---

### Q20. Why not just forward the user’s JWT to downstream tools?
**Answer key (four failure modes):**
1. **Privileges accumulate, not shrink** — the user token is
   broad; the downstream tool needs one operation on one
   resource. Forwarding violates least privilege at every hop.
2. **Confused deputy risk** — a compromised tool holding a
   full-scope token can impersonate the user against other
   tools.
3. **Audit chain loss** — every log says “user X did this”;
   none says which agent acted on behalf of user X.
4. **Re-prompting doesn’t scale** — you cannot OAuth-redirect
   every time the agent touches a new downstream system. [reference:22]

**The alternative:** act-on-behalf at each hop — exchange the
token for a narrower, audience-specific token. That is what OBO
is for.

---

### Q21. Is AgentCore Identity an extra charge?
**Answer key:** No additional charge when used through
AgentCore **Runtime or Gateway**; otherwise billed per token or
API key request. [reference:23]

---

## SECTION F — Observability (OTEL is the contract)

### Q22. What telemetry format does Observability emit, and
why does that matter?
**Answer key:** **OpenTelemetry (OTEL)-compatible** spans and
structured logs. Default spans go to CloudWatch logs under
`/aws/bedrock-agentcore/runtimes/<agent-id>-<endpoint-name>`,
and X-Ray integration is enabled through CloudWatch Transaction
Search (one-time setup). [reference:24][reference:25]

**Why it matters:** OTEL is vendor-neutral — you can export to
LangSmith, Datadog, or any OTEL backend without rewriting
instrumentation.

---

### Q23. What exactly does Observability capture that “logs”
do not?
**Answer key:** Full OTEL traces including **system prompt,
user messages, tool calls, tool results, and model responses**
— i.e., the agent’s reasoning trajectory, not just error
lines. Sessions, traces, and spans form a hierarchy: a session
is the full interaction context; a trace is one request-response
cycle; spans are internal processing steps. [reference:26][reference:27]

**Interview trap:** saying “CloudWatch logs” will sound junior.
Say “spans + trajectory + per-step intermediate outputs.”

---

### Q24. Can you send AgentCore telemetry to a third-party
observability platform?
**Answer key:** Yes — set `DISABLE_ADOT_OBSERVABILITY=true` to
unset the default ADOT environment variables and export to
another platform; the platform receives merged resource
attributes. [reference:28]

---

## SECTION G — Policy (the deterministic guardrail)

### Q25. What is AgentCore Policy, and how does it differ from a
system-prompt instruction?
**Answer key:** Policy is **deterministic access control**
authored in **Cedar**, evaluated at the **Gateway boundary —
outside the agent’s code** — before a tool call executes. The
same inputs always produce the same allow/deny decision
regardless of LLM behavior, and the decision is automatically
recorded in the audit log. A system-prompt instruction is
advisory; Policy is enforced. [reference:29][reference:30]

---

### Q26. Where in the architecture does Policy intercept?
**Answer key:** At the **AgentCore Gateway**, integrated into
the tool-call path, checking actions against policies in
**milliseconds** — so the agent stays fast while remaining
inside defined boundaries. [reference:32]

**Complementary mechanism:** Lambda interceptors run custom
code *before or after* each tool call for dynamic validation,
payload enrichment, token exchange, or response filtering. You
can combine Policy (deterministic) + interceptors (dynamic) for
layered security. [reference:33]

---

## SECTION H — Harness, Evaluations, and the expansion set

### Q27. What is the AgentCore Harness, and when would you
choose it over bringing your own framework?
**Answer key:** Harness is a **managed agent loop**: you
declare model, system prompt, tools, memory, and limits as
configuration; AgentCore runs the orchestration. It is
**powered by Strands Agents** and handles tool execution,
memory management, and response generation. Choose it when you
do not want to own the loop and have no existing agent codebase
to preserve. [reference:34][reference:35]

**Critical caveat:** Harness **cannot run LangGraph** — it is
Strands-powered with an “export to Strands code” escape hatch.
If you have an existing LangGraph agent, the correct path is to
deploy your container/code to **Runtime**, not Harness. [reference:36]

---

### Q28. What is AgentCore Evaluations?
**Answer key:** A fully managed service for continuous
quality monitoring based on **actual agent behavior**. It
offers built-in evaluators for correctness, helpfulness,
tool-selection accuracy, safety, goal success rate, and
context relevance, plus custom evaluators. It supports batch,
online, and A/B evaluation, with results surfaced in the
AgentCore console and CloudWatch observability dashboards.
[reference:37][reference:38]

---

## SECTION I — Comparison and boundaries (the senior questions)

### Q29. How does AgentCore relate to LangGraph and CrewAI?
**Answer key (60-second version):**

| Layer | LangGraph | CrewAI | AgentCore |
|---|---|---|---|
| Programming model | graph orchestration | role-based crews | **none — hosting/control plane** |
| State | durable graphs | crew task state | Memory service (separate) |
| Execution | you run it | you run it | **Runtime (microVM, serverless)** |
| Tools | your Python functions | your tools | **Gateway → MCP tools** |
| Identity | DIY | DIY | **managed OAuth/OBO** |
| Observability | LangSmith / DIY | DIY | **OTEL + CloudWatch** |

**The one-liner:** “LangGraph/CrewAI answer *how do I
structure the agent?* AgentCore answers *how do I run it for
10,000 users with identity, memory, policy, and traces?*”
AgentCore is mostly **orthogonal** to the framework choice —
Runtime works with custom and open-source frameworks. [reference:39]

---

### Q30. Is AgentCore the same as the old Bedrock Agents?
**Answer key:** **No.** Bedrock Agents has moved into
maintenance mode as **“Bedrock Agents Classic”** — no new
customers, existing supported but not extended. AgentCore is a
different architecture: modular primitives rather than one
managed orchestration loop. Do not conflate them. [reference:40]

---

### Q31. Name three things that will still break in production
even with AgentCore.
**Answer key (any three, with reasoning):**
1. **Idempotency** — Memory is not a transactional store; you
   still own duplicate-side-effect prevention.
2. **Tenant isolation** — session isolation ≠ tenant isolation;
   you still own partitioning and authorization.
3. **Memory read-after-write** — long-term extraction is
   asynchronous; designs assuming immediacy break.
4. **Cost surprises** — pricing is à la carte across Runtime,
   Memory, Gateway, Evaluations, Browser, Code Interpreter;
   “just use AgentCore” without a cost model is seniority-negative.
5. **Identity complexity** — inbound vs outbound vs OBO is the
   most common place candidates hand-wave and fail.

---

### Q32. When would you *not* use AgentCore?
**Answer key:** (a) a small prototype that needs a model API
and a few deterministic functions does not justify the service
catalog and billing meters; (b) a portability-first team that
requires a fully self-hosted control plane; (c) simple workloads
with little need for managed governance or tool validation.
[reference:41]

**Startup framing:** “It’s production infrastructure for agents
you haven’t built yet. If you’re building your first AI feature,
skip AgentCore — use Bedrock `InvokeModel` directly or Strands
locally.” [reference:42]

---

### Q33. How would you cost-model a 10k-user agent on AgentCore?
**Answer key (structure, not exact dollars — quote live
pricing):**
1. **Runtime** — estimate session duration and active CPU
   fraction; leverage the fact that I/O wait is free. Model
   per-second active CPU + peak memory.
2. **Memory** — short-term ingest/storage plus long-term records
   per month (built-in vs custom strategy rate differs).
3. **Gateway** — tool API invocations + search queries +
   indexing per 100 tools.
4. **Identity** — free via Runtime/Gateway; otherwise per token
   request.
5. **Evaluations / Browser / Code Interpreter** — only if used.
6. **ECR storage** if container deployment; **data transfer**
   at standard EC2 rates.

**Interview signal:** if you cannot say “I/O wait is the
dominant cost lever” you have not internalized Runtime pricing.

---

### Q34. Where does idempotency live in an AgentCore-based
system?
**Answer key:** In your application layer — not in Memory.
Memory stores conversation context and extracted knowledge; it
does not provide atomic “have I already executed this side
effect?” semantics. You still need an `IdempotencyStore` or
equivalent keyed on tool call identity. This is the bridge
between your Day 5 proof (`calculator:c80b12c5`) and the
production platform.

---

## SECTION J — Rapid-fire one-liners (say these without notes)

1. **AgentCore in one word:** substrate.
2. **Runtime billing advantage:** I/O wait is free.
3. **Gateway differentiator:** semantic search over indexed tools.
4. **Memory differentiator:** namespaces + async extraction/consolidation.
5. **Identity differentiator:** OBO token exchange.
6. **Observability contract:** OTEL spans, not logs.
7. **Policy enforcement point:** Gateway boundary, before execution.
8. **Harness caveat:** powered by Strands; cannot run LangGraph.
9. **Old Bedrock Agents:** now “Classic,” maintenance mode.
10. **The one comparison sentence:** framework answers “how to
    structure”; AgentCore answers “how to run at scale.”

---

## Scoring guide (do this at end of day — not now)

- **0 = blank** — could not produce the answer.
- **1 = shaky** — produced it but needed notes or missed a key
  nuance (e.g., said “Memory is a vector DB”).
- **2 = solid** — correct without notes, minor wording issues.
- **3 = interview-ready** — correct, concise, with the “why it
  matters” insight attached.

**Target before Day 7:** all of Section A, B, D, E at 2+.
Section C, F, G at 2+. Section H, I, J at 2+, with Q31 and
Q32 at 3 (these separate senior candidates).
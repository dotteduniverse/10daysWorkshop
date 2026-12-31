# Day 6 — AWS Bedrock AgentCore
## NOTES: The production substrate around your agent loop

> Read this before touching the console. The single most important sentence:
> **AgentCore is not a framework and not a model. It is the managed control plane
> and execution substrate for agents you already built with LangGraph, CrewAI,
> or hand-rolled code.**
> AWS's own pitch is “any framework, any model” — and the docs explicitly list
> CrewAI, LangGraph, LlamaIndex, Google ADK, OpenAI Agents SDK, AutoGen, and
> Strands as supported runtimes. You are not replacing Day 5; you are deploying it.
> [reference:0][reference:1]

---

## 1. THEORY: what problem AgentCore actually solves

A prototype agent proves: *model can reason → call a tool → return an answer.*

A production agent must also answer:

| Production question | What it needs | What AgentCore calls it |
|---|---|---|
| Where does each session run, isolated from every other session? | per-session sandbox, no cross-session leakage | **Runtime** |
| How does the agent act *as the user* against GitHub/Slack/Salesforce? | OAuth, token exchange, on-behalf-of | **Identity** |
| How does it remember across turns and across sessions? | short-term + long-term memory stores | **Memory** |
| How do internal APIs become tools without rewriting them? | API/Lambda → MCP tool conversion | **Gateway** |
| How do I trace one failed run across 12 steps? | OTEL spans, trajectory, per-step trace | **Observability** |
| How do I let it browse the web / run generated code safely? | managed headless browser, sandboxed interpreter | **Browser / Code Interpreter** |
| How do I stop it from calling a tool it shouldn't? | deterministic policy, intercept-before-execute | **Policy** |
| How do I know it's getting better or worse? | automated evaluation | **Evaluations** |

The key architectural insight for interviews: **these are orthogonal to your
orchestration framework.** Runtime “works with custom frameworks and any
open-source framework” — it is a hosting contract, not a programming model.
You bring the graph/crew/loop; AWS brings the isolation, identity, memory,
and telemetry around it. [reference:2]

---

## 2. CONCEPT: the service catalog (know the names cold)

AgentCore launched at AWS Summit New York on **16 July 2025** in preview and
reached **GA on 13 October 2025**. It started with seven services and has since
expanded. [reference:3]

### The original seven (must-know)

1. **Runtime** — serverless execution environment for agents and tools.
   Per-session **microVM**, fast cold starts, session isolation, supports
   multi-modal and long-running/async workloads. Supports direct-code (zip)
   deployment or container deployment. [reference:4]
2. **Memory** — short-term memory for multi-turn conversation and long-term
   memory that persists across sessions. Long-term extraction strategies include
   **semantic, summary, userPreference, episodic, and custom**; records live
   under **namespaces** so one user's preferences don't leak into another's.
   [reference:6][reference:7]
3. **Gateway** — converts APIs, Lambda functions, and existing services into
   **MCP-compatible tools**, and connects to pre-existing MCP servers. It
   auto-indexes tools and provides serverless semantic search over them, which
   reduces the context you have to pass to the LLM. [reference:8][reference:9]
4. **Identity** — agent identity, access, and authentication management;
   compatible with existing IdPs such as Amazon Cognito and Okta. Supports
   **on-behalf-of (OBO) token exchange** and 3-legged OAuth. [reference:10][reference:11]
5. **Observability** — unified trace/debug/monitor view; detailed visualizations
   of each step; emits **OpenTelemetry (OTEL)-compatible** telemetry; integrates
   with CloudWatch, X-Ray, LangSmith, Datadog. [reference:12][reference:13]
6. **Browser** — managed headless browser runtime; works with Playwright,
   BrowserUse, and any foundation model. [reference:14]
7. **Code Interpreter** — sandboxed environment for agent-generated code;
   Python, JavaScript, TypeScript. [reference:15]

### The expansion set (know they exist; don’t over-index)

- **Harness** — a managed agent loop: specify model, system prompt, and tools
  inline; AgentCore runs the loop for you. “No framework, no container.”
  Each session runs in an isolated microVM with filesystem and shell access.
  [reference:16][reference:17]
- **Evaluations** — automated, data-driven agent assessment; now GA.
- **Policy** — deterministic control over what tools agents may call and under
  what conditions; intercepts every tool call **before execution** via Gateway.
  [reference:18]
- **Registry** — centralized catalog to discover/share/reuse agents, MCP
  servers, tools, and skills across the enterprise.
- **Payments** — agents can pay for APIs/MCP servers/content via x402.
- **Optimization** — turns production traces into configuration improvements,
  including A/B testing of system prompts/tool descriptions through Gateway.
- **Web Search** — managed search tool for agents.

**Interview framing:** “AgentCore is a modular stack — you adopt the one piece
you need first, not the whole thing.” That’s the official design stance:
services “work together or independently.” [reference:19]

---

## 3. RUNTIME DEEP DIVE (the piece you will actually be asked about)

### What it is
A secure, serverless runtime purpose-built for agents. Each session runs in an
isolated **microVM**. It supports long-running and asynchronous agents, and
multi-modal / multi-agent workloads. [reference:20]

### The service contract (know this cold)
Runtime exposes **three protocol contracts**:

| Protocol | When to use it |
|---|---|
| **HTTP** | simplest; invoke/stream via standard HTTP contract |
| **MCP** | your agent or tool is MCP-native; stateful MCP is supported |
| **A2A** | agent-to-agent interoperability, Google’s Agent2Agent protocol |

The developer guide has a full “Compare supported protocols” section and a
page on IAM permissions for Runtime — that is the compliance/security surface
interviewers poke at. [reference:22]

### Deployment modes
- **Direct code deployment** — zip artifact, no Docker, fastest iteration.
- **Container-based deployment** — bring your own container image, max control.

### Billing model (this is a favorite architecture question)
Runtime is **consumption-based, per-second, based on active CPU and peak
memory**. Critically: **I/O wait and idle time are free if no other background
process is running.** Agentic workloads typically spend **30–70% of time in
I/O wait** (waiting for LLM responses, tool/API calls, DB queries). With
pre-allocated compute you pay for idle CPU; with AgentCore Runtime you don’t.


Minimums to remember: **1-second minimum**, **128 MB minimum memory billing**,
system overhead is included in your usage, container deployment requires ECR
storage (billed separately). 

### Why microVM isolation matters
Per-session isolation is a real security boundary, but it is **not** tenant
isolation by itself. You still own correct tenant partitioning, authorization,
input validation, and data-handling policy. [reference:25]

---

## 4. GATEWAY: the tool-integration answer

Gateway is how you avoid rewriting existing systems as bespoke agent tools.

- It transforms **RESTful services (via OpenAPI schema)** and **Lambda
  functions** into agent-compatible tools. [reference:26]
- It connects to **existing MCP servers**.
- It **automatically indexes tools** and gives **serverless semantic search**
  over them — this reduces the context passed to the model, improving accuracy,
  speed, and cost. [reference:27]
- It supports **Web Application Firewall** functionality via configurable Web
  ACLs to filter malicious requests. 

Pricing anchors (verify on the live pricing page before quoting in an
interview): **$0.005 per 1,000 tool API invocations; $0.025 per 1,000 search
queries; $0.02 per 100 tools indexed per month.** [reference:29]

---

## 5. MEMORY: what it actually stores

Two layers:

1. **Short-term** — multi-turn conversation state within a session.
2. **Long-term** — persists across sessions. Extraction strategies:
   **semantic (facts), summary, userPreference, episodic, and custom** with
   your own extraction prompt. [reference:30]

Memory is organized by **namespaces** — one user’s records are not another’s.
Long-term extraction is **asynchronous**, which has a practical consequence:
you cannot write a memory and read it back in the same millisecond; design
around eventual consistency. [reference:31]

Pricing anchor: **$0.75 per 1,000 records/month** with built-in strategies;
**$0.25** with certain override or self-managed strategies. [reference:32]

---

## 6. IDENTITY: the part most candidates hand-wave

Identity lets agents access AWS services and third-party tools (GitHub, Slack,
Salesforce) **on behalf of the user** or autonomously with pre-authorization.
It is compatible with existing IdPs (Cognito, Okta, etc.) — no user migration.
[reference:33][reference:34]

Key mechanisms:
- **Inbound auth** — who is allowed to invoke your agent (JWT inbound
  authorization, OAuth).
- **Outbound auth** — what your agent is allowed to call (OAuth outbound access).
- **On-Behalf-Of (OBO) token exchange** — the agent exchanges its own identity
  for a user-scoped token. This is the mechanism behind “act as the user.”
  [reference:35]

Pricing note: **no additional charge for AgentCore Identity when used through
Runtime or Gateway**; otherwise you pay per OAuth token / API key request.


---

## 7. OBSERVABILITY: OTEL is the contract

- Unified view to trace, debug, and monitor agent performance. [reference:37]
- Detailed visualizations of each step; inspect execution path, audit
  intermediate outputs, debug bottlenecks/failures. [reference:38]
- Emits **standardized OpenTelemetry (OTEL)-compatible** telemetry; integrates
  with CloudWatch, X-Ray, LangSmith, Datadog. [reference:39][reference:40]
- One-click enablement for Memory and Gateway was added; trace latency for
  put-to-get full traces was reduced to under 10 seconds. [reference:41]

**Interview trap:** observability is not “logs.” It is spans + trajectory +
per-step intermediate outputs. If you say “CloudWatch logs” you will sound
junior.

---

## 8. HOW AGENTCORE RELATES TO LANGGRAPH / CREWAI (the comparison answer)

This is the comparison you must be able to deliver in 60 seconds.

| Layer | LangGraph | CrewAI | Bedrock AgentCore |
|---|---|---|---|
| Programming model | graph orchestration | role-based crews | **none — hosting/control plane** |
| State | durable, stateful graphs | crew task state | Memory service (separate) |
| Execution | you run it | you run it | **Runtime (microVM, serverless)** |
| Tools | your Python functions | your tools | **Gateway → MCP tools** |
| Identity | DIY | DIY | **managed OAuth/OBO** |
| Observability | LangSmith / DIY | DIY | **OTEL + CloudWatch** |

The correct framing: **“AgentCore is mostly orthogonal to the framework
choice. Runtime works with custom frameworks and any open-source framework.”**
[reference:42] LangGraph is a *low-level orchestration runtime where you author
the graph*; CrewAI is the *fastest path to expressive specialist teams*;
AgentCore is the *managed substrate you deploy either of them onto*.
[reference:43][reference:44]

A useful one-liner for interviews:
> “LangGraph/CrewAI answer *how do I structure the agent?* AgentCore answers
> *how do I run it for 10,000 users with identity, memory, policy, and traces?*”

---

## 9. HOW THIS MAPS TO YOUR DAY 5 CODE (concrete, not abstract)

| Your Day 5 artifact | What AgentCore would replace / wrap |
|---|---|
| `agent_react.py` hand-rolled loop | deploy as-is to **Runtime**; loop stays yours |
| `agent_langgraph.py` StateGraph | deploy as-is to **Runtime**; LangGraph is explicitly supported [reference:45] |
| `IdempotencyStore` (key `calculator:c80b12c5`) | **not replaced** — AgentCore Memory is memory, not a transactional idempotency store. This is a real gap you should name in interviews. |
| `search_docs`, `calculator`, `lookup` tools | candidates to expose through **Gateway** as MCP tools |
| your pre/post_execution logs | superseded by **Observability** OTEL spans |
| `max_steps` guard | **Policy** is the managed, deterministic version of this instinct |

That table is gold for the “tell me about a system you built” question: it
shows you understand the boundary between framework and platform.

---

## 10. PRODUCTION GOTCHAS (the deliberate-breakage list)

1. **“Serverless” ≠ free.** Runtime bills active CPU + peak memory per second;
   the win is that I/O wait is free. Design for I/O-heavy agents to see the
   benefit. 
2. **Session isolation ≠ tenant isolation.** You still own tenant partitioning
   and authorization. [reference:47]
3. **Memory extraction is asynchronous.** Do not design a read-after-write
   assumption on long-term memory. [reference:48]
4. **Gateway indexing is not instant.** Tools are indexed and semantically
   searched; factor indexing latency into cold-start and deployment plans.
   [reference:49]
5. **Identity is the hardest part of the interview.** If you cannot explain
   inbound vs outbound auth and OBO token exchange, you fail the security
   round. [reference:50]
6. **Pricing is a la carte.** Runtime, Memory, Gateway, Evaluations, Browser,
   Code Interpreter each bill independently. An architecture that “just uses
   AgentCore” without a cost model reads as seniority-negative.
   [reference:51]
7. **AgentCore is not the old Bedrock Agents.** It is a different product with
   broader framework/model support. Do not conflate them. [reference:52]

---

## 11. INTERVIEW QUESTIONS (answer these aloud before you touch code)

1. What is AgentCore, in one sentence, to a CTO?
2. What are the three Runtime protocol contracts and when do you pick each?
3. Explain the Runtime billing model and why it matters for agentic workloads.
4. How does Gateway turn a Lambda function into a tool? What is MCP’s role?
5. What is the difference between inbound auth and outbound auth?
6. What is on-behalf-of token exchange and why does it exist?
7. How does AgentCore Memory differ from a vector database?
8. You have a LangGraph agent in production. What does AgentCore add — and
   what does it *not* add?
9. Where would you put idempotency in an AgentCore-based system? (Hint: not Memory.)
10. What is Policy, and how does it differ from a system-prompt instruction?
11. What telemetry format does Observability emit, and why does that matter?
12. Name three things that will still break in production even with AgentCore.
13. When would you *not* use AgentCore?
14. How would you cost-model a 10k-user agent on AgentCore?
15. What is the AgentCore Harness, and when would you choose it over bringing
    your own framework?

---

## 12. NEXT STEP (do not skip)

Before any code: answer Q1–Q8 aloud. If you cannot answer Q7 and Q8 without
notes, re-read sections 5 and 8. Then ping me for the first hands-on artifact
(the local AgentCore-equivalent lab or the `interviewQA.md` file — your call,
one at a time).
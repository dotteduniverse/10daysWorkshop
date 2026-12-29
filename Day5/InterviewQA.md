# Day 5 — Interview Q&A: Agentic Loop

> Spoken scripts. Read them aloud. Each answer is 30–45 seconds; the follow-up is what the interviewer pushes on next.

---

## Q1. Design an agent that handles IT service requests end-to-end. Single agent vs multi-agent — how do you decide?

**Answer:**
"I'd start single-agent and only split when there's a concrete reason. The agent gets three tool classes: a read tool to look up the user's assets and ticket history, a search tool over the IT policy corpus, and gated write tools — create ticket, reset password, grant access — each behind an approval gate.

The decision to go multi-agent comes down to three things. First, domain span: if the request crosses genuinely different domains — network ops vs identity vs procurement — separate agents with separate tool sets and least-privilege permissions beat one agent with a giant tool list, because tool-choice accuracy degrades as the tool count grows. Second, permission isolation: if one step needs elevated access and another doesn't, you want separate agents so the elevated credentials aren't in the same context as the read-only reasoning. Third, independent scaling or failure isolation.

But I'd resist multi-agent by default. Multi-agent adds orchestration complexity, harder tracing, more token spend, and errors compound — if each agent step is 95% reliable, a 15-step trajectory is roughly 46% reliable. So: single agent for a bounded IT request flow; multi-agent only when domain span or permission isolation genuinely forces it. And whichever I pick, the non-negotiables are the same: tool schemas with clear 'when to use,' step limits, idempotency keys on every write, pre-execution audit logs, and approval gates on irreversible actions."

**Follow-up they'll push on:** *"How do you route between agents?"* → "A supervisor/routing agent or deterministic rules. Rules are more debuggable; LLM routing is more flexible but needs its own eval. I'd start with rules and only move to LLM routing when the rules get too branchy."

**Follow-up:** *"What's the failure mode of multi-agent?"* → "Compounding error and token cost — plus the orchestration layer itself becomes a thing to debug. That's why single-agent is the default."

---

## Q2. How do you prevent runaway loops and unintended actions?

**Answer:**
"For runaway loops I layer four guards, cheapest first. A hard step cap — max_steps — which always works and returns a visible stop_reason of max_steps, not a silent hang. A wall-clock timeout, because steps don't bound time when a tool is slow. A cumulative token budget, because the history grows every iteration and cost explodes even under the step cap. And cycle detection — if the same idempotency key repeats N times in a trace, the model is stuck, stop it.

For unintended actions the key is separating reads from writes. Reads — search, calculator, lookup — run unattended and are safe to retry. Writes — create ticket, refund, send email — carry an idempotency key and sit behind an approval gate; the model's word alone never executes a write. Plus least privilege: the agent only gets the tools the task needs, because every tool is a failure mode and an attack surface. And a global kill switch I can flip without a code deploy.

And observability closes the loop — every step is logged pre- and post-execution, so I can reconstruct exactly what ran, in what order, and detect an unintended action after the fact."

**Follow-up:** *"Why both a step cap and a timeout?"* → "They bound different things — iterations vs wall time. A slow API blows your latency budget inside a single step."

**Follow-up:** *"What does your max_steps stop look like in the log?"* → "A post_execution record with event max_steps_reached, answer null, stop_reason max_steps — and I've tested it fires: I set max_steps=2 on a 4-step task and got exactly that."

---

## Q3. Which actions need human approval?

**Answer:**
"I classify actions by blast radius and reversibility. Reads and computation — search, calculator, read-only lookup — no gate. Reversible low-value writes like an internal note — audit only. Anything that changes state other people see, like creating a ticket or updating a record — approval. Irreversible or financial — refunds, charges, deletes — approval plus idempotency. External communication — email, customer message — approval, because it can't be recalled.

The design of the checkpoint matters more than the classification. The agent pauses at awaiting_approval — it doesn't poll or retry. The approval is bound to a specific call's idempotency key and exact args, so there's no blanket 'approve all refunds.' Execution on approval is compare-and-set, so two approvers clicking at once can't both execute. The human sees the tool, the args, and the observation history that led there — not a blank check. Pending approvals expire. And denial is a first-class logged outcome — a post_execution record with approved false — because that's evidence the gate was actually enforced, not just configured."

**Follow-up:** *"What if the model proposes different args after a denial?"* → "New args, new idempotency key, new approval. The approval binds to the exact call."

**Follow-up:** *"How do you stop an approval from being replayed?"* → "Compare-and-set on the state transition plus expiry — an approved-but-never-executed action doesn't stay armed."

---

## Q4. How do you design tool schemas so the model uses them reliably?

**Answer:**
"Optimizing tools is often more impactful than optimizing the prompt — a good tool eliminates a class of bad calls before the model reasons about it.

Four rules I actually use. First, the name describes the action, not the mechanism — calculate_proration, not math_helper. Second, the description is what it does plus when to use it — the 'when' is the trigger, and most 'the model didn't use my tool' bugs are a missing trigger, not a missing description. I'll even add 'when not to use it' if there's a tempting wrong case. Third, every field typed with constraints and enums where possible, required fields explicit — so malformed args fail at the schema boundary, not in the tool. Fourth, the return shape is predictable — in my agent the search tool returns clean text with doc_id and score headers, not raw numpy floats, so the model doesn't mis-parse and retry.

And the tool defends itself at the boundary — validates and clamps args before execution. Few tools, distinct jobs: tool-choice accuracy drops as overlapping tools pile up."

**Follow-up:** *"Example of a schema you fixed?"* → "My search_docs description says use it for policy content, rules, eligibility, or when a citation is needed — because without that 'when,' the model would answer policy questions from memory instead of retrieving."

**Follow-up:** *"How do you test tool schemas?"* → "Run the same question set against the agent and count wrong-tool or no-tool-call rates — it's a measurable, not a vibe."

---

## Q5. How do you trace a multi-step agent run end-to-end?

**Answer:**
"One trace_id per run, stamped on every log line — every LLM call, every tool call, every answer. Within a trace, a step counter, and each tool execution writes two records: a pre_execution record before the tool runs — tool name, exact args, idempotency key, whether it was deduped — and a post_execution record after, with latency and output size. The pre/post pair is the key: an unpaired pre_execution means a crash or an incident, and a pre_execution is the evidence a gate was enforced before the action.

On top of that I can join on idempotency_key to prove a call executed once — the same key showing deduped false then deduped true with latency 0 is the dedupe proof. And for compliance I'd add a prev_hash chain so a tampered or deleted line is detectable — the schema's already shaped for it.

For the interview punchline: I can take a trace_id and reconstruct the whole run — what the model thought, what it called, what came back, how long it took, and whether anything was deduped, denied, or gated — which is exactly what an incident review needs."

**Follow-up:** *"How does this cross services?"* → "trace_id propagates as a header or a field through every hop; the log store is append-only and queryable by trace_id."

**Follow-up:** *"What's the one field you'd never drop?"* → "record_phase with the pre_execution timestamp — it's the only proof the gate happened before the action."

---

## Quick-reference numbers to have ready

| Fact | Value |
| :--- | :--- |
| Tools in the agent | 3 — search_docs, calculator, lookup |
| Default max_steps | 6 (demo), 10–15 production |
| Idempotency key | hash(tool + canonical args) |
| Dedupe proof | `calculator:c80b12c5` — `deduped:false, 0.1ms` → `deduped:true, 0.0ms` |
| Step-cap proof | `max_steps=2` on 4-step task → `stop_reason:"max_steps"`, `answer:null` |
| Error compounding | 0.95^15 ≈ 46% — why multi-agent is not the default |
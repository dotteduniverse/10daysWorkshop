from __future__ import annotations

import argparse
import json
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


# ---------------------------------------------------------------------------
# Observability: OTEL-like spans
# ---------------------------------------------------------------------------

@dataclass
class Span:
    trace_id: str
    span_id: str
    name: str
    start_ns: int
    end_ns: Optional[int] = None
    attributes: Dict[str, Any] = field(default_factory=dict)


class Tracer:
    def __init__(self) -> None:
        self.spans: List[Span] = []

    @contextmanager
    def span(self, name: str, **attrs: Any):
        s = Span(
            trace_id=uuid.uuid4().hex,
            span_id=uuid.uuid4().hex,
            name=name,
            start_ns=time.perf_counter_ns(),
            attributes=dict(attrs),
        )
        self.spans.append(s)
        try:
            yield s
        finally:
            s.end_ns = time.perf_counter_ns()

    def export_otel_like(self) -> List[Dict[str, Any]]:
        out = []
        for s in self.spans:
            end = s.end_ns or time.perf_counter_ns()
            out.append(
                {
                    "name": s.name,
                    "trace_id": s.trace_id,
                    "span_id": s.span_id,
                    "duration_ms": round((end - s.start_ns) / 1_000_000, 3),
                    "attributes": s.attributes,
                }
            )
        return out


# ---------------------------------------------------------------------------
# Policy: deterministic allow/deny before tool execution
# ---------------------------------------------------------------------------

@dataclass
class PolicyDecision:
    allowed: bool
    reason: str


class Policy:
    def __init__(self, rules: List[Dict[str, str]]) -> None:
        self.rules = rules

    def evaluate(self, actor: str, tool_name: str, args: Dict[str, Any]) -> PolicyDecision:
        for rule in self.rules:
            actor_match = rule.get("actor", "*") in ("*", actor)
            tool_match = rule.get("tool", "*") in ("*", tool_name)
            if actor_match and tool_match:
                effect = rule.get("effect", "deny")
                reason = rule.get("reason", effect)
                if effect == "deny":
                    return PolicyDecision(False, reason)
                return PolicyDecision(True, reason)
        return PolicyDecision(False, "default deny: no matching allow rule")


# ---------------------------------------------------------------------------
# Gateway: tool registry, semantic-ish search, policy intercept
# ---------------------------------------------------------------------------

class Gateway:
    def __init__(self, policy: Policy, tracer: Tracer) -> None:
        self.policy = policy
        self.tracer = tracer
        self.tools: Dict[str, Dict[str, Any]] = {}
        self.call_counts: Dict[str, int] = {}
        self.denied_counts: Dict[str, int] = {}

    def register(self, name: str, fn: Callable[..., Any], description: str) -> None:
        self.tools[name] = {"fn": fn, "description": description}
        self.call_counts[name] = 0
        self.denied_counts[name] = 0

    @staticmethod
    def _tokens(text: str) -> set[str]:
        return {t.strip(".,:;!?()[]{}").lower() for t in text.split() if t.strip()}

    def search(self, query: str, top_k: int = 3) -> List[str]:
        q = self._tokens(query)
        scored: List[tuple[int, str]] = []
        for name, meta in self.tools.items():
            hay = self._tokens(name + " " + meta["description"])
            scored.append((len(q & hay), name))
        scored.sort(reverse=True)
        picked = [name for score, name in scored[:top_k] if score > 0]
        return picked if picked else list(self.tools)[:top_k]

    def invoke(self, actor: str, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        with self.tracer.span("gateway.invoke", tool=tool_name, actor=actor) as span:
            decision = self.policy.evaluate(actor, tool_name, args)
            span.attributes["policy_allowed"] = decision.allowed
            span.attributes["policy_reason"] = decision.reason

            if not decision.allowed:
                self.denied_counts[tool_name] = self.denied_counts.get(tool_name, 0) + 1
                return {
                    "ok": False,
                    "denied": True,
                    "tool": tool_name,
                    "reason": decision.reason,
                }

            self.call_counts[tool_name] = self.call_counts.get(tool_name, 0) + 1
            try:
                result = self.tools[tool_name]["fn"](**args)
                return {"ok": True, "denied": False, "tool": tool_name, "result": result}
            except Exception as exc:
                return {"ok": False, "denied": False, "tool": tool_name, "error": str(exc)}


# ---------------------------------------------------------------------------
# Runtime: per-session microVM semantics
# ---------------------------------------------------------------------------

class RuntimeSession:
    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.microvm_id = "microvm-" + uuid.uuid4().hex[:12]
        self.state: Dict[str, Any] = {}
        self.terminated = False

    def run(self, agent_fn: Callable[["RuntimeSession", Dict[str, Any]], Any], payload: Dict[str, Any]) -> Any:
        if self.terminated:
            raise RuntimeError("session is terminated")
        return agent_fn(self, payload)

    def terminate(self) -> None:
        self.state.clear()
        self.terminated = True


# ---------------------------------------------------------------------------
# Memory: short-term events + async long-term extraction by namespace
# ---------------------------------------------------------------------------

class Memory:
    def __init__(self) -> None:
        self.short_term: List[Dict[str, Any]] = []
        self.long_term: Dict[str, List[Dict[str, Any]]] = {}
        self.pending: List[Dict[str, Any]] = []

    def add_event(self, actor: str, session_id: str, role: str, content: str) -> None:
        event = {
            "actor": actor,
            "session_id": session_id,
            "role": role,
            "content": content,
            "ts": time.time(),
        }
        self.short_term.append(event)
        self.pending.append(event)

    def extract_pending(self) -> int:
        extracted = 0
        for event in self.pending:
            text = event["content"].lower()
            if "prefers" in text:
                strategy = "userPreference"
            elif " is " in text or " are " in text:
                strategy = "semantic"
            else:
                strategy = "summary"
            namespace = f"/actors/{event['actor']}/"
            record = {
                "strategy": strategy,
                "namespace": namespace,
                "text": event["content"],
                "source_session": event["session_id"],
            }
            self.long_term.setdefault(namespace, []).append(record)
            extracted += 1
        self.pending.clear()
        return extracted

    def search(self, namespace: str, query: str) -> List[Dict[str, Any]]:
        q = query.lower()
        return [r for r in self.long_term.get(namespace, []) if q in r["text"].lower()]


# ---------------------------------------------------------------------------
# Identity: inbound auth + OBO token exchange simulation
# ---------------------------------------------------------------------------

class Identity:
    def __init__(self) -> None:
        self.users = {
            "alice": {"sub": "alice", "roles": ["user"]},
            "bob": {"sub": "bob", "roles": ["user"]},
        }

    def inbound(self, user: str) -> Dict[str, Any]:
        if user not in self.users:
            raise ValueError(f"unknown user: {user}")
        return {"sub": user, "roles": list(self.users[user]["roles"])}

    def obo_exchange(self, user: str, audience: str) -> Dict[str, Any]:
        return {
            "sub": user,
            "aud": audience,
            "scope": "read",
            "grant": "TOKEN_EXCHANGE",
            "note": "simulated OBO: narrower token for downstream API",
        }


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

def calculator(expression: str) -> float:
    allowed = set("0123456789+-*/(). ")
    if not expression or any(ch not in allowed for ch in expression):
        raise ValueError("unsafe expression")
    return eval(expression, {"__builtins__": {}}, {})


def search_docs(query: str) -> str:
    return f"doc result for: {query}"


def lookup(key: str) -> Dict[str, str]:
    return {"key": key, "value": "sensitive-record"}


# ---------------------------------------------------------------------------
# Agent function
# ---------------------------------------------------------------------------

def simple_agent(session: RuntimeSession, payload: Dict[str, Any]) -> Dict[str, Any]:
    gateway: Gateway = payload["gateway"]
    memory: Memory = payload["memory"]
    actor: str = payload["actor"]
    query: str = payload["query"]

    memory.add_event(actor, session.session_id, "user", query)
    tool_names = gateway.search(query)
    results = []

    for name in tool_names[:2]:
        if name == "calculator":
            res = gateway.invoke(actor, "calculator", {"expression": "2+2"})
        elif name == "search_docs":
            res = gateway.invoke(actor, "search_docs", {"query": query})
        elif name == "lookup":
            res = gateway.invoke(actor, "lookup", {"key": "customer-42"})
        else:
            res = {"ok": False, "tool": name, "error": "no demo args"}
        results.append({"tool": name, "result": res})

    return {
        "session_id": session.session_id,
        "microvm_id": session.microvm_id,
        "searched_tools": tool_names,
        "results": results,
    }


def build_gateway(tracer: Tracer, allow_lookup: bool = False) -> Gateway:
    rules = [
    {"actor": "alice", "tool": "calculator", "effect": "allow", "reason": "alice may calculate"},
    {"actor": "alice", "tool": "search_docs", "effect": "allow", "reason": "alice may search docs"},
    {"actor": "bob", "tool": "search_docs", "effect": "allow", "reason": "bob may search docs"},
    ]
    if allow_lookup:
        rules.append({"actor": "alice", "tool": "lookup", "effect": "allow", "reason": "BREAKAGE: lookup allowed"})
    else:
        rules.append({"actor": "alice", "tool": "lookup", "effect": "deny", "reason": "lookup is restricted"})
    policy = Policy(rules)
    gateway = Gateway(policy, tracer)
    gateway.register("calculator", calculator, "calculate arithmetic expression")
    gateway.register("search_docs", search_docs, "search internal documentation")
    gateway.register("lookup", lookup, "lookup sensitive customer record")
    return gateway


# ---------------------------------------------------------------------------
# Demos
# ---------------------------------------------------------------------------

def demo_simple() -> None:
    tracer = Tracer()
    gateway = build_gateway(tracer)
    memory = Memory()
    identity = Identity()
    session = RuntimeSession("session-alice-001")
    session.state["secret"] = "alice-only"

    payload = {
        "gateway": gateway,
        "memory": memory,
        "actor": "alice",
        "query": "calculate 2+2 and search docs",
        "inbound": identity.inbound("alice"),
    }
    out = session.run(simple_agent, payload)
    print("SIMPLE:")
    print(json.dumps(out, indent=2, default=str))
    print("CALL_COUNTS:", gateway.call_counts)
    print("DENIED_COUNTS:", gateway.denied_counts)


def demo_complex() -> None:
    tracer = Tracer()
    gateway = build_gateway(tracer)
    memory = Memory()
    identity = Identity()

    session_a = RuntimeSession("session-alice-002")
    session_b = RuntimeSession("session-bob-001")
    session_a.state["secret"] = "alice-only"
    session_b.state["secret"] = "bob-only"

    session_a.run(simple_agent, {"gateway": gateway, "memory": memory, "actor": "alice", "query": "alice prefers dark mode"})
    session_b.run(simple_agent, {"gateway": gateway, "memory": memory, "actor": "bob", "query": "bob is a platform engineer"})

    before = {k: len(v) for k, v in memory.long_term.items()}
    extracted = memory.extract_pending()
    after = {k: len(v) for k, v in memory.long_term.items()}

    denied = gateway.invoke("alice", "lookup", {"key": "customer-42"})
    obo = identity.obo_exchange("alice", "https://api.github.com/")

    print("COMPLEX:")
    print(json.dumps({
        "long_term_before_extract": before,
        "extracted_now": extracted,
        "long_term_after_extract": after,
        "alice_search_dark": memory.search("/actors/alice/", "dark"),
        "bob_search_platform": memory.search("/actors/bob/", "platform"),
        "denied_lookup": denied,
        "call_counts_after_denied": gateway.call_counts,
        "denied_counts": gateway.denied_counts,
        "obo_token": obo,
        "session_a_state_before_terminate": dict(session_a.state),
        "session_b_state": dict(session_b.state),
    }, indent=2, default=str))

    session_a.terminate()
    print("SESSION_A_TERMINATED:", session_a.terminated)
    print("SESSION_A_STATE_AFTER_TERMINATE:", session_a.state)


def demo_prod_like() -> None:
    tracer = Tracer()
    gateway = build_gateway(tracer)
    session = RuntimeSession("session-prod-like-001")
    session.state["tenant"] = "tenant-a"

    payload = {"gateway": gateway, "memory": Memory(), "actor": "alice", "query": "search docs and calculate 2+2"}
    out = session.run(simple_agent, payload)

    print("PROD_LIKE:")
    print(json.dumps({
        "agent_output": out,
        "otel_like_spans": tracer.export_otel_like(),
    }, indent=2, default=str))


def demo_breakage() -> None:
    tracer_normal = Tracer()
    gateway_normal = build_gateway(tracer_normal, allow_lookup=False)
    normal = gateway_normal.invoke("alice", "lookup", {"key": "customer-42"})

    tracer_broken = Tracer()
    gateway_broken = build_gateway(tracer_broken, allow_lookup=True)
    broken = gateway_broken.invoke("alice", "lookup", {"key": "customer-42"})

    print("BREAKAGE:")
    print(json.dumps({
        "normal_policy_lookup": normal,
        "normal_call_counts": gateway_normal.call_counts,
        "broken_policy_lookup": broken,
        "broken_call_counts": gateway_broken.call_counts,
    }, indent=2, default=str))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--break-policy", action="store_true", help="deliberately allow restricted lookup")
    args = parser.parse_args()

    demo_simple()
    demo_complex()
    demo_prod_like()
    if args.break_policy:
        demo_breakage()


if __name__ == "__main__":
    main()
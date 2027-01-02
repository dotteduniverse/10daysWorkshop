"""
Day 7 artifact: On-prem vLLM local stand-in.

A stdlib-only HTTP server that speaks the OpenAI Chat Completions wire format,
so the SAME client code that points at Groq or at a real vLLM endpoint
(http://<host>:8000/v1) can point at this stub. Proves: endpoint is config,
not code.

Run:
    python Day7/vllm_stub_server.py
    (listens on 127.0.0.1:8000)

Endpoints:
    GET  /v1/models
    POST /v1/chat/completions

No third-party deps. No GPU. No live LLM call. Deterministic stub responses.
"""

import json
import sys
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = 8000

# The model name the stub advertises. In a real vLLM deployment this would be
# whatever you passed to `vllm serve <model>`. Client code should treat this as
# config, not a hardcoded constant.
STUB_MODEL = "stub/on-prem-vllm-standin"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stub_completion(model: str, messages: list, max_tokens: int = 64) -> dict:
    """
    Build a deterministic, OpenAI-shaped chat completion response.

    The content echoes the last user message so a client can verify round-trip
    wiring without a live model.
    """
    last_user = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            last_user = m.get("content", "")
            break

    reply = f"[stub:{model}] echo: {last_user}".strip()

    prompt_tokens = sum(len(str(m.get("content", "")).split()) for m in messages)
    completion_tokens = len(reply.split())

    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
        "object": "chat.completion",
        "created": int(datetime.now(timezone.utc).timestamp()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": reply},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


class StubHandler(BaseHTTPRequestHandler):
    server_version = "vllm-stub/1.0"

    def log_message(self, fmt, *args):
        # Keep stdout clean; one-line request log.
        sys.stderr.write(f"[vllm-stub] {self.address_string()} - {fmt % args}\n")

    def _send_json(self, status: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def do_GET(self):
        if self.path.rstrip("/") == "/v1/models":
            self._send_json(
                200,
                {
                    "object": "list",
                    "data": [
                        {
                            "id": STUB_MODEL,
                            "object": "model",
                            "created": int(datetime.now(timezone.utc).timestamp()),
                            "owned_by": "local-stub",
                        }
                    ],
                },
            )
            return
        self._send_json(404, {"error": {"message": f"unknown path {self.path}"}})

    def do_POST(self):
        if self.path.rstrip("/") != "/v1/chat/completions":
            self._send_json(404, {"error": {"message": f"unknown path {self.path}"}})
            return

        try:
            req = self._read_json()
        except Exception as e:
            self._send_json(400, {"error": {"message": f"invalid JSON: {e}"}})
            return

        model = req.get("model")
        messages = req.get("messages")
        if not model or not isinstance(messages, list):
            self._send_json(
                400,
                {"error": {"message": "request must include 'model' and 'messages'"}},
            )
            return

        # Contract choice (documented): unknown model -> 404, not silent accept.
        # A real vLLM returns 404 for a model it is not serving.
        if model != STUB_MODEL:
            self._send_json(
                404,
                {
                    "error": {
                        "message": f"model '{model}' not found; serving '{STUB_MODEL}'"
                    }
                },
            )
            return

                # Fault injection via a magic header — no file edits needed to test breakage.
        fault = self.headers.get("X-Fault", "")
        if fault == "no_usage":
            max_tokens = int(req.get("max_tokens", 64) or 64)
            resp = _stub_completion(model, messages, max_tokens)
            resp.pop("usage", None)
            self._send_json(200, resp)
            return
        if fault == "server_error":
            self._send_json(500, {"error": {"message": "injected server error"}})
            return

        max_tokens = int(req.get("max_tokens", 64) or 64)
        resp = _stub_completion(model, messages, max_tokens)
        self._send_json(200, resp)


def main():
    server = ThreadingHTTPServer((HOST, PORT), StubHandler)
    sys.stderr.write(f"[vllm-stub] listening on http://{HOST}:{PORT}/v1\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\n[vllm-stub] shutting down\n")
        server.shutdown()


if __name__ == "__main__":
    main()
# Day 7 — On-Prem vLLM: Local OpenAI-Compatible Stand-In

## Run
```powershell
.venv\Scripts\python.exe Day7\vllm_stub_server.py
# listens on http://127.0.0.1:8000/v1

Invoke-RestMethod -Uri "http://127.0.0.1:8000/v1/models" -Method Get | ConvertTo-Json -Depth 5

$body = @{
  model      = "stub/on-prem-vllm-standin"
  messages   = @(@{ role = "user"; content = "hello from the client" })
  max_tokens = 32
} | ConvertTo-Json -Depth 5

Invoke-RestMethod -Uri "http://127.0.0.1:8000/v1/chat/completions" `
  -Method Post -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 5

  Breakage (fault injection — no file edits)
#	Fault	How to trigger	Observed	Error class	Handling policy
1	Server down	stop the server, re-run call	Unable to connect to the remote server (fast)	transport	retry w/ backoff, circuit breaker
2	Missing usage	-Headers @{ "X-Fault" = "no_usage" }	200, choices intact, no usage	contract violation	validate required fields at boundary
3	Unknown model	model = "no-such-model"	404 + error body	client error (4xx)	do NOT retry — fix request/config
4	Server error	-Headers @{ "X-Fault" = "server_error" }	500	server error (5xx)	retry (idempotent), fallback
Live wiring proof (1 call, key from env — never hardcode)
powershell
$env:GROQ_API_KEY = "<your key>"
$liveBody = @{
  model      = "openai/gpt-oss-120b"
  messages   = @(@{ role = "user"; content = "Reply with exactly: wiring-ok" })
  max_tokens = 64
} | ConvertTo-Json -Depth 5
Invoke-RestMethod -Uri "https://api.groq.com/openai/v1/chat/completions" `
  -Method Post -ContentType "application/json" `
  -Headers @{ Authorization = "Bearer $env:GROQ_API_KEY" } `
  -Body $liveBody | ConvertTo-Json -Depth 5
Note: gpt-oss-120b is a reasoning model — max_tokens must cover reasoning tokens + output;
content can be empty while reasoning is populated. Groq adds vendor fields
(x_groq, usage_breakdown, timing); a real vLLM will not — don't over-validate extras.

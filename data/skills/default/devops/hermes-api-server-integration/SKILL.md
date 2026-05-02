---
name: hermes-api-server-integration
description: "Expose Hermes Agent as an OpenAI-compatible API backend to integrate with external tools (OpenClaw, Open WebUI, LobeChat, LibreChat, etc.) for multi-agent collaboration or unified frontends."
triggers:
  - "Connect Hermes to OpenClaw/Open WebUI/LobeChat/any frontend"
  - "Use Hermes as a backend/model for another agent framework"
  - "Make two AI agents talk to each other through an API bridge"
  - "hermes-api-server or API_SERVER or port 8642 mentioned"
---

# Hermes API Server Integration

Hermes Agent includes a built-in OpenAI-compatible API server (port 8642 by default). This lets any tool that speaks the OpenAI Chat Completions protocol use Hermes as a backend — OpenClaw, Open WebUI, LobeChat, LibreChat, AnythingLLM, VS Code extensions, custom scripts, etc.

## Quick Start — Enable and start

```bash
# Add to ~/.hermes/.env
echo "API_SERVER_ENABLED=true" >> ~/.hermes/.env

# Start Hermes gateway (API server starts alongside it)
hermes gateway run --quiet &
```

Verify:

```bash
# Health check
curl -s http://127.0.0.1:8642/health
# >> {"status":"ok","platform":"hermes-agent"}

# List models
curl -s http://127.0.0.1:8642/v1/models
# >> model "hermes-agent" available

# Quick chat
curl -s -X POST http://127.0.0.1:8642/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"hermes-agent","messages":[{"role":"user","content":"Hello"}],"max_tokens":50}'
```

The model ID is always `hermes-agent`. Hermes uses whatever model is configured in its own `~/.hermes/config.yaml` (the API server is a proxy — it delegates to the real LLM provider behind the scenes).

## Available endpoints

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/health` | Health check |
| GET | `/v1/models` | List available models |
| POST | `/v1/chat/completions` | Standard Chat Completions (stateless; optional session via `X-Hermes-Session-Id` header) |
| POST | `/v1/responses` | Responses API (stateful via `previous_response_id`) |
| POST | `/v1/runs` | Start async run, returns `run_id` (202) |
| GET | `/v1/runs/{run_id}/events` | SSE stream of lifecycle events |

## Security

By default the API server has **no authentication** — any process on localhost can call it. For production:

```bash
echo "API_SERVER_KEY=your-secret-key" >> ~/.hermes/.env
# Clients must send: Authorization: Bearer your-secret-key
```

The API server binds to `127.0.0.1:8642` by default. Change:

```bash
API_SERVER_HOST=0.0.0.0      # allow LAN access
API_SERVER_PORT=9000         # custom port
API_SERVER_CORS_ORIGINS="http://localhost:3000"
```

## Integration: OpenClaw

OpenClaw uses custom model providers in `~/.openclaw/openclaw.json`. Add under `models.providers`:

```json
"custom-hermes": {
  "api": "openai-completions",
  "apiKey": "no-key",
  "auth": "api-key",
  "baseUrl": "http://127.0.0.1:8642/v1",
  "models": [{
    "id": "hermes-agent",
    "name": "hermes-agent",
    "input": ["text"],
    "contextWindow": 1000000,
    "maxTokens": 32768,
    "reasoning": true,
    "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
    "compat": {"supportsDeveloperRole": false, "thinkingFormat": "openai"}
  }]
}
```

Also add the model alias under `agents.defaults.models`:

```json
"custom-hermes/hermes-agent": { "alias": "hermes-agent" }
```

Then create an OpenClaw agent:

```bash
openclaw agents add "hermes-agent" \
  --model "custom-hermes/hermes-agent" \
  --workspace "/home/$USER/workspace" \
  --agent-dir "/home/$USER/.openclaw/agents/hermes-agent" \
  --non-interactive
```

Restart OpenClaw gateway: `systemctl --user restart openclaw-gateway.service`

The Hermes-backed agent now appears in ClawPanel. Selecting it routes conversations through Hermes.

## Integration: Open WebUI / LobeChat / Any OpenAI-compatible frontend

Point the frontend at `http://127.0.0.1:8642/v1` as a custom OpenAI endpoint. Model name: `hermes-agent`. If API key is required by the frontend, use `no-key` (or the actual key if `API_SERVER_KEY` is set).

## Integration: Custom Python scripts

```python
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:8642/v1", api_key="no-key")
response = client.chat.completions.create(
    model="hermes-agent",
    messages=[{"role": "user", "content": "Summarize this..."}]
)
print(response.choices[0].message.content)
```

## Running as a systemd service

```bash
hermes gateway install   # install background service
hermes gateway start     # start it
hermes gateway restart   # restart after config changes
hermes gateway status    # check status
```

## Verification — test the connection end-to-end

After configuring the OpenClaw provider, use this debugging workflow before testing in ClawPanel:

```bash
# Step 1: Quick network test — can we reach Hermes from Node.js?
node -e "fetch('http://127.0.0.1:8642/health').then(r=>r.text()).then(console.log)"
# Expected: {"status":"ok","platform":"hermes-agent"}

# Step 2: Test via OpenClaw CLI (bypasses gateway, tests provider config directly)
# NOTE: this may take 30-60s; run in background with a timeout
timeout 60 openclaw agent --agent "hermes-agent" --local \
  --message "Reply with only the word: pong" --json &
```

Then check the OpenClaw log file for the result (the CLI may time out even though the run completed):

```bash
# Check the log for the most recent agent run:
grep "finalAssistantRawText" /tmp/openclaw/openclaw-*.log | tail -1 | \
  python3 -c "import json,sys; d=json.loads(sys.stdin.read()); 
m=json.loads(d['0'])['meta']; 
print(f'reply: {m[\"finalAssistantRawText\"]}');
print(f'model: {m[\"agentMeta\"][\"provider\"]}/{m[\"agentMeta\"][\"model\"]}');
print(f'fallback: {m[\"executionTrace\"][\"fallbackUsed\"]}')"
```

A successful test shows:
- `reply: pong` (or your test message's expected response)
- `model: custom-hermes/hermes-agent`
- `fallback: False`

If `fallback: True` or `model: custom-minimax/MiniMax-M2.7`, check the Troubleshooting section.

### Step 3: Monitor Hermes for incoming traffic

```bash
# Watch Hermes for new POST requests (run this before testing in ClawPanel):
grep "POST /v1/chat" ~/.hermes/logs/gateway.log | tail -3
```

If this shows 0 requests after sending a message in ClawPanel, **Hermes was never reached** — OpenClaw silently fell back to another model. See the "HTTP_PROXY breaks localhost" pitfall below.

## Pitfalls

- **HTTP_PROXY breaks localhost → Hermes (SILENT fallback)**: If OpenClaw's systemd service has `HTTP_PROXY=http://...` (common in WSL with Windows proxy), OpenClaw's undici HTTP client routes ALL requests through that proxy — including `http://127.0.0.1:8642`. The proxy can't reach WSL's localhost, so Hermes calls timeout. OpenClaw then silently falls back to the next model (e.g. MiniMax). **Fix**: Add `NO_PROXY=127.0.0.1,localhost,::1` and `no_proxy=127.0.0.1,localhost,::1` to the gateway systemd service:

  ```ini
  # In ~/.config/systemd/user/openclaw-gateway.service
  Environment=NO_PROXY=127.0.0.1,localhost,::1
  
  # Then reload and restart:
  systemctl --user daemon-reload
  systemctl --user restart openclaw-gateway.service
  ```

  Verify NO_PROXY is in effect: `cat /proc/$(pgrep -f openclaw-gateway)/environ | tr '\0' '\n' | grep NO_PROXY`

  **How to detect this**: OpenClaw log shows `"error":"LLM request failed: network connection error."` followed immediately by `model fallback decision: ... next=custom-minimax/MiniMax-M2.7`. The user sees responses but they come from the fallback model, not Hermes.

- **Port 8642 already in use**: Hermes gateway starts all enabled platforms, not just api_server. Check with `ss -tlnp | grep 8642`.
- **Hermes gateway vs OpenClaw gateway**: They are separate processes with separate ports. Don't try to replace one with the other — they serve different purposes.
- **API key from config.yaml takes precedence**: If you set `API_SERVER_KEY` but requests still fail, check that `model.api_key` in `~/.hermes/config.yaml` isn't blank or masked. Python's `yaml.dump()` silently masks `sk-cp-` prefixed keys.
- **Hermes won't act as a "channel" in OpenClaw out of the box**: The API server makes Hermes appear as a **model provider**, not a messaging channel. For true inter-agent messaging, a webhook bridge or custom channel plugin is needed.
- **If OpenClaw gateway can't reach Hermes**: Verify Hermes gateway is running (`ps aux | grep "hermes gateway"`), port 8642 is listening (`ss -tlnp | grep 8642`), and Hermes gateway logs at `~/.hermes/logs/gateway.log` show no errors.

- **Systematic connectivity debugging workflow** — when Hermes appears configured in ClawPanel but responses come from the wrong model (e.g. MiniMax instead of Hermes):

  1. **Check Hermes received any requests**: `grep "aiohttp.access.*POST" ~/.hermes/logs/gateway.log | tail -5` — if zero POST requests after the fix, OpenClaw never reached Hermes.
  2. **Check OpenClaw logs for fallback**: `grep "model-fallback\|fallbackUsed\|embedded_run_agent_end" /tmp/openclaw/openclaw-*.log | tail -10` — look for `"isError":true` + `"error":"LLM request failed: network connection error."` + `"nextCandidateModel":"MiniMax-M2.7"`. This triplet means Hermes was attempted but failed, and OpenClaw silently fell back to the next model.
  3. **Verify NO_PROXY actually reached the node process**: `cat /proc/$(pgrep -f "node.*openclaw.*dist/index" | tail -1)/environ | tr '\0' '\n' | grep NO_PROXY` — Node.js child processes of the gateway may not inherit Environment variables if started before the restart. A blank result means the proxy is still intercepting.
  4. **Isolate HTTP client**: `node -e "fetch('http://127.0.0.1:8642/health').then(r=>r.text()).then(console.log).catch(e=>console.log(e.message))"` — if Node's fetch() works but OpenClaw doesn't, the issue is inside OpenClaw's provider dispatch, not the network.
  5. **Test with `openclaw agent --local`**: This bypasses the gateway entirely and tests the provider config directly. It may appear to timeout (>35s) but check the OpenClaw log file — the run often completes. Look for `"fallbackUsed":false` and `"winnerProvider":"custom-hermes"` to confirm success.

- **API key masking in provider config**: OpenClaw's config stores API keys. For no-auth endpoints like Hermes, use `"apiKey":"no-key"` NOT a blank string — some provider dispatch paths may reject empty keys.
- **Systemd Environment propagation**: When adding `Environment=NO_PROXY=...` to a systemd user service, the variable only reaches the service's main process. Child Node.js worker processes spawned later by the gateway may NOT inherit it if they were forked before the restart. Always run `systemctl --user stop` first, then `systemctl --user start` (not just `restart`) to ensure a clean process tree. Verify with `cat /proc/<node_pid>/environ | tr '\0' '\n' | grep NO_PROXY`.
- **Context/memory is not shared between OpenClaw and Hermes**: Each framework maintains its own sessions and memory. The API server is stateless by default — use `X-Hermes-Session-Id` header for session continuity (see Session Continuity section below).

## Session Continuity

Hermes API returns `X-Hermes-Session-Id: api-xxxxxxxxxxxxxxxx` in the response header. Subsequent requests MUST include this header to continue the same session. **Critical detail**: the real session ID is in the RESPONSE HEADER (`X-Hermes-Session-Id: api-xxx`), NOT in the OpenAI-format response body `"id"` field (which is a chat completion ID, not a session ID). Sending the wrong value causes 403 errors.

Session continuation **requires `API_SERVER_KEY` to be set** — without it, Hermes rejects `X-Hermes-Session-Id` with 403:

```bash
echo "API_SERVER_KEY=your-secret" >> ~/.hermes/.env
# Restart hermes gateway
```

The client must then send `Authorization: Bearer <key>` with every request.

## Bridge Proxy — eliminate system prompt waste

When OpenClaw calls Hermes as a model provider, OpenClaw's agent pipeline injects a 35K+ token system prompt (tools, skills, workspace files) into EVERY request BEFORE forwarding to the model. This means every message to Hermes includes OpenClaw's full system prompt PLUS Hermes' own system prompt — ~50K+ tokens wasted per round.

**Fix**: Put a lightweight aiohttp bridge proxy between OpenClaw and Hermes that strips OpenClaw's system prompt:

```
OpenClaw Gateway → Bridge (8645) → Hermes API (8642)
  full messages                    user message only
  system(35K) + user               Hermes owns context
```

The bridge:
1. Receives the full OpenAI-format request from OpenClaw
2. Extracts ONLY the last user message (drops all system messages). **Important**: OpenClaw sends `content` as an array `[{"type":"text","text":"..."}]` — must normalize to plain string.
3. Forwards to Hermes with `X-Hermes-Session-Id` and `Authorization: Bearer` for session continuity
4. Returns Hermes' response — **must NOT add extra fields** to the OpenAI response body (e.g. adding `hermes_session_id` breaks OpenClaw's parser → `payloads=0` error)
5. Maintains a local `openclaw_key → hermes_session_id` mapping in `~/.openclaw/hermes-bridge-sessions.json`
6. Handles both `/v1/chat/completions` and `/v1/responses` endpoints (OpenClaw may use either)
7. Includes a catch-all route on `/v1/*` that logs unexpected requests — used to discover which endpoint OpenClaw actually calls

**Token savings**: ~69% per round (cuts OpenClaw's 35K system prompt from every request).

**Implementation** (~230 lines of Python, see `references/hermes-bridge.py`):

```python
# Key logic — normalize content (OpenClaw sends arrays):
user_messages = [m for m in messages if m.get("role") == "user"]
last_user = user_messages[-1]["content"]
# OpenClaw sends content as array like [{"type":"text","text":"..."}]
if isinstance(last_user, list):
    parts = [str(i.get("text","")) for i in last_user 
             if isinstance(i,dict) and i.get("type") in ("text","input_text")]
    last_user = " ".join(parts) if parts else str(last_user)

hermes_payload = {"model": "hermes-agent", "messages": [{"role": "user", "content": last_user}]}

# Session continuity via response header, NOT body id:
resp_session_id = resp.headers.get("X-Hermes-Session-Id", "")
```

**Systemd service** (`~/.config/systemd/user/hermes-bridge.service`):
```ini
[Service]
ExecStart=/home/<user>/.hermes/hermes-agent/venv/bin/python3 /home/<user>/.openclaw/hermes-bridge.py
Environment=API_SERVER_KEY=your-secret
```

**Switch OpenClaw to use the bridge**:
```bash
# Change baseUrl from 8642 (direct) to 8645 (bridge)
python3 -c "
import json; c=json.load(open('~/.openclaw/openclaw.json'))
c['models']['providers']['custom-hermes']['baseUrl']='http://127.0.0.1:8645/v1'
json.dump(c, open('~/.openclaw/openclaw.json','w'), indent=2)
"
- **Existing ClawPanel/control-ui sessions may cache the fallback model**: After fixing the connection, open a **new conversation** in the UI when selecting the Hermes agent. Old sessions may still route to the fallback model.
- **Default contextWindow (128K) is too small for heavy workspaces**: Hermes config typically sets `context_length: 1000000`. If OpenClaw's provider config has `contextWindow: 128000`, prompts get truncated. Match the Hermes config value: set `contextWindow` to 1000000 and `maxTokens` to 32768 in the provider model definition.
- **Bridge response must NOT contain extra fields**: Adding non-OpenAI fields (e.g. `hermes_session_id`) to the response body causes OpenClaw to report `payloads=0` and `empty response retries exhausted`. The response must match the standard OpenAI format exactly: only `id`, `object`, `created`, `model`, `choices`, `usage`.
- **`openclaw agent --local` may timeout (>35s) even on success**: The agent runner spends 30-60s building system prompts (BOOTSTRAP.md, AGENTS.md, etc.) before making the API call. The CLI may time out but the agent run often completes. Always verify by checking the OpenClaw log file for the result, not just the CLI output.

- **Bridge response must NOT contain extra fields — `payloads=0` error**: Adding non-OpenAI fields (e.g. `hermes_session_id`) to the response body causes OpenClaw's agent runner to report `payloads=0`, then `empty response detected` → `empty response retries exhausted` → `incomplete turn detected`. The response MUST match standard OpenAI format exactly: only `id`, `object`, `created`, `model`, `choices`, `usage`. The OpenClaw gateway is stricter than the `--local` CLI about this — an extra field works in `--local` mode but breaks the control-ui gateway path.

- **OpenClaw sends message content as ARRAYS**: Content is `[{"type":"text","text":"hello"}]`, not a plain string. The bridge MUST normalize to a plain string before forwarding to Hermes. See `_normalize_content()` in the bridge reference.

- **Bridge catch-all route for endpoint discovery**: If `payloads=0` persists despite correct response format, add a catch-all route that logs ALL incoming request paths. This reveals whether OpenClaw is calling `/v1/responses` (not `/v1/chat/completions`). The bridge should handle both endpoints.

- **`payloads=0` vs `network connection error` — different root causes**: `payloads=0` means OpenClaw received a 200 response but found no usable text (response format issue). `network connection error` means the HTTP connection never succeeded (proxy/DNS/firewall). Check the OpenClaw log keyword to route debugging correctly.

- **Control-ui vs ClawPanel**: OpenClaw now has a native control-ui (accessed via gateway WebSocket at port 18789) separate from the legacy ClawPanel web UI (port 1420). When using the control-ui, ClawPanel can be removed: `systemctl --user stop/disable clawpanel.service && rm -rf ~/.local/share/clawpanel`.

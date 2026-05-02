#!/usr/bin/env python3
"""Hermes Bridge Proxy — strips OpenClaw system prompt, forwards user messages to Hermes API.

OpenClaw sends 35K+ tokens of system prompt with every request.
This bridge keeps only the last user message and forwards it to Hermes,
so Hermes manages its own context (memory, skills, tools) without duplication.

Session continuity: maps OpenClaw's X-OpenClaw-Session header → Hermes X-Hermes-Session-Id.
"""

import asyncio
import json
import logging
import os
import sys
import uuid
from pathlib import Path

import aiohttp
from aiohttp import web

# ── Config ──────────────────────────────────────────────────────────────
BRIDGE_HOST = os.getenv("HERMES_BRIDGE_HOST", "127.0.0.1")
BRIDGE_PORT = int(os.getenv("HERMES_BRIDGE_PORT", "8645"))
HERMES_API = os.getenv("HERMES_BRIDGE_HERMES_API", "http://127.0.0.1:8642")
SESSION_FILE = os.getenv(
    "HERMES_BRIDGE_SESSION_FILE",
    os.path.expanduser("~/.openclaw/hermes-bridge-sessions.json"),
)
LOG_LEVEL = os.getenv("HERMES_BRIDGE_LOG_LEVEL", "INFO")

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [bridge] %(levelname)s %(message)s",
    stream=sys.stderr,
)
log = logging.getLogger("hermes-bridge")

# ── Session mapping ─────────────────────────────────────────────────────
_sessions: dict[str, str] = {}
_session_lock = asyncio.Lock()


def _load_sessions() -> dict[str, str]:
    try:
        return json.loads(Path(SESSION_FILE).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_sessions() -> None:
    Path(SESSION_FILE).parent.mkdir(parents=True, exist_ok=True)
    Path(SESSION_FILE).write_text(json.dumps(_sessions, indent=2))


def _derive_layer_key(request: web.Request) -> str:
    """Derive a stable key from headers for session continuity."""
    session = request.headers.get("X-OpenClaw-Session", "")
    agent = request.headers.get("X-OpenClaw-Agent", "")
    if session:
        return f"agent={agent} session={session}"
    return f"ip={request.remote}"


def _make_response(content: str, model: str, usage: dict, session_id: str) -> dict:
    """Build a strictly OpenAI-compatible response. NO extra fields allowed."""
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
        "object": "chat.completion",
        "created": int(asyncio.get_event_loop().time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": usage,
    }


def _error_response(message: str, status: int = 500) -> dict:
    return {"error": {"message": message, "type": "bridge_error", "code": status}}


def _normalize_content(content) -> str:
    """Normalize message content to a plain string.

    OpenClaw sends content as an OpenAI-format array:
      [{"type": "text", "text": "hello"}, {"type": "input_text", "text": "..."}]
    """
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") in ("text", "input_text"):
                parts.append(str(item.get("text", "")))
        return " ".join(parts) if parts else str(content)
    return str(content) if not isinstance(content, str) else content


async def handle_chat_completions(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return web.json_response(_error_response("Invalid JSON"), status=400)

    messages = body.get("messages", [])
    if not messages:
        return web.json_response(_error_response("No messages"), status=400)

    user_messages = [m for m in messages if m.get("role") == "user"]
    if not user_messages:
        return web.json_response(_error_response("No user messages found"), status=400)

    last_user = _normalize_content(user_messages[-1]["content"])
    log.info("forwarding user message (%d chars): %s…", len(last_user), last_user[:80])

    layer_key = _derive_layer_key(request)
    async with _session_lock:
        hermes_session_id = _sessions.get(layer_key)

    hermes_payload = {
        "model": body.get("model", "hermes-agent"),
        "messages": [{"role": "user", "content": last_user}],
    }
    if body.get("max_tokens"):
        hermes_payload["max_tokens"] = body["max_tokens"]

    headers = {"Content-Type": "application/json"}
    if hermes_session_id:
        headers["X-Hermes-Session-Id"] = hermes_session_id
        log.info("continuing session %s…", hermes_session_id[:25])
    api_key = os.getenv("API_SERVER_KEY", "")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300)) as session:
            async with session.post(
                f"{HERMES_API}/v1/chat/completions",
                json=hermes_payload,
                headers=headers,
            ) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    log.error("Hermes returned %d: %s", resp.status, error_text[:500])
                    return web.json_response(
                        _error_response(f"Hermes error: {error_text[:200]}"),
                        status=502,
                    )

                hermes_result = await resp.json()

        choice = hermes_result.get("choices", [{}])[0]
        content = choice.get("message", {}).get("content", "")
        usage = hermes_result.get("usage", {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})

        # Hermes returns the real session ID in X-Hermes-Session-Id header (format: "api-xxx"),
        # NOT in the OpenAI-format "id" field. Using the wrong value causes 403 errors.
        resp_session_id = resp.headers.get("X-Hermes-Session-Id", "")
        effective_id = resp_session_id or hermes_session_id

        if effective_id:
            async with _session_lock:
                _sessions[layer_key] = effective_id
                _save_sessions()
            log.info("session %s mapped (from header: %s)", effective_id[:25], bool(resp_session_id))

        log.info("reply (%d chars, %d tokens): %s…", len(content), usage.get("total_tokens", 0), content[:80])
        return web.json_response(_make_response(content, hermes_payload["model"], usage, effective_id or ""))

    except asyncio.TimeoutError:
        log.error("timeout calling Hermes API")
        return web.json_response(_error_response("Hermes API timeout"), status=504)
    except aiohttp.ClientError as e:
        log.error("connection error: %s", e)
        return web.json_response(_error_response(f"Connection error: {e}"), status=502)


async def handle_health(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "hermes_api": HERMES_API})


async def handle_models(request: web.Request) -> web.Response:
    return web.json_response({
        "object": "list",
        "data": [{"id": "hermes-agent", "object": "model", "owned_by": "hermes"}],
    })


async def handle_catch_all(request: web.Request) -> web.Response:
    """Log unexpected requests for debugging — reveals what endpoint OpenClaw actually calls."""
    body = await request.text()
    log.warning("UNEXPECTED %s %s – body=%s headers=%s",
                request.method, request.path, body[:300], dict(request.headers))
    return web.json_response(
        _error_response(f"Not found: {request.path}", status=404), status=404
    )


def create_app() -> web.Application:
    app = web.Application()
    app.router.add_post("/v1/chat/completions", handle_chat_completions)
    app.router.add_post("/v1/responses", handle_chat_completions)  # OpenClaw may use Responses API
    app.router.add_get("/v1/models", handle_models)
    app.router.add_get("/health", handle_health)
    app.router.add_route("*", "/v1/{tail:.*}", handle_catch_all)  # Log unexpected paths
    return app


async def main() -> None:
    global _sessions
    _sessions = _load_sessions()
    log.info("loaded %d session(s) from %s", len(_sessions), SESSION_FILE)

    app = create_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, BRIDGE_HOST, BRIDGE_PORT)
    await site.start()

    log.info("bridge listening on http://%s:%d → %s", BRIDGE_HOST, BRIDGE_PORT, HERMES_API)
    log.info("session file: %s", SESSION_FILE)

    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("bridge stopped")

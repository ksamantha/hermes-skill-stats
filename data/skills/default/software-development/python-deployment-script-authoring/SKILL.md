---
name: python-deployment-script-authoring
description: Author self-contained deploy.py scripts for Python projects — env checks, venv, pip install, test verification, service start, health check, graceful shutdown.
tags:
  - deployment
  - setup
  - devops
  - one-click
  - python
---

# Python Deployment Script Authoring

Author a one-click `deploy.py` or `setup.py` script for a Python project. The script must be **self-contained** (stdlib only — no project venv needed to run the script itself).

## When to Use

Trigger conditions (any of):
- User says "create a one-click deploy/startup script for this project"
- User says "I need an install script that checks env, installs deps, and starts the service"
- User wants to package a Python project's full setup into a single portable script
- A project needs a "deploy and verify" entry point that works from a fresh clone

## Architecture Template

```
deploy.py  (self-contained, stdlib only)
  │
  ├── Step 1: Environment Check (python/pip/git/venv)
  ├── Step 2: Dependency Install (venv → pip install)
  ├── Step 3: Test Verification (pytest)
  ├── Step 4: Project Initialization (hss snapshot --init)
  ├── Step 5: Service Startup (background Popen)
  └── Step 6: Health Check (retry-based polling)
```

## Key Implementation Patterns

### 1. Stdlib-only Design
No external dependencies. Use only:
- `argparse`, `json`, `os`, `re`, `shutil`, `signal`, `subprocess`
- `sys`, `textwrap`, `threading`, `time`
- `datetime`, `pathlib`, `typing`
- `urllib.request` (for health checks)
- `socket` (for port checking)

### 2. Terminal Output System

```python
def _color(code: int, text: str) -> str:
    if not sys.stdout.isatty():
        return text
    return f"\033[{code}m{text}\033[0m"

GREEN = lambda t: _color(32, t)
RED = lambda t: _color(31, t)
YELLOW = lambda t: _color(33, t)
CYAN = lambda t: _color(36, t)
BOLD = lambda t: _color(1, t)
DIM = lambda t: _color(2, t)
```

### 3. Spinner for Long Operations

```python
class Spinner:
    CHARS = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    def __init__(self, msg: str = "") -> None:
        self._msg = msg
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not sys.stdout.isatty() or not self._msg:
            print(f"    ⏳ {self._msg} ...")
            return
        self._running = True
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()

    def _spin(self) -> None:
        i = 0
        while self._running:
            ch = self.CHARS[i % len(self.CHARS)]
            print(f"\r    {ch} {self._msg} ...", end="", flush=True)
            i += 1
            time.sleep(0.08)
        print("\r" + " " * 80, end="\r", flush=True)

    def stop(self, success: bool = True) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=1)
        print(" " * 80, end="\r", flush=True)
        icon = GREEN("✅") if success else RED("❌")
        if self._msg:
            print(f"    {icon} {self._msg}")
```

### 4. Inline Code via Temp Files (Avoid `-c` Escape Hell)

When the deploy script needs to execute multi-line Python code with f-strings and dict access,
**never use `-c code` with raw strings**. `r"""...\"..."""` in Python raw strings treats `\`
literally — `\"` becomes a backslash followed by a quote-terminator, causing SyntaxError.

Instead, write a helper that creates temp files:

```python
def _exec_py(python: str, code: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    import tempfile
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, prefix="deploy_")
    tmp.write(code)
    tmp.close()
    try:
        return run([python, tmp.name], capture=True, check=False, cwd=cwd)
    finally:
        os.unlink(tmp.name)
```

Then build the code as string concatenation (avoid `r"""..."""` entirely):

```python
code = (
    'import sys; sys.path.insert(0, ".")\n'
    "from src.snapshot import snapshot\n"
    "from src.config import load_config\n"
    "cfg = load_config()\n"
    'if r.get("error"): print(f\'ERROR: {r["error"]}\')\n'
    'else: print(f\'OK: total={r["entries"]}\')\n'
)
result = _exec_py(python, code)
```

### 5. Proxy-Aware HTTP Requests

Always bypass HTTP_PROXY for localhost health checks:

```python
def _http_get(url: str, timeout: int = 3) -> dict | None:
    import urllib.request as ureq
    try:
        opener = ureq.build_opener(ureq.ProxyHandler({}))
        resp = opener.open(url, timeout=timeout)
        if resp.status == 200:
            return json.loads(resp.read().decode())
    except Exception:
        pass
    return None
```

### 6. Background Process Management

```python
proc = subprocess.Popen(
    [python, "-m", "module", "command"],
    cwd=str(PROJECT_DIR),
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
)
time.sleep(1.5)  # Wait for startup
if proc.poll() is not None:
    warn(f"Process exited early (exit={proc.returncode})")
else:
    ok(f"Started (PID: {proc.pid})")
```

### 7. Graceful Shutdown (Signal Handling)

```python
import signal

def setup_signal_handlers(proc1, proc2):
    def _shutdown(signum, frame):
        print(f"\n  {YELLOW(f'Received {signum}...')}")
        for name, proc in [("Service A", proc1), ("Service B", proc2)]:
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        sys.exit(0)
    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)
```

### 8. Smart Port Detection (Reuse Mode)

```python
def _check_port(host: str, port: int) -> str | None:
    """Returns 'hss' (our service), 'other' (occupied), or None (free)."""
    import socket
    try:
        with socket.create_connection((host, port), timeout=1):
            data = _http_get(f"http://{host}:{port}/api/health", timeout=2)
            if data and data.get("ok"):
                return "hss"
            return "other"
    except (ConnectionRefusedError, OSError):
        return None

def _find_available_port(host: str, preferred: int) -> tuple[str, int, str]:
    """Returns (host, port, mode) where mode is 'new' | 'reuse' | 'other'."""
    for offset in range(5):
        port = preferred + offset
        status = _check_port(host, port)
        if status is None:
            return host, port, "new"       # free — use it
        elif status == "hss":
            return host, port, "reuse"     # our service — skip start
    return host, preferred, "other"        # everything occupied
```

### 9. Dual Logging (Terminal + File)

```python
class Logger:
    def __init__(self, path: Path) -> None:
        self._file = open(path, "w", encoding="utf-8")

    def _info(self, msg: str) -> None:
        self._file.write(f"[{_now()}] {msg}\n")
        self._file.flush()
```

## Pitfalls

- **Port in use**: Always check port availability before starting. If port is occupied by the same project, reuse it. If by another service, try ports +1..+5 before failing.
- **HTTP_PROXY env var**: Python's `urllib.request` respects proxy env vars by default. Always use `ProxyHandler({})` for local health checks, otherwise requests to localhost will hang going through a system proxy.
- **Venv detection**: Verify venv Python works (`venv_python --version`) before using it. If it fails, delete and recreate.
- **Test failure blocking**: Tests are a gate — if `pytest` fails, the deploy should abort (not start a broken service).
- **Background process cleanup**: Save PIDs to a file (`.hss_pids`) so old processes can be killed on next deploy. Clean up on startup.
- **Timeouts**: Subprocess calls (pip install, pytest) can hang. Always set `timeout=` on long-running commands (300s for installs, 60s for venv create).

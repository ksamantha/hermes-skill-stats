#!/usr/bin/env python3
"""
hss-deploy — Hermes Skill Stats 一键部署脚本
=============================================

功能：
  ✓ 环境检查（Python/pip/git/venv/依赖）
  ✓ 虚拟环境创建 + 依赖安装
  ✓ 运行测试验证
  ✓ 初始化基线快照
  ✓ 启动实时监听 + Web Dashboard
  ✓ 健康检查 + 输出访问 URL

用法：
  python scripts/deploy.py                 # 完整部署
  python scripts/deploy.py --port 8080     # 自定义端口
  python scripts/deploy.py --host 0.0.0.0  # 监听所有网卡
  python scripts/deploy.py --no-test       # 跳过测试
  python scripts/deploy.py --no-watch      # 不启动文件监听
  python scripts/deploy.py --fast          # 跳过测试 + 跳过依赖安装（已有环境时提速）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import textwrap
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import NoReturn

# ── 配置
PROJECT_DIR = Path(__file__).resolve().parent.parent
VENV_DIR = PROJECT_DIR / ".venv"
LOG_FILE = PROJECT_DIR / "deploy.log"
DEFAULT_PORT = 8742
DEFAULT_HOST = "127.0.0.1"
MAX_RETRIES = 10
RETRY_INTERVAL = 1.0
MIN_PYTHON = (3, 10)

# ── 日志系统
class Logger:
    def __init__(self, path: Path) -> None:
        self._file = open(path, "w", encoding="utf-8")
        self._write("=" * 60)
        self._info("Hermes Skill Stats — 部署日志")
        self._info(f"开始时间: {_now()}")
        self._info(f"项目目录: {PROJECT_DIR}")
        self._write("=" * 60)
        self._write("")

    def _write(self, msg: str) -> None:
        self._file.write(msg + "\n")
        self._file.flush()

    def _info(self, msg: str) -> None:
        self._write(f"[{_now()}] {msg}")

    def close(self) -> None:
        self._file.close()

_log: Logger | None = None

def log(msg: str) -> None:
    if _log:
        _log._info(msg)

def log_raw(msg: str) -> None:
    if _log:
        _log._write(msg)

# ── 终端输出
def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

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

def banner() -> None:
    width = 56
    print()
    print("  " + "┌" + "─" * width + "┐")
    print("  │" + f"Hermes Skill Stats — 一键部署".center(width) + "│")
    print("  │" + f"项目目录: {PROJECT_DIR}".center(width) + "│")
    print("  └" + "─" * width + "┘")
    print()

def step(n: int, total: int, title: str) -> None:
    print()
    print(f"  {CYAN('━━━')} 步骤 {BOLD(str(n))}/{total}: {CYAN(BOLD(title))}  {DIM(_now())}")
    print()

def ok(msg: str, detail: str = "") -> None:
    d = f"  {DIM(detail)}" if detail else ""
    print(f"    {GREEN('✅')} {msg}{d}")

def fail(msg: str, detail: str = "") -> NoReturn:
    d = f"\n       {detail}" if detail else ""
    print(f"\n    {RED('❌')} {msg}{d}")
    log(f"❌ FATAL: {msg} {detail}")
    if _log:
        _log.close()
    sys.exit(1)

def warn(msg: str) -> None:
    print(f"    {YELLOW('⚠️')} {msg}")

def info(msg: str) -> None:
    print(f"    {DIM('ℹ')} {msg}")

# ── spinner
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

# ── 子进程运行器
def run(cmd: list[str], cwd: Path | None = None, timeout: int | None = 300,
        capture: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    cwd = cwd or PROJECT_DIR
    log(f"$ {' '.join(cmd)}  (cwd={cwd})")
    try:
        result = subprocess.run(cmd, cwd=cwd, capture_output=capture, text=True,
                                timeout=timeout)
        if capture and result.stdout:
            log(result.stdout)
        if capture and result.stderr:
            log(f"STDERR: {result.stderr}")
        if check and result.returncode != 0:
            fail(f"命令执行失败: {' '.join(cmd)}", f"exit code={result.returncode}")
        return result
    except subprocess.TimeoutExpired:
        fail(f"命令超时 ({timeout}s): {' '.join(cmd)}")
    except FileNotFoundError:
        fail(f"命令未找到: {cmd[0]}")
    raise RuntimeError("unreachable")

def find_bin(name: str) -> str | None:
    return shutil.which(name)

# ── HTTP 请求（绕过代理）
def _http_get(url: str, timeout: int = 3) -> dict | None:
    """发起 GET 请求，绕过 HTTP_PROXY 环境变量。"""
    import urllib.request as ureq
    try:
        # 创建不依赖代理的 opener
        opener = ureq.build_opener(ureq.ProxyHandler({}))
        resp = opener.open(url, timeout=timeout)
        if resp.status == 200:
            return json.loads(resp.read().decode())
    except Exception:
        pass
    return None

# ── 步骤 1：环境检查
def check_environment() -> dict[str, str]:
    step(1, 6, "环境检查")
    info = {}
    py_path = find_bin("python3") or find_bin("python")
    if not py_path:
        fail("Python 未安装", "请安装 Python 3.10 或更高版本")
    info["python"] = py_path

    v = run([py_path, "--version"], capture=True, check=False)
    ver_str = v.stdout.strip() or v.stderr.strip()
    info["python_version"] = ver_str
    m = re.search(r"(\d+)\.(\d+)", ver_str)
    if m:
        py_ver = (int(m.group(1)), int(m.group(2)))
        if py_ver < MIN_PYTHON:
            fail(f"Python 版本过低: {ver_str}，需要 >= {MIN_PYTHON[0]}.{MIN_PYTHON[1]}")
        ok(f"Python {ver_str}")
    else:
        warn(f"无法解析 Python 版本: {ver_str}")

    pip_path = find_bin("pip3") or find_bin("pip")
    if pip_path:
        v = run([pip_path, "--version"], capture=True, check=False)
        pip_ver = (v.stdout.strip() or v.stderr.strip()).split("\n")[0]
        ok(f"pip {pip_ver}")
        info["pip"] = pip_path
    else:
        v = run([py_path, "-m", "pip", "--version"], capture=True, check=False)
        if v.returncode == 0:
            pip_ver = v.stdout.strip().split("\n")[0]
            ok(f"pip {pip_ver}  (via python -m pip)")
            info["pip"] = f"{py_path} -m pip"
        else:
            warn("pip 未找到")
            info["pip"] = f"{py_path} -m pip"

    git_path = find_bin("git")
    if git_path:
        v = run([git_path, "--version"], capture=True, check=False)
        info["git"] = git_path
        ok(f"git {v.stdout.strip()}")
    else:
        warn("git 未安装（snapshot Git 功能不可用）")

    v = run([py_path, "-c", "import venv"], capture=True, check=False)
    if v.returncode == 0:
        ok("Python venv 模块可用")
    else:
        fail("Python venv 模块不可用", "请安装: sudo apt install python3-venv")

    if (PROJECT_DIR / "pyproject.toml").exists():
        ok("项目结构完整")
    else:
        fail("项目结构不完整", f"未找到 pyproject.toml")

    return info

# ── 步骤 2：虚拟环境 + 依赖安装
def install_dependencies(env_info: dict, fast: bool = False) -> str:
    step(2, 6, "安装依赖")
    py = env_info["python"]
    venv_python = VENV_DIR / "bin" / "python3"

    if VENV_DIR.exists():
        ok("虚拟环境已存在", str(VENV_DIR.relative_to(PROJECT_DIR)))
        check = run([str(venv_python), "--version"], capture=True, check=False)
        if check.returncode != 0:
            warn("虚拟环境已损坏，重新创建")
            shutil.rmtree(VENV_DIR)
            _create_venv(py, venv_python)
        else:
            ok(f"Python {check.stdout.strip()}")
    else:
        _create_venv(py, venv_python)

    if not fast:
        spinner = Spinner("安装核心依赖 ...")
        spinner.start()
        run([str(venv_python), "-m", "pip", "install", "-e", ".", "-q"], timeout=300)
        spinner.stop(True)
        spinner = Spinner("安装开发依赖 (pytest, httpx) ...")
        spinner.start()
        run([str(venv_python), "-m", "pip", "install", "-e", ".[dev]", "-q"], timeout=300)
        spinner.stop(True)
    else:
        check = run([str(venv_python), "-c", "import fastapi"], capture=True, check=False)
        if check.returncode == 0:
            ok("核心依赖就绪")
        else:
            warn("核心依赖未完全安装，重新安装")
            run([str(venv_python), "-m", "pip", "install", "-e", ".", "-q"], timeout=300)
        check = run([str(venv_python), "-m", "pytest", "--version"], capture=True, check=False)
        if check.returncode == 0:
            ok("开发依赖就绪")
        else:
            run([str(venv_python), "-m", "pip", "install", "-e", ".[dev]", "-q"], timeout=300)
    return str(venv_python)

def _create_venv(py: str, venv_python: Path) -> None:
    spinner = Spinner("创建虚拟环境 ...")
    spinner.start()
    run([py, "-m", "venv", str(VENV_DIR)], timeout=60)
    spinner.stop(True)
    v = run([str(venv_python), "--version"], capture=True)
    ok(f"虚拟环境已创建 ({VENV_DIR.relative_to(PROJECT_DIR)})")

# ── 步骤 3：运行测试
def run_tests(python: str) -> None:
    step(3, 6, "运行测试")
    spinner = Spinner("运行 pytest ...")
    spinner.start()
    result = run([python, "-m", "pytest", "tests/", "-q", "--tb=short"],
                 capture=True, check=False)
    spinner.stop(result.returncode == 0)
    stdout, stderr = result.stdout, result.stderr
    for line in (stdout + "\n" + stderr).split("\n"):
        line = line.strip()
        if "passed" in line and "failed" in line:
            if "failed" in line and not line.startswith("100% passed"):
                fail(f"测试未通过: {line}")
            else:
                ok(line)
            break
    if result.returncode != 0:
        tail = "\n".join((stdout + stderr).strip().split("\n")[-10:])
        fail("测试套件未通过", f"最后输出:\n{tail}")
    if "FAILED" in stdout:
        for line in stdout.split("\n"):
            if line.strip().startswith("FAILED"):
                warn(line.strip())

def _exec_py(python: str, code: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """将 Python 代码写入临时文件并执行（避免 -c 的引号转义问题）。"""
    import tempfile
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, prefix="hss_")
    tmp.write(code)
    tmp.close()
    try:
        return run([python, tmp.name], capture=True, check=False, cwd=cwd or PROJECT_DIR)
    finally:
        os.unlink(tmp.name)

# ── 步骤 4：初始化基线
def initialize_snapshot(python: str, skip: bool = False) -> bool:
    step(4, 6, "初始化快照")
    if skip:
        info("已跳过（--skip-init 或 --fast）")
        return True

    skills_dir = Path.home() / ".hermes" / "skills"
    if not skills_dir.exists():
        warn("Skills 目录不存在")
        info("首次使用 Hermes Agent 后才会有 skills 数据")
        return True

    data_skills = PROJECT_DIR / "data" / "skills"
    if data_skills.exists() and any(data_skills.iterdir()):
        info("检测到已有基线数据，增量快照")
        spinner = Spinner("增量快照 ...")
        spinner.start()
        code = (
            'import sys; sys.path.insert(0, ".")\n'
            "from src.snapshot import snapshot\n"
            "from src.config import load_config\n"
            "cfg = load_config()\n"
            "r = snapshot(cfg.skills_root, cfg.data_dir)\n"
            'if r.get("error"): print(f\'ERROR: {r["error"]}\')\n'
            'elif r.get("empty"): print("No changes")\n'
            "else:\n"
            "    for s, i in r.get('changes', {}).items():\n"
            "        print(f'{i[\"action\"]}: {s}')\n"
            'print(f\'ENTRIES:{r.get("entries", 0)}\')\n'
        )
        result = _exec_py(python, code)
        spinner.stop(result.returncode == 0)
        out = result.stdout
        if "ERROR:" in out:
            for line in out.split("\n"):
                if line.startswith("ERROR:"):
                    warn(line)
        for line in out.split("\n"):
            line = line.strip()
            if any(line.startswith(p) for p in ("create:", "update:", "delete:", "rename:")):
                ok(line)
        entries = 0
        for line in out.split("\n"):
            if line.startswith("ENTRIES:"):
                entries = int(line.split(":")[1])
        if entries == 0:
            info("基线已是最新，无变更")
        else:
            ok(f"基线更新完成（{entries} 个事件）")
        return True

    spinner = Spinner("建立初始基线 (hss snapshot --init) ...")
    spinner.start()
    code = (
        'import sys; sys.path.insert(0, ".")\n'
        "from src.snapshot import snapshot\n"
        "from src.config import load_config\n"
        "cfg = load_config()\n"
        "r = snapshot(cfg.skills_root, cfg.data_dir, init=True)\n"
        'if r.get("error"): print(f\'ERROR: {r["error"]}\')\n'
        'elif r.get("empty"): print("EMPTY: no skills found")\n'
        "else:\n"
        '    bundled = r.get("bundled_count", 0)\n'
        '    user = r.get("user_count", 0)\n'
        '    total = r["entries"]\n'
        "    print(f'OK: bundled={bundled} user={user} total={total}')\n"
    )
    result = _exec_py(python, code)
    spinner.stop(result.returncode == 0)
    out = result.stdout
    if "ERROR:" in out:
        lines = [l for l in out.split("\n") if l.startswith("ERROR:")]
        fail("基线初始化失败", lines[0])
    elif "EMPTY:" in out:
        warn(out.strip())
        return True
    ok(f"基线已建立: {out.strip()}")
    return True

# ── 端口检查
def _check_port(host: str, port: int) -> str | None:
    """检查端口是否可用。返回 'hss'/'other'/None。"""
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
    for offset in range(5):
        port = preferred + offset
        status = _check_port(host, port)
        if status is None:
            return host, port, "new"
        elif status == "hss":
            return host, port, "reuse"
    status = _check_port(host, preferred)
    return host, preferred, "reuse" if status == "hss" else "other"

# ── 步骤 5：启动服务
def start_services(python: str, host: str, port: int, no_watch: bool):
    step(5, 6, "启动服务")
    (PROJECT_DIR / "data").mkdir(parents=True, exist_ok=True)
    watch_proc = None
    serve_proc = None
    pids: list[int] = []
    _cleanup_old_processes()

    actual_host, actual_port, mode = _find_available_port(host, port)
    base_url = f"http://{actual_host}:{actual_port}"

    if mode == "reuse":
        data = _http_get(f"{base_url}/api/health", timeout=3)
        if data and data.get("ok"):
            ok(f"检测到已有 hss Dashboard 运行中 (端口 {actual_port})")
            info("将复用现有服务，不再重复启动")
            serve_proc = None
    elif mode == "other":
        alt_host, alt_port, alt_mode = _find_available_port(host, port + 10)
        if alt_mode == "new":
            actual_host, actual_port = alt_host, alt_port
            base_url = f"http://{actual_host}:{actual_port}"
            warn(f"端口 {port} 被占用，改用 {actual_port}")
        elif alt_mode == "reuse":
            actual_host, actual_port = alt_host, alt_port
            base_url = f"http://{actual_host}:{actual_port}"
            ok(f"检测到已有 hss Dashboard (端口 {actual_port})，复用")
            serve_proc = None
        else:
            warn(f"端口 {port}-{port+4} 均被占用，将强制使用 {port}")
    else:
        ok(f"端口 {actual_port} 可用")

    # watch
    if not no_watch:
        spinner = Spinner("启动文件监听 (hss watch) ...")
        spinner.start()
        try:
            watch_proc = subprocess.Popen(
                [python, "-m", "src.cli", "watch"],
                cwd=str(PROJECT_DIR), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            time.sleep(1.5)
            if watch_proc.poll() is not None:
                spinner.stop(False)
                warn(f"watch 进程异常退出 (exit={watch_proc.returncode})")
                watch_proc = None
            else:
                pids.append(watch_proc.pid)
                spinner.stop(True)
                ok("文件监听已启动", f"(PID: {watch_proc.pid})")
        except Exception as e:
            spinner.stop(False)
            warn(f"watch 启动失败: {e}")
            watch_proc = None
    else:
        info("文件监听已跳过 (--no-watch)")

    if serve_proc is None and mode == "reuse":
        return watch_proc, serve_proc, base_url

    # serve
    spinner = Spinner("启动 Web Dashboard (hss serve) ...")
    spinner.start()
    try:
        serve_proc = subprocess.Popen(
            [python, "-m", "src.cli", "serve", "--host", actual_host, "--port", str(actual_port)],
            cwd=str(PROJECT_DIR), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        time.sleep(2)
        if serve_proc.poll() is not None:
            spinner.stop(False)
            if serve_proc.stdout:
                out = serve_proc.stdout.read()
                log(f"SERVE STDERR:\n{out}")
                if "address already in use" in out.lower():
                    data = _http_get(f"{base_url}/api/health", timeout=3)
                    if data and data.get("ok"):
                        ok(f"已有服务运行于 {base_url}，复用")
                        serve_proc = None
            if serve_proc is None:
                alt_port = actual_port + 1
                alt_url = f"http://{actual_host}:{alt_port}"
                warn(f"尝试备用端口 {alt_port}")
                serve_proc = subprocess.Popen(
                    [python, "-m", "src.cli", "serve", "--host", actual_host, "--port", str(alt_port)],
                    cwd=str(PROJECT_DIR), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                time.sleep(2)
                if serve_proc.poll() is not None:
                    serve_proc = None
                else:
                    actual_port = alt_port
                    base_url = alt_url
                    pids.append(serve_proc.pid)
                    spinner.stop(True)
                    ok("Web Dashboard 已启动（备用端口）")
        else:
            pids.append(serve_proc.pid)
            spinner.stop(True)
            ok("Web Dashboard 已启动", f"(PID: {serve_proc.pid})")
    except Exception as e:
        spinner.stop(False)
        warn(f"serve 启动失败: {e}")
        serve_proc = None

    if pids:
        _save_pids(pids)
    return watch_proc, serve_proc, base_url

def _save_pids(pids: list[int]) -> None:
    pid_file = PROJECT_DIR / ".hss_pids"
    existing = []
    if pid_file.exists():
        existing = [int(l) for l in pid_file.read_text().strip().split("\n") if l.strip()]
    all_pids = list(set(existing + pids))
    pid_file.write_text("\n".join(str(p) for p in all_pids) + "\n")

def _cleanup_old_processes() -> None:
    pid_file = PROJECT_DIR / ".hss_pids"
    if not pid_file.exists():
        return
    for line in pid_file.read_text().strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            pid = int(line)
            os.kill(pid, signal.SIGTERM)
            time.sleep(0.3)
        except (OSError, ValueError):
            pass
    pid_file.unlink(missing_ok=True)

# ── 步骤 6：健康检查
def health_check(host: str, port: int) -> str:
    step(6, 6, "健康检查")
    base_url = f"http://{host}:{port}"
    health_url = f"{base_url}/api/health"
    spinner = Spinner("等待服务就绪 ...")
    spinner.start()
    for _ in range(MAX_RETRIES):
        data = _http_get(health_url, timeout=3)
        if data and data.get("ok"):
            spinner.stop(True)
            ok("API 健康检查通过")
            stats_data = _http_get(f"{base_url}/api/stats", timeout=3)
            if stats_data and stats_data.get("ok"):
                ok("统计数据接口正常")
            else:
                warn("统计数据接口暂时不可用（缓存尚未就绪）")
            return base_url
        time.sleep(RETRY_INTERVAL)
    spinner.stop(False)
    fail("服务健康检查失败",
         f"在 {MAX_RETRIES * RETRY_INTERVAL:.0f} 秒内未收到正常响应")
    raise RuntimeError("unreachable")

# ── 最终输出
def print_summary(base_url: str, no_watch: bool) -> None:
    width = 56
    print()
    print("  " + "┌" + "─" * width + "┐")
    print("  │" + f"  🎉  {BOLD('部署完成！')}  ".ljust(width) + "│")
    print("  │" + " " * width + "│")
    for lbl, path in [("📊 Dashboard", "/"), ("📋 Skills", "/skills"),
                       ("⚕️  Health", "/api/health")]:
        print("  │" + f"    {lbl}:  {base_url}{path}".ljust(width) + "│")
    print("  │" + " " * width + "│")
    print("  │" + f"    💡 按 Ctrl+C 停止所有服务".ljust(width) + "│")
    print("  │" + f"    📝 日志: {LOG_FILE.relative_to(PROJECT_DIR)}".ljust(width) + "│")
    if no_watch:
        print("  │" + f"    ℹ️  文件监听未启用 (--no-watch)".ljust(width) + "│")
    print("  └" + "─" * width + "┘")
    print()
    print(f"  📎 快速打开: {CYAN(base_url + '/')}")
    print()

# ── 信号处理
def setup_signal_handlers(watch_proc, serve_proc) -> None:
    def _shutdown(signum, frame) -> None:
        signame = signal.Signals(signum).name
        print(f"\n  {YELLOW(f'收到 {signame}，正在停止服务 ...')}")
        log(f"收到 {signame}，正在停止服务")
        for name, proc in [("Dashboard", serve_proc), ("文件监听", watch_proc)]:
            if proc and proc.poll() is None:
                print(f"    ⏹  停止 {name} (PID: {proc.pid})")
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        pid_file = PROJECT_DIR / ".hss_pids"
        if pid_file.exists():
            for line in pid_file.read_text().strip().split("\n"):
                line = line.strip()
                if not line:
                    continue
                try:
                    pid = int(line)
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                except ValueError:
                    pass
            pid_file.unlink(missing_ok=True)
        print(f"  {GREEN('✅')} 服务已全部停止")
        log("服务已全部停止")
        if _log:
            _log.close()
        sys.exit(0)
    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

# ── 主函数
def main() -> None:
    global _log
    parser = argparse.ArgumentParser(
        description="Hermes Skill Stats — 一键部署",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            示例:
              python scripts/deploy.py                 完整部署
              python scripts/deploy.py --port 8080     自定义端口
              python scripts/deploy.py --no-test       跳过测试
              python scripts/deploy.py --fast          跳过测试+跳过依赖安装
              python scripts/deploy.py --no-watch      不启动文件监听
        """))
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help=f"Web 端口 (default: {DEFAULT_PORT})")
    parser.add_argument("--host", default=DEFAULT_HOST,
                        help=f"绑定地址 (default: {DEFAULT_HOST})")
    parser.add_argument("--no-test", action="store_true", help="跳过测试步骤")
    parser.add_argument("--no-watch", action="store_true", help="不启动文件监听")
    parser.add_argument("--skip-init", action="store_true", help="跳过基线初始化")
    parser.add_argument("--fast", action="store_true",
                        help="快速模式（跳过测试 + 跳过依赖安装）")
    args = parser.parse_args()
    _log = Logger(LOG_FILE)

    banner()
    env_info = check_environment()
    python = install_dependencies(env_info, fast=args.fast)

    if args.no_test or args.fast:
        step(3, 6, "运行测试")
        info("已跳过 (--no-test 或 --fast)")
    else:
        run_tests(python)

    initialize_snapshot(python, skip=args.skip_init or args.fast)

    watch_proc, serve_proc, base_url = start_services(
        python, args.host, args.port, args.no_watch)

    if serve_proc is None:
        data = _http_get(f"{base_url}/api/health", timeout=3)
        if not (data and data.get("ok")):
            fail("Web Dashboard 启动失败", "请检查端口是否被占用")

    setup_signal_handlers(watch_proc, serve_proc)

    if serve_proc is not None:
        h, p = args.host, args.port
        if base_url and "://" in base_url:
            parsed = base_url.split("://")[1].split(":")
            h = parsed[0]
            p = int(parsed[1]) if len(parsed) > 1 else p
        base_url = health_check(h, p)
    else:
        ok(f"服务就绪: {base_url}")

    print_summary(base_url, args.no_watch)
    log(f"部署完成，Dashboard: {base_url}/")
    log_raw("=" * 60 + "\n")

    # 保持进程运行
    try:
        if serve_proc and serve_proc.stdout:
            serve_proc.stdout.read()
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()

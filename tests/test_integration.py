"""端到端集成测试 — 完整生命周期: init → modify → snapshot → stats → serve → API."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "source"


@pytest.fixture
def hss_env(tmp_path):
    """创建隔离的 HSS 环境。"""
    skills = tmp_path / "skills"
    shutil.copytree(FIXTURES, skills)
    manifest = Path(__file__).parent / "fixtures" / "bundled_manifest.txt"
    shutil.copy(manifest, skills / ".bundled_manifest")

    data = tmp_path / "data"
    data.mkdir()
    log_path = tmp_path / "skill_ops.log"

    project_root = Path(__file__).resolve().parent.parent
    venv_python = str(project_root / ".venv" / "bin" / "python")

    def hss_cli(*args):
        """运行 hss 命令，返回 (stdout, stderr, returncode)。"""
        script = f"""
import sys
sys.path.insert(0, "{project_root}")
import src.config as cfg

cfg.load_config = lambda path="config.yaml": cfg.AppConfig(
    log=cfg.LogConfig(path="{log_path}", max_size_mb=10),
    skills_root="{skills}",
    data_dir="{data}",
)
from src.cli import main
main({list(args)!r})
"""
        result = subprocess.run(
            [venv_python, "-c", script],
            capture_output=True, text=True, timeout=30,
            cwd=str(project_root),
        )
        return result.stdout, result.stderr, result.returncode

    return {
        "skills": skills,
        "data": data,
        "log_path": log_path,
        "cli": hss_cli,
    }


class TestEndToEnd:
    """完整流程: init → modify → snapshot → stats → serve → API。"""

    def test_init_flow(self, hss_env):
        stdout, _, rc = hss_env["cli"]("snapshot", "--init")
        assert rc == 0
        assert "Initial baseline" in stdout
        assert "5 total skills" in stdout

    def test_stats_after_init(self, hss_env):
        hss_env["cli"]("snapshot", "--init")
        stdout, _, rc = hss_env["cli"]("stats")
        assert rc == 0
        assert "TOTAL" in stdout
        assert "5" in stdout

    def test_modify_then_snapshot(self, hss_env):
        hss_env["cli"]("snapshot", "--init")

        # 修改 humanizer
        sk_md = hss_env["skills"] / "creative" / "humanizer" / "SKILL.md"
        sk_md.write_text(sk_md.read_text() + "\n## New Section\nModified.")

        stdout, _, rc = hss_env["cli"]("snapshot")
        assert rc == 0
        assert "Updated" in stdout or "update" in stdout.lower()
        assert "humanizer" in stdout

    def test_create_skill(self, hss_env):
        hss_env["cli"]("snapshot", "--init")

        new_dir = hss_env["skills"] / "creative" / "test-skill"
        new_dir.mkdir(parents=True)
        (new_dir / "SKILL.md").write_text("---\nname: test-skill\ndescription: A test skill\n---\n# Test")

        stdout, _, rc = hss_env["cli"]("snapshot")
        assert rc == 0
        assert "test-skill" in stdout

    def test_info_command(self, hss_env):
        hss_env["cli"]("snapshot", "--init")
        stdout, _, rc = hss_env["cli"]("info", "humanizer")
        assert rc == 0
        assert "Humanizer" in stdout or "humanizer" in stdout

    def test_list_command(self, hss_env):
        hss_env["cli"]("snapshot", "--init")
        stdout, _, rc = hss_env["cli"]("list")
        assert rc == 0
        for name in ["ascii-art", "humanizer", "airtable", "notion", "plan"]:
            assert name in stdout

    def test_track_use_and_stats(self, hss_env):
        hss_env["cli"]("snapshot", "--init")
        hss_env["cli"]("track-use", "humanizer")
        hss_env["cli"]("track-use", "humanizer")
        stdout, _, rc = hss_env["cli"]("stats", "--top-uses", "5")
        assert rc == 0
        assert "humanizer" in stdout
        assert "2 uses" in stdout or "2  uses" in stdout

    def test_log_cleanup(self, hss_env):
        hss_env["cli"]("snapshot", "--init")
        stdout, _, rc = hss_env["cli"]("log", "--cleanup")
        assert rc == 0

    def test_config_command(self, hss_env):
        stdout, _, rc = hss_env["cli"]("config")
        assert rc == 0
        assert "skills_root" in stdout or "log" in stdout

    def test_serve_starts_and_api_works(self, hss_env):
        hss_env["cli"]("snapshot", "--init")
        hss_env["cli"]("track-use", "humanizer")

        # 启动服务并测试 API
        project_root = Path(__file__).resolve().parent.parent
        venv_python = str(project_root / ".venv" / "bin" / "python")
        skills = hss_env["skills"]
        data = hss_env["data"]
        log_path = hss_env["log_path"]

        script = f"""
import sys, time
sys.path.insert(0, "{project_root}")
import src.config as cfg
cfg.load_config = lambda path="config.yaml": cfg.AppConfig(
    log=cfg.LogConfig(path="{log_path}", max_size_mb=10),
    skills_root="{skills}",
    data_dir="{data}",
    server=cfg.ServerConfig(host="127.0.0.1", port=18743),
)
from src.server import serve
import threading
t = threading.Thread(target=serve, kwargs={{"host":"127.0.0.1","port":18743}}, daemon=True)
t.start()
time.sleep(2)

import urllib.request, json

# Test /api/health
r = urllib.request.urlopen("http://127.0.0.1:18743/api/health")
d = json.loads(r.read())
assert d["ok"] is True
print("health OK")

# Test /api/stats
r = urllib.request.urlopen("http://127.0.0.1:18743/api/stats")
d = json.loads(r.read())
assert d["data"]["total_skills"] == 5
assert d["data"]["total_uses"] == 1
print(f"stats OK: {{d['data']}}")

# Test /api/skills
r = urllib.request.urlopen("http://127.0.0.1:18743/api/skills?sort_by=use_count")
d = json.loads(r.read())
assert d["data"][0]["name"] == "humanizer"
print(f"skills sort OK: top={{d['data'][0]['name']}}")

# Test /api/top-uses
r = urllib.request.urlopen("http://127.0.0.1:18743/api/top-uses?n=5")
d = json.loads(r.read())
assert d["data"][0]["use_count"] == 1
print(f"top-uses OK")

# Test /api/skills/humanizer/content
r = urllib.request.urlopen("http://127.0.0.1:18743/api/skills/humanizer/content")
d = json.loads(r.read())
assert "<h" in d["data"]["html"]
print(f"content OK: {{len(d['data']['html'])}} chars rendered")

print("ALL API TESTS PASSED")
"""
        result = subprocess.run(
            [venv_python, "-c", script],
            capture_output=True, text=True, timeout=30,
            cwd=str(project_root),
        )
        print(result.stdout)
        if result.stderr:
            print("STDERR:", result.stderr[-500:])
        assert "ALL API TESTS PASSED" in result.stdout


class TestHSSCommand:
    """hss 命令可从项目目录直接调用。"""

    def test_hss_help(self):
        project_root = Path(__file__).resolve().parent.parent
        result = subprocess.run(
            [str(project_root / ".venv" / "bin" / "python"), "-m", "src.cli", "--help"],
            capture_output=True, text=True, timeout=10,
            cwd=str(project_root),
        )
        assert result.returncode == 0
        for cmd in ["snapshot", "stats", "info", "list", "log", "track-use",
                     "db-sync", "db-rebuild", "config", "watch", "serve"]:
            assert cmd in result.stdout, f"Missing command: {cmd}"

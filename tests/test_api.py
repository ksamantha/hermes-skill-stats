"""Tests for src/api.py — API endpoints via TestClient."""

import json
import shutil
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def app_with_data(tmp_path):
    """创建带 fixture 数据的 TestClient。"""
    fixtures = Path(__file__).parent / "fixtures" / "source"
    skills = tmp_path / "skills"
    shutil.copytree(fixtures, skills)
    # bundled manifest
    manifest = Path(__file__).parent / "fixtures" / "bundled_manifest.txt"
    shutil.copy(manifest, skills / ".bundled_manifest")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    log_path = tmp_path / "test.log"
    db_path = data_dir / "stats.db"

    from src.config import AppConfig, LogConfig
    from src.log import OpsLog
    from src.db import StatsDB
    from src.server import app

    # 构建 config
    cfg = AppConfig(
        log=LogConfig(path=str(log_path), max_size_mb=10),
        skills_root=str(skills),
        data_dir=str(data_dir),
    )

    # 初始化数据
    ops_log = OpsLog(str(log_path), max_size_mb=10)
    db = StatsDB(str(db_path))
    db.init_schema()

    from src.snapshot import snapshot
    snapshot(str(skills), str(data_dir), ops_log=ops_log, stats_db=db, init=True)

    # 加一些 use 事件
    from src.log import LogEntry, OpType
    ops_log.write(LogEntry(
        ts="2026-05-02T15:00:00.000Z", op=OpType.USE,
        skill="humanizer", category="creative", use_source="watch",
    ))
    ops_log.write(LogEntry(
        ts="2026-05-02T15:01:00.000Z", op=OpType.USE,
        skill="humanizer", category="creative", use_source="watch",
    ))
    db.sync_from_log(ops_log)

    # 注入到 app state
    app.state.config = cfg
    app.state.db = db
    app.state.ops_log = ops_log

    return TestClient(app), {"cfg": cfg, "ops_log": ops_log, "db": db}


class TestAPI:
    def test_health(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json() == {"ok": True, "status": "running"}

    def test_stats(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/stats")
        assert r.status_code == 200
        d = r.json()
        assert d["ok"] is True
        assert d["data"]["total_skills"] == 5
        assert d["data"]["total_uses"] == 2

    def test_skills_list(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/skills")
        assert r.status_code == 200
        data = r.json()["data"]
        assert len(data) == 5

    def test_skills_filter(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/skills?category=creative")
        assert len(r.json()["data"]) == 2

    def test_skills_sort(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/skills?sort_by=use_count")
        data = r.json()["data"]
        # humanizer 有 2 uses，应该排第一
        assert data[0]["name"] == "humanizer"

    def test_skill_detail(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/skills/humanizer")
        assert r.status_code == 200
        d = r.json()["data"]
        assert d["stat"]["name"] == "humanizer"
        assert d["stat"]["use_count"] == 2
        assert len(d["files"]) >= 2  # SKILL.md + references/api.md

    def test_skill_not_found(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/skills/nonexistent")
        assert r.status_code == 404

    def test_skill_content(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/skills/humanizer/content")
        assert r.status_code == 200
        d = r.json()["data"]
        assert "<h" in d["html"]  # rendered markdown
        assert len(d["highlight_css"]) > 100

    def test_skill_file(self, app_with_data):
        client, _ = app_with_data
        # humanizer 有 references/api.md
        r = client.get("/api/skills/humanizer/file/references/api.md")
        assert r.status_code == 200
        assert "Humanizer API Reference" in r.text

    def test_trends(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/trends?days=30")
        assert r.status_code == 200

    def test_usage_trends(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/usage?days=30")
        assert r.status_code == 200

    def test_top_uses(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/top-uses?n=5")
        assert r.status_code == 200
        data = r.json()["data"]
        assert data[0]["name"] == "humanizer"
        assert data[0]["use_count"] == 2

    def test_events(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/events?limit=3")
        assert r.status_code == 200
        events = r.json()["data"]
        assert len(events) == 3
        assert events[-1]["op"] == "use"

    def test_config(self, app_with_data):
        client, _ = app_with_data
        r = client.get("/api/config")
        assert r.status_code == 200
        assert r.json()["data"]["polling_interval"] == 30

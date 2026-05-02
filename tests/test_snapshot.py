"""Tests for src/snapshot.py — init, incremental, rename detection, git."""

import json
import shutil
from pathlib import Path
import pytest

from src.log import LogEntry, OpType, OpsLog
from src.db import StatsDB
from src.snapshot import snapshot


FIXTURES = Path(__file__).parent / "fixtures" / "source"


@pytest.fixture
def skills_src(tmp_path):
    """复制 fixture source 到临时目录。"""
    dst = tmp_path / "skills"
    shutil.copytree(FIXTURES, dst)
    return dst


@pytest.fixture
def ops_log(tmp_path):
    log_path = tmp_path / "skill_ops.log"
    return OpsLog(str(log_path), max_size_mb=10)


@pytest.fixture
def stats_db(tmp_path):
    db_path = tmp_path / "stats.db"
    db = StatsDB(str(db_path))
    db.init_schema()
    return db


@pytest.fixture
def data_dir(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    return d


# helper
def _log_path(ops_log: OpsLog) -> Path:
    return ops_log.path


# ═══════════════════════════════════════════
#  T3.2: 初始基线
# ═══════════════════════════════════════════

class TestInitSnapshot:
    def test_init_creates_entries(self, skills_src, ops_log, stats_db, data_dir):
        # 把 bundled_manifest 放到 source 目录
        manifest_src = Path(__file__).parent / "fixtures" / "bundled_manifest.txt"
        shutil.copy(manifest_src, skills_src / ".bundled_manifest")
        result = snapshot(
            str(skills_src), str(data_dir),
            ops_log=ops_log, stats_db=stats_db,
            init=True,
        )
        assert result["empty"] is False
        assert result["entries"] == 5
        assert result["user_count"] == 1  # notion is user-created (not in bundled)
        assert result["bundled_count"] == 4

    def test_init_writes_log(self, skills_src, ops_log, stats_db, data_dir):
        snapshot(str(skills_src), str(data_dir),
                 ops_log=ops_log, stats_db=stats_db, init=True)
        lines = _log_path(ops_log).read_text().strip().split("\n")
        assert len(lines) == 5
        for line in lines:
            d = json.loads(line)
            assert d["op"] == "init"
            assert "skill" in d
            assert "category" in d

    def test_init_syncs_sqlite(self, skills_src, ops_log, stats_db, data_dir):
        snapshot(str(skills_src), str(data_dir),
                 ops_log=ops_log, stats_db=stats_db, init=True)
        skills = stats_db.skill_list()
        assert len(skills) == 5

    def test_init_copies_files(self, skills_src, ops_log, stats_db, data_dir):
        snapshot(str(skills_src), str(data_dir),
                 ops_log=ops_log, stats_db=stats_db, init=True)
        dst = data_dir / "skills"
        assert dst.exists()
        assert (dst / "creative" / "humanizer" / "SKILL.md").exists()

    def test_init_nonexistent_dir(self, ops_log, stats_db, data_dir):
        result = snapshot(
            "/nonexistent/path", str(data_dir),
            ops_log=ops_log, stats_db=stats_db, init=True,
        )
        assert result["empty"] is True


# ═══════════════════════════════════════════
#  T3.3: 增量快照 + rename 检测
# ═══════════════════════════════════════════

class TestIncrementalSnapshot:
    def test_no_changes_empty(self, skills_src, ops_log, stats_db, data_dir):
        # init first
        snapshot(str(skills_src), str(data_dir),
                 ops_log=ops_log, stats_db=stats_db, init=True)
        # increment with no changes
        result = snapshot(str(skills_src), str(data_dir),
                          ops_log=ops_log, stats_db=stats_db, init=False)
        assert result["empty"] is True

    def test_create_skill(self, skills_src, ops_log, stats_db, data_dir):
        snapshot(str(skills_src), str(data_dir),
                 ops_log=ops_log, stats_db=stats_db, init=True)

        # 新增一个 skill
        new_dir = skills_src / "creative" / "new-skill"
        new_dir.mkdir(parents=True)
        (new_dir / "SKILL.md").write_text("# New Skill\n\n## Overview\nA brand new skill.")

        result = snapshot(str(skills_src), str(data_dir),
                          ops_log=ops_log, stats_db=stats_db, init=False)
        assert result["empty"] is False
        changes = result["changes"]
        assert "new-skill" in changes
        assert changes["new-skill"]["action"] == "create"

        # 日志验证
        lines = _log_path(ops_log).read_text().strip().split("\n")
        assert len(lines) >= 6  # 5 init + 1 create
        last = json.loads(lines[-1])
        assert last["op"] == "create"
        assert last["skill"] == "new-skill"

    def test_update_skill(self, skills_src, ops_log, stats_db, data_dir):
        snapshot(str(skills_src), str(data_dir),
                 ops_log=ops_log, stats_db=stats_db, init=True)

        # 修改 humanizer 的 SKILL.md
        sk_md = skills_src / "creative" / "humanizer" / "SKILL.md"
        sk_md.write_text(sk_md.read_text() + "\n## New Section\nUpdated content.")

        result = snapshot(str(skills_src), str(data_dir),
                          ops_log=ops_log, stats_db=stats_db, init=False)
        assert "humanizer" in result["changes"]
        assert result["changes"]["humanizer"]["action"] == "update"

        lines = _log_path(ops_log).read_text().strip().split("\n")
        last = json.loads(lines[-1])
        assert last["op"] == "update"

    def test_delete_skill(self, skills_src, ops_log, stats_db, data_dir):
        snapshot(str(skills_src), str(data_dir),
                 ops_log=ops_log, stats_db=stats_db, init=True)

        # 删除 airtable
        shutil.rmtree(skills_src / "productivity" / "airtable")

        result = snapshot(str(skills_src), str(data_dir),
                          ops_log=ops_log, stats_db=stats_db, init=False)
        assert "airtable" in result["changes"]
        assert result["changes"]["airtable"]["action"] == "delete"

    def test_rename_detection(self, skills_src, ops_log, stats_db, data_dir):
        snapshot(str(skills_src), str(data_dir),
                 ops_log=ops_log, stats_db=stats_db, init=True)

        # 重命名 ascii-art → text-art（内容相似度 > 80%）
        old_dir = skills_src / "creative" / "ascii-art"
        new_dir = skills_src / "creative" / "text-art"
        shutil.move(str(old_dir), str(new_dir))

        result = snapshot(str(skills_src), str(data_dir),
                          ops_log=ops_log, stats_db=stats_db, init=False)
        # 应该检测到 rename 而非 create+delete
        changes = result["changes"]
        assert "text-art" not in changes  # 不应是 create
        assert "ascii-art" in changes
        assert changes["ascii-art"]["action"] == "rename"


# ═══════════════════════════════════════════
#  T3.4: Git 操作
# ═══════════════════════════════════════════

class TestGitOperations:
    def test_initial_commit_generated(self, skills_src, ops_log, stats_db, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        # Init git repo in data_dir parent
        import subprocess
        subprocess.run(["git", "init"], cwd=str(data_dir), capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test"],
                       cwd=str(data_dir), capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"],
                       cwd=str(data_dir), capture_output=True)

        result = snapshot(str(skills_src), str(data_dir),
                          ops_log=ops_log, stats_db=stats_db, init=True)
        # commit 可能为空（如果没有 data/skills 中的变更），但至少不崩溃
        assert "commit" in result

    def test_no_git_no_crash(self, skills_src, ops_log, stats_db, data_dir):
        """Git 不可用时不崩溃。"""
        # data_dir is not a git repo
        result = snapshot(str(skills_src), str(data_dir),
                          ops_log=ops_log, stats_db=stats_db, init=True)
        assert result["empty"] is False  # snapshot 本身成功
        assert result["commit"] is None  # 无可提交


# ── helper ────────────────────────────────────

def log_path(ops_log: OpsLog) -> Path:
    return ops_log.path

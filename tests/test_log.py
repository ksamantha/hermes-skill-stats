"""Tests for src/log.py — OpsLog write + lock + batch."""

import json
import subprocess
import time
from pathlib import Path

from src.log import LogEntry, OpType, OpsLog


def _make_entry(skill: str = "test-skill", op: OpType = OpType.CREATE,
                category: str = "test") -> LogEntry:
    return LogEntry(
        ts="2026-05-02T14:30:00.000Z",
        op=op, skill=skill, category=category,
        source="user-created", files=1, size_bytes=1000,
    )


class TestWrite:
    """T2.4: 单条写入 + 批量写入 + 并发安全 + 自动创建目录。"""

    def test_single_write(self, tmp_path):
        log_path = tmp_path / "test.log"
        log = OpsLog(str(log_path), max_size_mb=1)
        log.write(_make_entry("skill-a"))

        content = log_path.read_text()
        lines = content.strip().split("\n")
        assert len(lines) == 1
        d = json.loads(lines[0])
        assert d["skill"] == "skill-a"
        assert d["op"] == "create"

    def test_batch_write(self, tmp_path):
        log_path = tmp_path / "batch.log"
        log = OpsLog(str(log_path), max_size_mb=1)
        entries = [_make_entry(f"skill-{i}") for i in range(5)]
        log.write_batch(entries)

        content = log_path.read_text()
        lines = content.strip().split("\n")
        assert len(lines) == 5
        for i, line in enumerate(lines):
            d = json.loads(line)
            assert d["skill"] == f"skill-{i}"

    def test_autocreate_parent_dir(self, tmp_path):
        log_path = tmp_path / "deep" / "nest" / "test.log"
        log = OpsLog(str(log_path), max_size_mb=1)
        log.write(_make_entry("auto"))
        assert log_path.exists()

    def test_serial_write_appends(self, tmp_path):
        """连续多次 write 都是追加模式。"""
        log_path = tmp_path / "append.log"
        log = OpsLog(str(log_path), max_size_mb=1)
        log.write(_make_entry("a"))
        log.write(_make_entry("b"))
        log.write(_make_entry("c"))
        lines = log_path.read_text().strip().split("\n")
        assert len(lines) == 3

    def test_each_line_valid_json(self, tmp_path):
        log_path = tmp_path / "valid.log"
        log = OpsLog(str(log_path))
        entries = [
            LogEntry(ts="2026-01-01T00:00:00.000Z", op=OpType.CREATE,
                     skill="a", category="cat", source="bundled"),
            LogEntry(ts="2026-01-01T00:00:01.000Z", op=OpType.UPDATE,
                     skill="b", category="cat", changed_files=["f.md"]),
            LogEntry(ts="2026-01-01T00:00:02.000Z", op=OpType.DELETE,
                     skill="c", category="cat"),
            LogEntry(ts="2026-01-01T00:00:03.000Z", op=OpType.USE,
                     skill="d", category="cat", use_source="watch"),
        ]
        log.write_batch(entries)
        for line in log_path.read_text().strip().split("\n"):
            json.loads(line)  # no exception = valid

    def test_concurrent_no_interleaving(self, tmp_path):
        """两个进程同时写同一日志文件，不产生交错行。"""
        log_path = tmp_path / "concurrent.log"
        project_root = Path(__file__).resolve().parent.parent

        # Use separate .py file to avoid f-string escaping issues
        helper_script = tmp_path / "concurrent_helper.py"
        helper_script.write_text(f'''
import sys
sys.path.insert(0, "{project_root}")
from src.log import LogEntry, OpType, OpsLog

log_path = "{log_path}"
proc_id = sys.argv[1]
log = OpsLog(log_path)
for i in range(50):
    entry = LogEntry(
        ts="2026-05-01T00:00:00.000Z",
        op=OpType.CREATE,
        skill=f"proc-{{proc_id}}-line-{{i:03d}}",
        category="test",
        source="test",
    )
    log.write(entry)
''')
        venv_python = str(project_root / ".venv" / "bin" / "python")
        proc1 = subprocess.Popen(
            [venv_python, str(helper_script), "A"],
            cwd=str(project_root),
        )
        proc2 = subprocess.Popen(
            [venv_python, str(helper_script), "B"],
            cwd=str(project_root),
        )
        proc1.wait()
        proc2.wait()

        content = log_path.read_text()
        lines = content.strip().split("\n")
        assert len(lines) == 100
        for line in lines:
            json.loads(line)  # every line must be valid

    def test_empty_batch_noop(self, tmp_path):
        log_path = tmp_path / "empty.log"
        log = OpsLog(str(log_path))
        log.write_batch([])
        assert not log_path.exists()  # no file created for empty batch

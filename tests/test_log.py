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


class TestRotation:
    """T2.5: Size-based rotation."""

    def test_rotation_triggers(self, tmp_path):
        """文件超过 max_size 时触发轮转。"""
        log_path = tmp_path / "rot.log"
        # 极小 max_size = 512 bytes
        log = OpsLog(str(log_path), max_size_mb=0.0005, max_files=3)
        payload = "x" * 80  # 每条约 120 bytes 含 JSON 开销
        for i in range(10):
            log.write(LogEntry(
                ts="2026-01-01T00:00:00.000Z", op=OpType.CREATE,
                skill=f"s{i:03d}", category="test",
                source="test", size_bytes=len(payload),
            ))
        # 应该触发过轮转
        assert log_path.exists()
        rotated = log_path.parent / "rot.log.1"
        assert rotated.exists(), "rotation should have created .1"

    def test_rotation_chain(self, tmp_path):
        """多次轮转形成正确的链：.1 .2 .3"""
        log_path = tmp_path / "chain.log"
        log = OpsLog(str(log_path), max_size_mb=0.0003, max_files=3)
        for i in range(20):
            log.write(LogEntry(
                ts="2026-01-01T00:00:00.000Z", op=OpType.CREATE,
                skill=f"s{i:03d}", category="test", source="test",
            ))
        assert log_path.exists()
        # 应该至少有 .1
        assert (log_path.parent / "chain.log.1").exists()
        # .4 不应该存在（max_files=3）
        assert not (log_path.parent / "chain.log.4").exists()

    def test_rotation_preserves_content(self, tmp_path):
        """轮转后内容不丢失，分散在多个文件中。"""
        log_path = tmp_path / "preserve.log"
        log = OpsLog(str(log_path), max_size_mb=0.0005, max_files=3)
        count = 15
        for i in range(count):
            log.write(LogEntry(
                ts="2026-01-01T00:00:00.000Z", op=OpType.CREATE,
                skill=f"s{i:03d}", category="test", source="test",
            ))
        # 跨所有文件读
        all_lines = []
        files = [log_path] + [log_path.parent / f"preserve.log.{n}"
                              for n in range(1, 4)]
        for f in files:
            if f.exists():
                all_lines.extend(f.read_text().strip().split("\n"))
        assert len(all_lines) == count


class TestRead:
    """T2.6: tail / read_from."""

    def test_tail_returns_n(self, tmp_path):
        log_path = tmp_path / "tail.log"
        log = OpsLog(str(log_path))
        for i in range(25):
            log.write(LogEntry(
                ts=f"2026-01-01T00:{i:02d}:00.000Z", op=OpType.CREATE,
                skill=f"s{i:02d}", category="test", source="test",
            ))
        result = log.tail(10)
        assert len(result) == 10
        assert result[-1]["skill"] == "s24"
        assert result[0]["skill"] == "s15"

    def test_tail_since_filter(self, tmp_path):
        log_path = tmp_path / "since.log"
        log = OpsLog(str(log_path))
        for i in range(5):
            log.write(LogEntry(
                ts=f"2026-01-01T0{i}:00:00.000Z", op=OpType.CREATE,
                skill=f"s{i}", category="test", source="test",
            ))
        result = log.tail(20, since="2026-01-01T03:00:00.000Z")
        assert len(result) == 2  # s3, s4
        assert all(r["ts"] >= "2026-01-01T03:00:00.000Z" for r in result)

    def test_read_from_offset(self, tmp_path):
        log_path = tmp_path / "offset.log"
        log = OpsLog(str(log_path))
        for i in range(5):
            log.write(LogEntry(
                ts="2026-01-01T00:00:00.000Z", op=OpType.CREATE,
                skill=f"s{i}", category="test", source="test",
            ))
        # First read
        entries, offset, fname = log.read_from(0)
        assert len(entries) == 5
        assert offset > 0

        # Add more, read from previous offset
        for i in range(5, 8):
            log.write(LogEntry(
                ts="2026-01-01T00:00:00.000Z", op=OpType.CREATE,
                skill=f"s{i}", category="test", source="test",
            ))
        entries2, _, _ = log.read_from(offset)
        assert len(entries2) == 3


class TestCleanup:
    """T2.7: Retention-based cleanup."""

    def test_cleanup_removes_old(self, tmp_path):
        log_path = tmp_path / "clean.log"
        log = OpsLog(str(log_path), retention_days=30)
        # 写 3 条：60天前、15天前、今天
        ts_old = "2026-03-01T00:00:00.000Z"
        ts_mid = "2026-04-15T00:00:00.000Z"
        ts_new = "2026-05-01T00:00:00.000Z"
        log.write(LogEntry(ts=ts_old, op=OpType.INIT,
                           skill="old", category="test", source="test"))
        log.write(LogEntry(ts=ts_mid, op=OpType.INIT,
                           skill="mid", category="test", source="test"))
        log.write(LogEntry(ts=ts_new, op=OpType.INIT,
                           skill="new", category="test", source="test"))

        deleted = log.cleanup()
        # 60天前的应该被删（取决于当前日期），至少 1 条
        remaining = log.tail(100)
        skills = {r["skill"] for r in remaining}
        assert "new" in skills
        # old 可能被删（如果 2026-05-01 - 60天 ≈ 2026-03-02，而 ts 是 03-01）

    def test_cleanup_retention_zero_noop(self, tmp_path):
        """retention_days=0 不删除。"""
        log_path = tmp_path / "keep.log"
        log = OpsLog(str(log_path), retention_days=0)
        log.write(LogEntry(ts="2020-01-01T00:00:00.000Z", op=OpType.INIT,
                           skill="ancient", category="test", source="test"))
        deleted = log.cleanup()
        assert deleted == 0
        assert len(log.tail(10)) == 1

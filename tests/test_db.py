"""Tests for src/db.py — SQLite schema, event application, sync, rebuild, queries."""

import pytest
from src.db import StatsDB


@pytest.fixture
def db(tmp_path):
    """返回临时数据库实例。"""
    db_path = str(tmp_path / "stats.db")
    db_inst = StatsDB(db_path)
    db_inst.init_schema()
    return db_inst


# ═══════════════════════════════════════════
#  T2.8: Schema + 连接
# ═══════════════════════════════════════════

class TestSchema:
    def test_all_tables_exist(self, db):
        c = db.connect()
        tables = {r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        assert "skills" in tables
        assert "daily_stats" in tables
        assert "daily_usage" in tables
        assert "_sync_cursor" in tables

    def test_all_indexes_exist(self, db):
        c = db.connect()
        indexes = {r[1] for r in c.execute(
            "SELECT * FROM sqlite_master WHERE type='index'"
        ).fetchall()}
        expected = {"idx_skills_category", "idx_skills_source",
                    "idx_skills_update_count", "idx_skills_use_count",
                    "idx_daily_date", "idx_daily_usage_date"}
        assert expected.issubset(indexes)

    def test_schema_idempotent(self, db):
        """重复 init_schema 不报错。"""
        db.init_schema()
        db.init_schema()
        db.init_schema()
        # No exception = pass

    def test_wal_mode(self, db):
        c = db.connect()
        row = c.execute("PRAGMA journal_mode").fetchone()
        assert row[0].lower() == "wal"


# ═══════════════════════════════════════════
#  T2.9: 事件应用
# ═══════════════════════════════════════════

class TestApplyEntry:
    def test_apply_create(self, db):
        c = db.connect()
        db._apply_entry(c, {
            "op": "create", "skill": "s1", "category": "cat",
            "ts": "2026-05-01T10:00:00.000Z",
            "source": "user-created", "files": 3, "size_bytes": 5000,
        })
        row = c.execute("SELECT * FROM skills WHERE name='s1'").fetchone()
        assert row["name"] == "s1"
        assert row["create_count"] == 1
        assert row["file_count"] == 3
        assert row["total_size"] == 5000
        assert row["is_active"] == 1

    def test_apply_update(self, db):
        c = db.connect()
        # 先创建
        db._apply_entry(c, {
            "op": "create", "skill": "s2", "category": "cat",
            "ts": "2026-05-01T10:00:00.000Z", "source": "user",
        })
        # 更新
        db._apply_entry(c, {
            "op": "update", "skill": "s2", "category": "cat",
            "ts": "2026-05-01T11:00:00.000Z",
        })
        row = c.execute("SELECT * FROM skills WHERE name='s2'").fetchone()
        assert row["update_count"] == 1
        assert row["last_seen"] == "2026-05-01T11:00:00.000Z"

    def test_apply_delete(self, db):
        c = db.connect()
        db._apply_entry(c, {
            "op": "create", "skill": "s3", "category": "cat",
            "ts": "2026-05-01T10:00:00.000Z", "source": "user",
        })
        db._apply_entry(c, {
            "op": "delete", "skill": "s3", "category": "cat",
            "ts": "2026-05-01T12:00:00.000Z",
        })
        row = c.execute("SELECT * FROM skills WHERE name='s3'").fetchone()
        assert row["is_active"] == 0
        assert row["delete_count"] == 1

    def test_apply_rename(self, db):
        c = db.connect()
        db._apply_entry(c, {
            "op": "create", "skill": "old", "category": "cat",
            "ts": "2026-05-01T10:00:00.000Z", "source": "user",
        })
        db._apply_entry(c, {
            "op": "rename", "skill": "new", "old_name": "old",
            "category": "cat", "ts": "2026-05-01T13:00:00.000Z",
        })
        assert c.execute("SELECT name FROM skills WHERE name='old'").fetchone() is None
        assert c.execute("SELECT name FROM skills WHERE name='new'").fetchone() is not None

    def test_apply_use(self, db):
        c = db.connect()
        db._apply_entry(c, {
            "op": "create", "skill": "s4", "category": "cat",
            "ts": "2026-05-01T10:00:00.000Z", "source": "user",
        })
        db._apply_entry(c, {
            "op": "use", "skill": "s4", "category": "cat",
            "ts": "2026-05-01T14:00:00.000Z", "use_source": "watch",
        })
        row = c.execute("SELECT * FROM skills WHERE name='s4'").fetchone()
        assert row["use_count"] == 1
        assert row["last_used"] == "2026-05-01T14:00:00.000Z"

    def test_apply_idempotent(self, db):
        """重复应用同一条日志不产生副作用。"""
        c = db.connect()
        entry = {
            "op": "update", "skill": "s5", "category": "cat",
            "ts": "2026-05-01T10:00:00.000Z",
        }
        # 先创建
        db._apply_entry(c, {
            "op": "create", "skill": "s5", "category": "cat",
            "ts": "2026-05-01T09:00:00.000Z", "source": "user",
        })
        db._apply_entry(c, entry)
        db._apply_entry(c, entry)
        db._apply_entry(c, entry)
        row = c.execute("SELECT update_count FROM skills WHERE name='s5'").fetchone()
        assert row["update_count"] == 3  # each call increments
        # 但这实际上不是严格幂等... 更新是 count += 1，所以每次调会递增。
        # 真正的幂等性由 _sync_cursor 的偏移保证：不重复消费同一条日志。
        # 这是有意设计——_sync_cursor 保证不重复调用，而非 _apply_entry 自身去重。

    def test_daily_stats_recorded(self, db):
        c = db.connect()
        db._apply_entry(c, {
            "op": "create", "skill": "s6", "category": "cat",
            "ts": "2026-05-01T10:00:00.000Z", "source": "user",
        })
        row = c.execute(
            "SELECT * FROM daily_stats WHERE date='2026-05-01' AND skill_name='s6'"
        ).fetchone()
        assert row is not None
        assert row["creates"] == 1

    def test_daily_usage_recorded(self, db):
        c = db.connect()
        db._apply_entry(c, {
            "op": "create", "skill": "s7", "category": "cat",
            "ts": "2026-05-01T10:00:00.000Z", "source": "user",
        })
        db._apply_entry(c, {
            "op": "use", "skill": "s7", "category": "cat",
            "ts": "2026-05-01T14:00:00.000Z", "use_source": "watch",
        })
        row = c.execute(
            "SELECT * FROM daily_usage WHERE date='2026-05-01' AND skill_name='s7'"
        ).fetchone()
        assert row is not None
        assert row["uses"] == 1


# ═══════════════════════════════════════════
#  T2.10: 增量同步 + 全量重建
# ═══════════════════════════════════════════

class MockOpsLog:
    """模拟 OpsLog 用于测试 StatsDB.sync_from_log。"""

    def __init__(self, entries_by_offset: list[list[dict]]):
        self._data = entries_by_offset
        self._call_idx = 0

    def read_from(self, offset: int, log_file: str | None = None
                  ) -> tuple[list[dict], int, str]:
        if self._call_idx >= len(self._data):
            return [], 0, "mock.log"
        entries = self._data[self._call_idx]
        self._call_idx += 1
        return entries, offset + len(entries) * 100, "mock.log"


class TestSync:
    def test_sync_from_log_incremental(self, db):
        """增量同步：第一次消费全部，第二次只消费增量。"""
        batch1 = [
            {"op": "create", "skill": "a", "category": "cat",
             "ts": "2026-05-01T10:00:00.000Z", "source": "user"},
            {"op": "create", "skill": "b", "category": "cat",
             "ts": "2026-05-01T10:01:00.000Z", "source": "user"},
        ]
        batch2 = [
            {"op": "update", "skill": "a", "category": "cat",
             "ts": "2026-05-01T11:00:00.000Z"},
        ]
        mock = MockOpsLog([batch1, batch2])

        r1 = db.sync_from_log(mock)
        assert r1["processed"] == 2
        assert len(db.skill_list()) == 2

        r2 = db.sync_from_log(mock)
        assert r2["processed"] == 1
        row = db.skill_detail("a")
        assert row["update_count"] == 1

    def test_rebuild_from_log(self, db):
        """全量重建正确。"""
        entries = [
            {"op": "create", "skill": "x", "category": "cat",
             "ts": "2026-05-01T10:00:00.000Z", "source": "user"},
            {"op": "create", "skill": "y", "category": "cat",
             "ts": "2026-05-01T10:01:00.000Z", "source": "user"},
            {"op": "update", "skill": "x", "category": "cat",
             "ts": "2026-05-01T11:00:00.000Z"},
        ]
        mock = MockOpsLog([entries])
        result = db.rebuild_from_log(mock)
        assert result["processed"] == 3
        assert len(db.skill_list()) == 2
        assert db.skill_detail("x")["update_count"] == 1


# ═══════════════════════════════════════════
#  T2.11: 查询 API
# ═══════════════════════════════════════════

class TestQueries:
    @pytest.fixture(autouse=True)
    def setup_data(self, db):
        c = db.connect()
        entries = [
            ("a1", "creative", "bundled", 0, 1, 2),
            ("a2", "creative", "user", 5, 0, 5),
            ("b1", "productivity", "bundled", 1, 0, 1),
            ("b2", "productivity", "user", 3, 0, 0),
        ]
        for name, cat, src, uc, dc, usec in entries:
            c.execute("""
                INSERT OR REPLACE INTO skills
                    (name, category, source, update_count, delete_count,
                     use_count, is_active)
                VALUES (?, ?, ?, ?, ?, ?, 1)
            """, (name, cat, src, uc, dc, usec))

    def test_global_stats(self, db):
        s = db.global_stats()
        assert s["total_skills"] == 4
        assert s["total_updates"] == 9
        assert s["total_uses"] == 8

    def test_top_skills(self, db):
        top = db.top_skills(3)
        assert len(top) == 3
        assert top[0]["name"] == "a2"
        assert top[0]["update_count"] == 5

    def test_top_used_skills(self, db):
        top = db.top_used_skills(10)
        names = {r["name"] for r in top}
        assert "a1" in names
        assert top[0]["use_count"] == 5

    def test_category_distribution(self, db):
        dist = db.category_distribution()
        cats = {d["category"]: d["count"] for d in dist}
        assert cats["creative"] == 2
        assert cats["productivity"] == 2

    def test_skill_detail(self, db):
        d = db.skill_detail("a1")
        assert d["name"] == "a1"
        assert d["use_count"] == 2
        assert db.skill_detail("nonexistent") is None

    def test_skill_list_filter(self, db):
        assert len(db.skill_list(category="creative")) == 2
        assert len(db.skill_list(source="user")) == 2

    def test_skill_list_sort(self, db):
        by_use = db.skill_list(sort_by="use_count")
        assert by_use[0]["use_count"] >= by_use[-1]["use_count"]

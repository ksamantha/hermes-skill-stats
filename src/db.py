"""SQLite 统计存储 — 预聚合 Skill 操作统计。

Schema v2：4 表（skills, daily_stats, daily_usage, _sync_cursor）
功能：增量同步（幂等）、全量重建、统计查询。
"""

from __future__ import annotations
import sqlite3
from pathlib import Path


SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS skills (
    name         TEXT PRIMARY KEY,
    category     TEXT NOT NULL,
    source       TEXT NOT NULL,
    description  TEXT,
    version      TEXT,
    author       TEXT,
    tags         TEXT,
    related      TEXT,
    file_count   INTEGER DEFAULT 0,
    total_size   INTEGER DEFAULT 0,
    first_seen   TEXT,
    last_seen    TEXT,
    create_count INTEGER DEFAULT 0,
    update_count INTEGER DEFAULT 0,
    delete_count INTEGER DEFAULT 0,
    use_count    INTEGER DEFAULT 0,
    last_used    TEXT,
    is_active    INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS daily_stats (
    date       TEXT,
    skill_name TEXT,
    creates    INTEGER DEFAULT 0,
    updates    INTEGER DEFAULT 0,
    deletes    INTEGER DEFAULT 0,
    PRIMARY KEY (date, skill_name)
);

CREATE TABLE IF NOT EXISTS daily_usage (
    date       TEXT,
    skill_name TEXT,
    uses       INTEGER DEFAULT 0,
    PRIMARY KEY (date, skill_name)
);

CREATE TABLE IF NOT EXISTS _sync_cursor (
    id          INTEGER PRIMARY KEY DEFAULT 1,
    log_file    TEXT,
    last_offset INTEGER,
    last_ts     TEXT
);

CREATE INDEX IF NOT EXISTS idx_skills_category ON skills(category);
CREATE INDEX IF NOT EXISTS idx_skills_source ON skills(source);
CREATE INDEX IF NOT EXISTS idx_skills_update_count ON skills(update_count DESC);
CREATE INDEX IF NOT EXISTS idx_skills_use_count ON skills(use_count DESC);
CREATE INDEX IF NOT EXISTS idx_daily_date ON daily_stats(date);
CREATE INDEX IF NOT EXISTS idx_daily_usage_date ON daily_usage(date);
"""


class StatsDB:
    """SQLite 统计数据库。WAL 模式，支持读并发。"""

    def __init__(self, db_path: str = "data/stats.db"):
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        if self._conn is None:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def init_schema(self) -> None:
        """建表。幂等（每一步都用 IF NOT EXISTS）。"""
        with self.connect():
            self._conn.executescript(SCHEMA_V2)

    # ═══════════════════════════════════════════
    #  T2.9: 事件应用
    # ═══════════════════════════════════════════

    def _apply_entry(self, c: sqlite3.Connection, entry: dict) -> None:
        """幂等应用单条日志事件。"""
        op = entry["op"]
        skill = entry["skill"]
        ts = entry["ts"]
        date = ts[:10]

        if op in ("init", "create"):
            c.execute("""
                INSERT OR REPLACE INTO skills
                    (name, category, source, first_seen, last_seen,
                     file_count, total_size, is_active, create_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, 1)
            """, (skill, entry.get("category", ""), entry.get("source", ""),
                  ts, ts, entry.get("files", 0), entry.get("size_bytes", 0)))

        elif op == "update":
            c.execute("""
                UPDATE skills SET
                    last_seen = ?,
                    update_count = update_count + 1
                WHERE name = ?
            """, (ts, skill))

        elif op == "delete":
            c.execute("""
                UPDATE skills SET
                    is_active = 0,
                    last_seen = ?,
                    delete_count = delete_count + 1
                WHERE name = ?
            """, (ts, skill))

        elif op == "rename":
            c.execute("""
                UPDATE skills SET
                    name = ?,
                    last_seen = ?
                WHERE name = ?
            """, (skill, ts, entry["old_name"]))

        elif op == "use":
            c.execute("""
                UPDATE skills SET
                    use_count = use_count + 1,
                    last_used = ?
                WHERE name = ?
            """, (ts, skill))
            c.execute("""
                INSERT INTO daily_usage (date, skill_name, uses)
                VALUES (?, ?, 1)
                ON CONFLICT(date, skill_name) DO UPDATE SET uses = uses + 1
            """, (date, skill))
            return  # use 事件不写 daily_stats

        # 变更事件写 daily_stats
        if op != "use":
            field = op if op in ("create", "update", "delete") else "create"
            c.execute(f"""
                INSERT INTO daily_stats (date, skill_name, {field}s)
                VALUES (?, ?, 1)
                ON CONFLICT(date, skill_name) DO UPDATE SET {field}s = {field}s + 1
            """, (date, skill))

    # ═══════════════════════════════════════════
    #  T2.10: 增量同步 + 全量重建
    # ═══════════════════════════════════════════

    def sync_from_log(self, ops_log) -> dict:
        """增量同步：从日志的 last_offset 处读取并应用新事件。

        参数 ops_log 需要有 read_from(offset, log_file) 方法。
        返回 {"processed": N}。
        """
        cursor = self._get_cursor()
        entries, new_offset, current_file = ops_log.read_from(
            offset=cursor["last_offset"] or 0,
            log_file=cursor["log_file"],
        )
        if not entries:
            return {"processed": 0}

        processed = 0
        with self.connect() as c:
            for entry in entries:
                self._apply_entry(c, entry)
                processed += 1
            self._update_cursor(c, current_file, new_offset,
                                entries[-1]["ts"])

        return {"processed": processed}

    def rebuild_from_log(self, ops_log) -> dict:
        """全量重建：清空数据，从日志第 0 行重新消费。

        ops_log 需要 read_from(0, None) 支持。
        """
        with self.connect() as c:
            c.execute("DELETE FROM skills")
            c.execute("DELETE FROM daily_stats")
            c.execute("DELETE FROM daily_usage")
            c.execute("DELETE FROM _sync_cursor")

        # 从日志第 0 行开始全量重放
        entries, _, current_file = ops_log.read_from(0)
        if not entries:
            return {"processed": 0}

        processed = 0
        with self.connect() as c:
            for entry in entries:
                self._apply_entry(c, entry)
                processed += 1
            self._update_cursor(c, current_file, 0, entries[-1]["ts"])

        return {"processed": processed}

    # ═══════════════════════════════════════════
    #  T2.11: 查询 API
    # ═══════════════════════════════════════════

    def global_stats(self) -> dict:
        c = self.connect()
        row = c.execute("""
            SELECT
                COUNT(*) AS total_skills,
                COALESCE(SUM(create_count), 0) AS total_creates,
                COALESCE(SUM(update_count), 0) AS total_updates,
                COALESCE(SUM(delete_count), 0) AS total_deletes,
                COALESCE(SUM(use_count), 0) AS total_uses
            FROM skills WHERE is_active = 1
        """).fetchone()
        return dict(row)

    def top_skills(self, n: int = 10) -> list[dict]:
        c = self.connect()
        rows = c.execute(
            "SELECT name, category, update_count, create_count "
            "FROM skills WHERE is_active = 1 "
            "ORDER BY update_count DESC LIMIT ?", (n,)
        ).fetchall()
        return [dict(r) for r in rows]

    def top_used_skills(self, n: int = 10) -> list[dict]:
        c = self.connect()
        rows = c.execute(
            "SELECT name, category, use_count, last_used "
            "FROM skills WHERE is_active = 1 AND use_count > 0 "
            "ORDER BY use_count DESC LIMIT ?", (n,)
        ).fetchall()
        return [dict(r) for r in rows]

    def category_distribution(self) -> list[dict]:
        c = self.connect()
        rows = c.execute(
            "SELECT category, COUNT(*) AS count "
            "FROM skills WHERE is_active = 1 "
            "GROUP BY category ORDER BY count DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def trends(self, days: int = 30) -> list[dict]:
        c = self.connect()
        rows = c.execute("""
            SELECT date,
                   SUM(creates) AS creates,
                   SUM(updates) AS updates,
                   SUM(deletes) AS deletes
            FROM daily_stats
            WHERE date >= date('now', ? || ' days')
            GROUP BY date ORDER BY date
        """, (f"-{days}",)).fetchall()
        return [dict(r) for r in rows]

    def usage_trends(self, days: int = 30) -> list[dict]:
        c = self.connect()
        rows = c.execute("""
            SELECT date, SUM(uses) AS uses
            FROM daily_usage
            WHERE date >= date('now', ? || ' days')
            GROUP BY date ORDER BY date
        """, (f"-{days}",)).fetchall()
        return [dict(r) for r in rows]

    def skill_detail(self, name: str) -> dict | None:
        c = self.connect()
        row = c.execute(
            "SELECT * FROM skills WHERE name = ?", (name,)
        ).fetchone()
        return dict(row) if row else None

    def skill_list(self, category: str = None, source: str = None,
                   sort_by: str = "name") -> list[dict]:
        c = self.connect()
        query = "SELECT * FROM skills WHERE is_active = 1"
        params: list = []
        if category:
            query += " AND category = ?"
            params.append(category)
        if source:
            query += " AND source = ?"
            params.append(source)
        # 排序
        allowed = {"name": "name", "update_count": "update_count DESC",
                   "use_count": "use_count DESC", "last_seen": "last_seen DESC"}
        order = allowed.get(sort_by, "name")
        query += f" ORDER BY {order}"
        rows = c.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    # ═══════════════════════════════════════════
    #  内部
    # ═══════════════════════════════════════════

    def _get_cursor(self) -> dict:
        c = self.connect()
        row = c.execute("SELECT * FROM _sync_cursor WHERE id = 1").fetchone()
        if row is None:
            return {"last_offset": 0, "last_ts": None, "log_file": None}
        return dict(row)

    def _update_cursor(self, c: sqlite3.Connection, log_file: str,
                       offset: int, ts: str) -> None:
        c.execute("""
            INSERT OR REPLACE INTO _sync_cursor (id, log_file, last_offset, last_ts)
            VALUES (1, ?, ?, ?)
        """, (log_file, offset, ts))

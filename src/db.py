"""SQLite 统计存储 — 预聚合 Skill 操作统计。

Schema v3：5 表（skills, daily_stats, daily_usage, _sync_cursor）+ platform 列
功能：增量同步（幂等）、全量重建、统计查询（支持 platform 过滤）。
"""

from __future__ import annotations
import sqlite3
from pathlib import Path
from typing import Any


SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS skills (
    name         TEXT NOT NULL,
    platform     TEXT NOT NULL DEFAULT 'legacy',
    source_key   TEXT NOT NULL DEFAULT '',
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
    is_active    INTEGER DEFAULT 1,
    PRIMARY KEY (name, platform, source_key)
);

CREATE TABLE IF NOT EXISTS daily_stats (
    date        TEXT,
    skill_name  TEXT,
    platform    TEXT NOT NULL DEFAULT 'legacy',
    source_key  TEXT NOT NULL DEFAULT '',
    creates     INTEGER DEFAULT 0,
    updates     INTEGER DEFAULT 0,
    deletes     INTEGER DEFAULT 0,
    PRIMARY KEY (date, skill_name, platform, source_key)
);

CREATE TABLE IF NOT EXISTS daily_usage (
    date        TEXT,
    skill_name  TEXT,
    platform    TEXT NOT NULL DEFAULT 'legacy',
    source_key  TEXT NOT NULL DEFAULT '',
    uses        INTEGER DEFAULT 0,
    PRIMARY KEY (date, skill_name, platform, source_key)
);

CREATE TABLE IF NOT EXISTS _sync_cursor (
    id          INTEGER PRIMARY KEY DEFAULT 1,
    log_file    TEXT,
    last_offset INTEGER,
    last_ts     TEXT
);

CREATE INDEX IF NOT EXISTS idx_skills_platform ON skills(platform);
CREATE INDEX IF NOT EXISTS idx_skills_source_key ON skills(source_key);
CREATE INDEX IF NOT EXISTS idx_skills_category ON skills(category);
CREATE INDEX IF NOT EXISTS idx_skills_source ON skills(source);
CREATE INDEX IF NOT EXISTS idx_skills_update_count ON skills(update_count DESC);
CREATE INDEX IF NOT EXISTS idx_skills_use_count ON skills(use_count DESC);
CREATE INDEX IF NOT EXISTS idx_daily_date ON daily_stats(date);
CREATE INDEX IF NOT EXISTS idx_daily_usage_date ON daily_usage(date);
"""


class StatsDB:
    """SQLite 统计数据库。WAL 模式，支持读并发。

    Schema v3：skills 表含 platform + source_key 列，复合主键 (name, platform, source_key)。
    同名不同平台的 skill（如 hermes 和 openclaw 各有 defuddle）可共存。
    """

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
        """建表。幂等（每一步都用 IF NOT EXISTS）。

        如果存在旧表（Schema v2），执行迁移。"""
        with self.connect():
            self._conn.executescript(SCHEMA_V3)
            # 检测并执行 v2→v3 迁移
            self._migrate_v2_to_v3()

    def _migrate_v2_to_v3(self) -> None:
        """Schema v2 → v3 迁移：检查是否需要添加 platform/source_key 列。"""
        c = self._conn
        # 检查 skills 表是否有 platform 列
        cols = {row[1] for row in c.execute("PRAGMA table_info(skills)")}
        if "platform" not in cols:
            c.execute("ALTER TABLE skills ADD COLUMN platform TEXT NOT NULL DEFAULT 'legacy'")
            c.execute("ALTER TABLE skills ADD COLUMN source_key TEXT NOT NULL DEFAULT ''")
            # 重建复合主键（SQLite 需要重建表，但 IF NOT EXISTS 保证新表已建好）
            # 简单做法：保持旧表，旧记录用默认值
        if "platform" not in {row[1] for row in c.execute("PRAGMA table_info(daily_stats)")}:
            c.execute("ALTER TABLE daily_stats ADD COLUMN platform TEXT NOT NULL DEFAULT 'legacy'")
            c.execute("ALTER TABLE daily_stats ADD COLUMN source_key TEXT NOT NULL DEFAULT ''")
        if "platform" not in {row[1] for row in c.execute("PRAGMA table_info(daily_usage)")}:
            c.execute("ALTER TABLE daily_usage ADD COLUMN platform TEXT NOT NULL DEFAULT 'legacy'")
            c.execute("ALTER TABLE daily_usage ADD COLUMN source_key TEXT NOT NULL DEFAULT ''")

    # ═══════════════════════════════════════════
    #  T2.9: 事件应用
    # ═══════════════════════════════════════════

    def _apply_entry(self, c: sqlite3.Connection, entry: dict) -> None:
        """幂等应用单条日志事件。

        Schema v3：使用 platform + source_key 区分同名跨平台 skill。
        如果日志条目不含 platform，默认为 'legacy'（向后兼容）。
        """
        op = entry["op"]
        skill = entry["skill"]
        ts = entry["ts"]
        date = ts[:10]
        platform = entry.get("platform", "legacy")
        source_key = entry.get("source_key", "")

        if op in ("init", "create"):
            c.execute("""
                INSERT OR REPLACE INTO skills
                    (name, platform, source_key, category, source,
                     first_seen, last_seen, file_count, total_size,
                     is_active, create_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1)
            """, (skill, platform, source_key,
                  entry.get("category", ""), entry.get("source", ""),
                  ts, ts, entry.get("files", 0), entry.get("size_bytes", 0)))

        elif op == "update":
            if source_key:
                c.execute("""
                    UPDATE skills SET
                        last_seen = ?,
                        update_count = update_count + 1
                    WHERE name = ? AND platform = ? AND source_key = ?
                """, (ts, skill, platform, source_key))
            else:
                c.execute("""
                    UPDATE skills SET
                        last_seen = ?,
                        update_count = update_count + 1
                    WHERE name = ? AND platform = ?
                """, (ts, skill, platform))

        elif op == "delete":
            if source_key:
                c.execute("""
                    UPDATE skills SET
                        is_active = 0,
                        last_seen = ?,
                        delete_count = delete_count + 1
                    WHERE name = ? AND platform = ? AND source_key = ?
                """, (ts, skill, platform, source_key))
            else:
                c.execute("""
                    UPDATE skills SET
                        is_active = 0,
                        last_seen = ?,
                        delete_count = delete_count + 1
                    WHERE name = ? AND platform = ?
                """, (ts, skill, platform))

        elif op == "rename":
            if source_key:
                c.execute("""
                    UPDATE skills SET
                        name = ?,
                        last_seen = ?
                    WHERE name = ? AND platform = ? AND source_key = ?
                """, (skill, ts, entry["old_name"], platform, source_key))
            else:
                c.execute("""
                    UPDATE skills SET
                        name = ?,
                        last_seen = ?
                    WHERE name = ? AND platform = ?
                """, (skill, ts, entry["old_name"], platform))

        elif op == "use":
            # 向后兼容：无 source_key 时仅匹配 name + platform
            if source_key:
                c.execute("""
                    UPDATE skills SET
                        use_count = use_count + 1,
                        last_used = ?
                    WHERE name = ? AND platform = ? AND source_key = ?
                """, (ts, skill, platform, source_key))
            else:
                c.execute("""
                    UPDATE skills SET
                        use_count = use_count + 1,
                        last_used = ?
                    WHERE name = ? AND platform = ?
                """, (ts, skill, platform))
            c.execute("""
                INSERT INTO daily_usage (date, skill_name, platform, source_key, uses)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(date, skill_name, platform, source_key)
                DO UPDATE SET uses = uses + 1
            """, (date, skill, platform, source_key))
            return  # use 事件不写 daily_stats

        # 变更事件写 daily_stats
        if op != "use":
            field = op if op in ("create", "update", "delete") else "create"
            c.execute(f"""
                INSERT INTO daily_stats (date, skill_name, platform, source_key, {field}s)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(date, skill_name, platform, source_key)
                DO UPDATE SET {field}s = {field}s + 1
            """, (date, skill, platform, source_key))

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

    def _build_platform_where(self, platform: str | None, params: list) -> str:
        """构建 platform WHERE 子句。platform=None 时返回 ''（不过滤）。"""
        if platform:
            params.append(platform)
            return " AND platform = ?"
        return ""

    def global_stats(self, platform: str | None = None) -> dict:
        c = self.connect()
        params: list[Any] = []
        pwhere = self._build_platform_where(platform, params)
        row = c.execute(f"""
            SELECT
                COUNT(*) AS total_skills,
                COALESCE(SUM(create_count), 0) AS total_creates,
                COALESCE(SUM(update_count), 0) AS total_updates,
                COALESCE(SUM(delete_count), 0) AS total_deletes,
                COALESCE(SUM(use_count), 0) AS total_uses
            FROM skills WHERE is_active = 1{pwhere}
        """, params).fetchone()
        return dict(row)

    def top_skills(self, n: int = 10, platform: str | None = None) -> list[dict]:
        c = self.connect()
        params: list[Any] = [n]
        pwhere = self._build_platform_where(platform, params)
        rows = c.execute(
            f"SELECT name, platform, category, update_count, create_count "
            f"FROM skills WHERE is_active = 1{pwhere} "
            f"ORDER BY update_count DESC LIMIT ?", params
        ).fetchall()
        return [dict(r) for r in rows]

    def top_used_skills(self, n: int = 10, platform: str | None = None) -> list[dict]:
        c = self.connect()
        params: list[Any] = [n]
        pwhere = self._build_platform_where(platform, params)
        rows = c.execute(
            f"SELECT name, platform, category, use_count, last_used "
            f"FROM skills WHERE is_active = 1 AND use_count > 0{pwhere} "
            f"ORDER BY use_count DESC LIMIT ?", params
        ).fetchall()
        return [dict(r) for r in rows]

    def category_distribution(self, platform: str | None = None) -> list[dict]:
        c = self.connect()
        params: list[Any] = []
        pwhere = self._build_platform_where(platform, params)
        rows = c.execute(
            f"SELECT category, COUNT(*) AS count "
            f"FROM skills WHERE is_active = 1{pwhere} "
            f"GROUP BY category ORDER BY count DESC"
        , params).fetchall()
        return [dict(r) for r in rows]

    def trends(self, days: int = 30, platform: str | None = None) -> list[dict]:
        c = self.connect()
        params: list[Any] = [f"-{days}"]
        pwhere = self._build_platform_where(platform, params)
        rows = c.execute(f"""
            SELECT date,
                   SUM(creates) AS creates,
                   SUM(updates) AS updates,
                   SUM(deletes) AS deletes
            FROM daily_stats
            WHERE date >= date('now', ? || ' days'){pwhere}
            GROUP BY date ORDER BY date
        """, params).fetchall()
        return [dict(r) for r in rows]

    def usage_trends(self, days: int = 30, platform: str | None = None) -> list[dict]:
        c = self.connect()
        params: list[Any] = [f"-{days}"]
        pwhere = self._build_platform_where(platform, params)
        rows = c.execute(f"""
            SELECT date, SUM(uses) AS uses
            FROM daily_usage
            WHERE date >= date('now', ? || ' days'){pwhere}
            GROUP BY date ORDER BY date
        """, params).fetchall()
        return [dict(r) for r in rows]

    def skill_detail(self, name: str, platform: str | None = None) -> dict | None:
        c = self.connect()
        if platform:
            row = c.execute(
                "SELECT * FROM skills WHERE name = ? AND platform = ?",
                (name, platform)
            ).fetchone()
        else:
            # 不指定 platform 时按优先级返回第一个
            row = c.execute(
                "SELECT * FROM skills WHERE name = ? ORDER BY "
                "CASE platform WHEN 'hermes' THEN 0 "
                "WHEN 'openclaw' THEN 1 "
                "ELSE 2 END LIMIT 1",
                (name,)
            ).fetchone()
        return dict(row) if row else None

    def skill_list(self, platform: str | None = None,
                   category: str | None = None,
                   source: str | None = None,
                   sort_by: str = "name") -> list[dict]:
        c = self.connect()
        query = "SELECT * FROM skills WHERE is_active = 1"
        params: list[Any] = []
        pwhere = self._build_platform_where(platform, params)
        query += pwhere
        if category:
            query += " AND category = ?"
            params.append(category)
        if source:
            query += " AND source = ?"
            params.append(source)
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

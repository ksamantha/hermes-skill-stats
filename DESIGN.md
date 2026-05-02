# Hermes Skill Stats — 架构设计

**版本**：v1.0.1（双平台支持）

---

## 1. 总体架构

```
                    ┌──────────────────────────────────────────────┐
                    │  多源 Skill 目录（四来源）                     │
                    │                                              │
                    │  ┌─ hermes:        ~/.hermes/skills/         │
                    │  ├─ openclaw-builtin: npm-global/.../skills/ │
                    │  ├─ openclaw-installed: ~/.openclaw/skills/  │
                    │  └─ openclaw-workspace: ~/.openclaw/workspace/skills/ │
                    └──────────┬───────────────────────┬──────────┘
                               │                       │
                    (inotify)  │              (手动)    │
                    hss watch  │              hss snapshot
                    (逐源独立)   │              (逐源循环)
                         │     │                       │
                         ▼     │                       ▼
                    ┌──────────┴───────────────────────┴──────────┐
                    │          skill_ops.log (JSONL)               │  ← unified event log
                    │   ~/.hermes/logs/skill_ops.log               │     每条带 platform 字段
                    │   带轮转 + 保留策略 + fcntl 文件锁            │
                    └──────────────────────┬───────────────────────┘
                                           │
                               增量同步     │  hss db-sync
                                           ▼
                    ┌──────────────────────────────────────────────┐
                    │         stats.db (SQLite) WAL 模式            │
                    │   data/stats.db                              │
                    │   Schema v3: 5 表 8 索引, 含 platform 列      │
                    └──────────────────────┬───────────────────────┘
                                           │
                                    SQL 查询                       │
                                           │
                    ┌──────────────────────┴───────────────────────┐
                    │      hss serve (FastAPI)                      │
                    │      - REST API 支持 ?platform= 过滤           │
                    │      - Jinja2 模板渲染                        │
                    │      - Markdown → HTML + 代码高亮              │
                    └──────────────────────┬───────────────────────┘
                                           │ HTTP
                                           ▼
                    ┌──────────────────────────────────────────────┐
                    │     浏览器 Dashboard (平台切换器)              │
                    │     原生 JS + Chart.js + highlight.js        │
                    │     All | Hermes | OpenClaw 三档切换          │
                    └──────────────────────────────────────────────┘

        data/skills/hermes/           (Hermes 源镜像)
        data/skills/openclaw-builtin/ (OpenClaw 内置镜像，只读)
        data/skills/openclaw-installed/ (OpenClaw 已安装镜像)
        data/skills/openclaw-workspace/ (OpenClaw 工作区镜像)
        (每个源独立 git 追踪)
```

**四层数据架构**（v1.0.1 更新）：

| 层级 | 存储 | 用途 | 读写 |
|------|------|------|------|
| L1 源 | 多源 Skill 目录（4 个） | Skill 原始文件 | 只读 |
| L2 日志 | `skill_ops.log` | 事件记录（不可变，含 platform） | 只追加 |
| L3 统计 | `stats.db` (SQLite) | 预聚合查询（含 platform 列） | 读写（日志同步） |
| L4 快照 | `data/skills/<source_key>/` (Git) | 文件版本历史（每源独立） | 写入（snapshot） |

**外部集成**：

```
OpenClaw Agent ──after_tool_call──▶ hss-skill-tracker Plugin
       │                                │
       │ (工具调用)                      │ 写入
       ▼                                ▼
  skill_ops.log ◀──────────────────────┘ (op="use", platform="openclaw")
  (统一日志)
```

---

## 2. 模块设计

### 2.1 项目文件结构

```
hermes-skill-stats/
│
├── README.md
├── FEASIBILITY.md
├── REQUIREMENTS.md
├── DESIGN.md                    ← 本文件（v1.0.1: 多源架构）
├── pyproject.toml
├── config.yaml                  # 默认配置文件（含 sources 多源配置）
├── hss_config.example.yaml      # 配置示例模板
│
├── src/
│   ├── __init__.py
│   ├── cli.py                   # 命令路由（+ --platform 参数）
│   ├── config.py                # 配置加载（+ sources 多源模式）
│   ├── log.py                   # 操作日志（+ platform 字段）
│   ├── db.py                    # SQLite（Schema v3: + platform 列）
│   ├── snapshot.py              # 快照引擎（循环多源）
│   ├── diff.py                  # 树级哈希 diff（不变）
│   ├── stats.py                 # 统计查询（+ platform 过滤）
│   ├── info.py                  # Skill 详情（多源路由）
│   ├── server.py                # FastAPI 应用入口
│   ├── api.py                   # API 路由（+ ?platform= 过滤）
│   └── watcher.py               # 文件监听（多目录独立 observer）
│
├── templates/
│   ├── base.html                # 基础布局（+ 平台切换器）
│   ├── dashboard.html           # 仪表板首页（+ 平台筛选逻辑）
│   ├── skills.html              # Skill 分类列表（+ 平台列）
│   └── skill_detail.html        # Skill 详情页（+ 平台标签）
│
├── static/
│   └── app.css                  # 全局样式（+ 平台标签色）
│
├── plugins/
│   └── hss-skill-tracker/       # 🔥 v1.0.1: OpenClaw 插件
│       ├── SKILL.md
│       ├── package.json
│       ├── tsconfig.json
│       └── handler.ts           # after_tool_call → 写日志
│
├── data/                        # ⚠️ Git 追踪
│   ├── skills/
│   │   ├── hermes/              # Hermes 源镜像
│   │   ├── openclaw-builtin/    # OpenClaw 内置镜像（只读）
│   │   ├── openclaw-installed/  # OpenClaw 已安装镜像
│   │   └── openclaw-workspace/   # OpenClaw 工作区镜像
│   ├── stats.db                 # SQLite 数据库
│   └── stats-v3.db              # 🔥 Schema v3 数据库
│
├── tests/
│   ├── __init__.py
│   ├── test_log.py
│   ├── test_db.py
│   ├── test_snapshot.py
│   ├── test_diff.py
│   ├── test_api.py
│   │   # 🔥 v1.0.1 新增测试
│   ├── test_multi_source.py     # 多源配置 + 平台过滤
│   └── fixtures/
│       ├── source/              # 模拟 ~/.hermes/skills/ 结构
│       ├── bundled_manifest.txt
│       ├── openclaw_source/     # 🔥 模拟 OpenClaw skill 结构
│       │   └── openclaw-builtin/
│       │       ├── weather/
│       │       │   └── SKILL.md
│       │       └── taskflow/
│       │           └── SKILL.md
│       └── openclaw_meta.json   # 🔥 模拟 _meta.json
│
└── scripts/
    └── install.sh
```

---

### 2.2 `src/config.py` — 配置管理（v1.0.1 更新）

**职责**：加载 YAML 配置，验证，提供默认值。支持单源向后兼容和多源模式。

```python
from dataclasses import dataclass, field
from pathlib import Path
import yaml

@dataclass
class LogConfig:
    path: str = "~/.hermes/logs/skill_ops.log"
    max_size_mb: int = 10
    max_files: int = 5
    retention_days: int = 90

@dataclass
class PollingConfig:
    interval_seconds: int = 30
    dashboard_auto_refresh: bool = True

@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8742

@dataclass
class SkillSourceConfig:
    """单个 Skill 来源配置。"""
    label: str = ""
    skills_root: str = ""
    category_provider: str = "filesystem"   # "filesystem" | "fixed"
    manifest: str | None = None
    platform: str = "hermes"
    compact: bool = False                    # 扁平结构
    watch_enabled: bool = True
    readonly: bool = False
    resolve_symlinks: bool = False

@dataclass
class AppConfig:
    log: LogConfig = field(default_factory=LogConfig)
    polling: PollingConfig = field(default_factory=PollingConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    skills_root: str | None = None           # 向后兼容：单源模式
    sources: dict[str, SkillSourceConfig] | None = None  # 多源模式
    data_dir: str = "data"

    @property
    def active_platforms(self) -> list[str]:
        """返回所有启用的平台列表。"""
        if self.sources:
            return list(dict.fromkeys(
                s.platform for s in self.sources.values()
            ))
        return ["legacy"]

    def get_source_keys(self) -> list[str]:
        """返回所有源的 key 列表。"""
        if self.sources:
            return list(self.sources.keys())
        # 向后兼容：用单 skills_root 构造一个源
        return ["default"]

    def get_source(self, key: str) -> SkillSourceConfig | None:
        """获取指定源的配置。"""
        if self.sources and key in self.sources:
            return self.sources[key]
        if key == "default" and self.skills_root:
            return SkillSourceConfig(
                label="Default",
                skills_root=self.skills_root,
                platform="legacy",
            )
        return None


def load_config(path: str = "config.yaml") -> AppConfig:
    """
    加载优先级:
      1. 项目 config.yaml
      2. ~/.hermes/hss_config.yaml (用户覆盖)
      3. 代码默认值

    多源模式：config.yaml 中定义 sources 字典
    向后兼容：config.yaml 中使用 skills_root（单源），自动转为 legacy 平台
    """
    cfg = AppConfig()
    # 1. 项目默认
    if Path(path).exists():
        _merge(cfg, yaml.safe_load(Path(path).read_text()))
    # 2. 用户覆盖
    user_path = Path("~/.hermes/hss_config.yaml").expanduser()
    if user_path.exists():
        _merge(cfg, yaml.safe_load(user_path.read_text()))
    # 3. 缺乏 sources 但有 skills_root = 向后兼容
    if cfg.sources is None and cfg.skills_root:
        cfg.sources = {
            "default": SkillSourceConfig(
                label="Legacy",
                skills_root=cfg.skills_root,
                platform="legacy",
            )
        }
    return cfg
```

**配置合并规则**：深度合并，用户配置覆盖项目默认，未设置的保持默认。

**向后兼容保证**：
- 已有 `config.yaml`（仅有 `skills_root`）→ 自动升级为单源模式
- 新 `config.yaml`（含 `sources`）→ 多源模式
- 两种模式切换不需要迁移数据

---

### 2.3 `src/log.py` — 操作日志系统

**职责**：JSONL 日志的写入、轮转、保留、读取。

#### 2.3.1 日志格式（v1.0.1 更新：+ platform 字段）

每行一条 JSON，字段定义见 REQUIREMENTS.md §F12。

**严格的字段约束**：

```python
from enum import Enum
from dataclasses import dataclass
from datetime import datetime, timezone

class OpType(str, Enum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    RENAME = "rename"
    INIT   = "init"
    USE    = "use"     # 🔥 使用事件（非文件变更，而是被读取）

@dataclass
class LogEntry:
    ts: str          # ISO8601 with milliseconds
    op: OpType
    skill: str
    category: str

    # 🔥 v1.0.1: 平台标识
    platform: str | None = None  # "hermes" | "openclaw" | "legacy"

    # create / init 专用
    source: str | None = None
    files: int | None = None
    size_bytes: int | None = None

    # update 专用
    changed_files: list[str] | None = None
    diff_bytes: int | None = None

    # rename 专用
    old_name: str | None = None

    # use 专用 🔥
    use_source: str | None = None  # "watch" (自动) | "manual" (手动 hss track-use) | "plugin" (OpenClaw Hook)

    def to_json(self) -> str:
        """序列化为一行 JSON，不含换行符。"""
        d = {"ts": self.ts, "op": self.op, "skill": self.skill, "category": self.category}
        for f in ["platform", "source", "files", "size_bytes", "changed_files",
                   "diff_bytes", "old_name", "use_source"]:
            v = getattr(self, f)
            if v is not None:
                d[f] = v
        return json.dumps(d, ensure_ascii=False)
```

#### 2.3.2 核心 API

```python
class OpsLog:
    """JSONL 操作日志。"""

    def __init__(self, config: LogConfig):
        self.path = Path(config.path).expanduser()
        self.max_size = config.max_size_mb * 1024 * 1024
        self.max_files = config.max_files
        self.retention_days = config.retention_days
        self._lock_fd: int | None = None

    # ── 写入 API ──────────────────────────────

    def write(self, entry: LogEntry) -> None:
        """追加一条日志。自动轮转检查。"""
        self._acquire_lock()
        try:
            self._rotate_if_needed()
            self._append(entry.to_json() + "\n")
        finally:
            self._release_lock()

    def write_batch(self, entries: list[LogEntry]) -> None:
        """批量写入（初始基线时使用）。单次加锁。"""
        self._acquire_lock()
        try:
            for e in entries:
                self._rotate_if_needed()
                self._append(e.to_json() + "\n")
        finally:
            self._release_lock()

    # ── 轮转 API ──────────────────────────────

    def _rotate_if_needed(self) -> None:
        """size-based rotation。"""
        if self.path.exists() and self.path.stat().st_size >= self.max_size:
            self._rotate()

    def _rotate(self) -> None:
        """
        轮转逻辑:
          删除 skill_ops.log.<max_files> (如果存在)
          skill_ops.log.<N> → skill_ops.log.<N+1> (N 从大到小)
          skill_ops.log → skill_ops.log.1
          创建新的空 skill_ops.log
        """
        # 删除最旧的
        oldest = Path(str(self.path) + f".{self.max_files}")
        oldest.unlink(missing_ok=True)

        # 逐个重命名
        for n in range(self.max_files - 1, 0, -1):
            src = Path(str(self.path) + f".{n}")
            dst = Path(str(self.path) + f".{n + 1}")
            if src.exists():
                src.rename(dst)

        # 当前文件 → .1
        if self.path.exists():
            self.path.rename(Path(str(self.path) + ".1"))

    # ── 保留策略 API ──────────────────────────

    def cleanup(self) -> int:
        """删除超过 retention_days 的记录。返回删除行数。"""
        if self.retention_days <= 0:
            return 0
        cutoff = datetime.now(timezone.utc).timestamp() - self.retention_days * 86400
        deleted = 0
        for log_file in self._all_log_files():
            deleted += self._filter_file(log_file, cutoff)
        return deleted

    # ── 读取 API ──────────────────────────────

    def tail(self, n: int = 20, since: str | None = None) -> list[dict]:
        """读取最近 n 条日志。since 是 ISO8601 时间戳。"""
        ...

    def read_from(self, offset: int, log_file: str | None = None) -> tuple[list[dict], int, str]:
        """从指定偏移量开始读取。返回 (entries, new_offset, current_file)。"""
        ...

    # ── 内部 ──────────────────────────────────

    def _acquire_lock(self):
        """fcntl.flock 排他锁。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = Path(str(self.path) + ".lock")
        self._lock_fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
        fcntl.flock(self._lock_fd, fcntl.LOCK_EX)

    def _release_lock(self):
        if self._lock_fd:
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            os.close(self._lock_fd)
            self._lock_fd = None

    def _append(self, line: str):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

    def _all_log_files(self) -> list[Path]:
        """返回所有存在的日志文件（含轮转文件）。"""
        ...
```

**并发安全**：
- `fcntl.flock` 排他锁确保 `hss snapshot` 和 `hss watch` 不会同时写入
- `fsync` 确保写入落盘后才释放锁
- 锁文件独立于日志文件（`.lock`），轮转不影响锁

---

### 2.4 `src/db.py` — SQLite 统计存储

**职责**：Schema 管理、增量同步（从日志 → SQLite）、查询。

#### 2.4.1 Schema（v1.0.1 更新：Schema v3 + platform）

```sql
-- Schema version: 3  (v3: added platform column + multi-source support)

CREATE TABLE IF NOT EXISTS skills (
    name         TEXT,            -- 🔥 v3: 不再 PRIMARY KEY (同源同名冲突)
    platform     TEXT NOT NULL,   -- 🔥 v3: "hermes" | "openclaw" | "legacy"
    source_key   TEXT NOT NULL,   -- 🔥 v3: 源标识（如 "hermes", "openclaw-builtin"）
    category     TEXT NOT NULL,
    source       TEXT NOT NULL,   -- bundled | bundled(modified) | user-created | builtin | installed | workspace
    description  TEXT,
    version      TEXT,
    author       TEXT,
    tags         TEXT,            -- JSON array
    related      TEXT,            -- JSON array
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
    PRIMARY KEY (name, platform, source_key)  -- 🔥 v3: 复合主键
);

CREATE TABLE IF NOT EXISTS daily_stats (
    date        TEXT,
    skill_name  TEXT,
    platform    TEXT NOT NULL DEFAULT 'legacy',  -- 🔥 v3
    source_key  TEXT NOT NULL DEFAULT '',        -- 🔥 v3
    creates     INTEGER DEFAULT 0,
    updates     INTEGER DEFAULT 0,
    deletes     INTEGER DEFAULT 0,
    PRIMARY KEY (date, skill_name, platform, source_key)
);

CREATE TABLE IF NOT EXISTS daily_usage (
    date        TEXT,
    skill_name  TEXT,
    platform    TEXT NOT NULL DEFAULT 'legacy',  -- 🔥 v3
    source_key  TEXT NOT NULL DEFAULT '',        -- 🔥 v3
    uses        INTEGER DEFAULT 0,
    PRIMARY KEY (date, skill_name, platform, source_key)
);

CREATE TABLE IF NOT EXISTS _sync_cursor (
    id          INTEGER PRIMARY KEY DEFAULT 1,
    log_file    TEXT,
    last_offset INTEGER,
    last_ts     TEXT
);

-- 🔥 v3: 新索引
CREATE INDEX IF NOT EXISTS idx_skills_platform ON skills(platform);
CREATE INDEX IF NOT EXISTS idx_skills_source_key ON skills(source_key);
CREATE INDEX IF NOT EXISTS idx_skills_category ON skills(category);
CREATE INDEX IF NOT EXISTS idx_skills_source ON skills(source);
CREATE INDEX IF NOT EXISTS idx_skills_update_count ON skills(update_count DESC);
CREATE INDEX IF NOT EXISTS idx_skills_use_count ON skills(use_count DESC);
CREATE INDEX IF NOT EXISTS idx_daily_date ON daily_stats(date);
CREATE INDEX IF NOT EXISTS idx_daily_usage_date ON daily_usage(date);
```

**Schema 迁移策略**：
- `_sync_cursor` 表不变，日志格式追加平台字段即可
- 现有 `data/stats.db` 为 Schema v2，v1.0.1 升级脚本检测版本号，执行 `ALTER TABLE` 追加列
- 全新安装直接使用 Schema v3

#### 2.4.2 核心 API

```python
class StatsDB:
    """SQLite 统计数据库。"""

    def __init__(self, db_path: str = "data/stats.db"):
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        """获取连接（WAL 模式，启用外键）。"""
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def init_schema(self):
        """建表。幂等。"""
        with self.connect() as c:
            c.executescript(SCHEMA_SQL)

    # ── 增量同步 ───────────────────────────────

    def sync_from_log(self, ops_log: OpsLog) -> dict:
        """
        从日志增量同步到 SQLite。
        返回 {"processed": N, "skipped": M}
        """
        cursor = self._get_cursor()
        entries, new_offset, current_file = ops_log.read_from(
            offset=cursor["last_offset"] or 0,
            log_file=cursor["log_file"]
        )
        if not entries:
            return {"processed": 0, "skipped": 0}

        processed = 0
        with self.connect() as c:
            for entry in entries:
                self._apply_entry(c, entry)
                processed += 1
            self._update_cursor(c, current_file, new_offset, entries[-1]["ts"])

        return {"processed": processed, "skipped": 0}

    def rebuild_from_log(self, ops_log: OpsLog):
        """全量重建：清空数据库，从日志第 0 行重新消费。"""
        ...

    # ── 事件应用 ───────────────────────────────

    def _apply_entry(self, c: sqlite3.Connection, entry: dict):
        """幂等应用单条日志事件。"""
        op = entry["op"]
        skill = entry["skill"]
        ts = entry["ts"]
        date = ts[:10]  # YYYY-MM-DD

        if op == "init" or op == "create":
            c.execute("""
                INSERT OR REPLACE INTO skills
                    (name, category, source, first_seen, last_seen,
                     file_count, total_size, is_active, create_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, 1)
            """, (skill, entry["category"], entry.get("source", ""),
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
            # 🔥 使用事件：更新 use_count + last_used
            c.execute("""
                UPDATE skills SET
                    use_count = use_count + 1,
                    last_used = ?
                WHERE name = ?
            """, (ts, skill))
            # daily_usage 递增
            c.execute("""
                INSERT INTO daily_usage (date, skill_name, uses)
                VALUES (?, ?, 1)
                ON CONFLICT(date, skill_name) DO UPDATE SET uses = uses + 1
            """, (date, skill))
            return  # use 事件不写入 daily_stats（只有变更事件写）

        # 变更事件更新 daily_stats（UPSERT）
        if op != "use":
            field = op if op in ("create", "update", "delete") else "create"
            c.execute(f"""
                INSERT INTO daily_stats (date, skill_name, {field}s)
                VALUES (?, ?, 1)
                ON CONFLICT(date, skill_name) DO UPDATE SET {field}s = {field}s + 1
            """, (date, skill))

    # ── 查询 API ───────────────────────────────

    def global_stats(self) -> dict:
        """返回 {total_skills, total_creates, total_updates, total_deletes, total_uses}。"""
        ...

    def top_skills(self, n: int = 10) -> list[dict]:
        """按 update_count 降序返回 Top N Skill。"""
        ...

    def top_used_skills(self, n: int = 10) -> list[dict]:
        """🔥 按 use_count 降序返回 Top N 常用 Skill。"""
        ...

    def usage_trends(self, days: int = 30) -> list[dict]:
        """🔥 返回每日 uses 时序数据。"""
        ...

    def category_distribution(self) -> list[dict]:
        """返回 {category: count}。"""
        ...

    def trends(self, days: int = 30) -> list[dict]:
        """返回每日 creates/updates/deletes 时序数据。"""
        ...

    def skill_detail(self, name: str) -> dict | None:
        """返回单个 Skill 的统计信息。"""
        ...

    def skill_list(self, category: str = None, source: str = None,
                   sort_by: str = "name") -> list[dict]:
        """返回过滤后的 Skill 列表。"""
        ...

    # ── 内部 ──────────────────────────────────

    def _get_cursor(self) -> dict:
        c = self.connect()
        row = c.execute("SELECT * FROM _sync_cursor WHERE id=1").fetchone()
        if row is None:
            return {"last_offset": 0, "last_ts": None, "log_file": "skill_ops.log"}
        return dict(row)

    def _update_cursor(self, c, log_file, offset, ts):
        c.execute("""
            INSERT OR REPLACE INTO _sync_cursor (id, log_file, last_offset, last_ts)
            VALUES (1, ?, ?, ?)
        """, (log_file, offset, ts))
```

**幂等性保证**：
- `create` 使用 `INSERT OR REPLACE`
- `update` 使用 `UPDATE ... SET count = count + 1`
- `daily_stats` 使用 `ON CONFLICT ... DO UPDATE`
- 重复消费同一条日志不会产生副作用

---

### 2.5 `src/diff.py` — 树级哈希 Diff

```python
import hashlib
from pathlib import Path

def tree_hash(root: Path) -> dict[str, str]:
    """
    递归遍历目录，计算每个文件的 SHA256。
    返回 {相对路径: hex_digest}。
    跳过 .git 目录。
    """
    result = {}
    for f in root.rglob("*"):
        if f.is_file() and ".git" not in f.parts:
            rel = f.relative_to(root)
            result[str(rel)] = hashlib.sha256(f.read_bytes()).hexdigest()
    return result

def diff_trees(source: dict, baseline: dict) -> tuple[set, set, set]:
    """
    返回 (added_keys, modified_keys, deleted_keys)。
    仅比较 content hash，忽略 mtime。
    """
    s_keys = set(source)
    b_keys = set(baseline)

    added = s_keys - b_keys
    deleted = b_keys - s_keys
    modified = {
        k for k in s_keys & b_keys
        if source[k] != baseline[k]
    }
    return added, modified, deleted

def group_by_skill(
    added: set[str], modified: set[str], deleted: set[str]
) -> dict[str, dict]:
    """
    将文件级变更聚合为 skill 级变更。
    返回 {"skill-name": {"action": "create"|"update"|"delete", "files": [...], ...}}
    """
    ...
```

---

### 2.6 `src/snapshot.py` — 快照引擎（v1.0.1：循环多源）

```python
def snapshot(source_key: str | None = None, init: bool = False) -> dict[str, SnapshotResult]:
    """
    执行一次或多次快照。
    - 不指定 source_key：循环所有源
    - 指定 source_key：只对特定源执行

    每个源独立执行 6 步流程：
    1. 扫描该源目录计算哈希
    2. 与该源对应的基线对比（data/skills/<source_key>/）
    3. 写入操作日志（含 platform 和 source_key 字段）
    4. 同步 SQLite
    5. 拷贝文件到 data/skills/<source_key>/
    6. Git commit
    """
    config = load_config()
    results = {}

    if source_key:
        sources = {source_key: config.get_source(source_key)}
    else:
        sources = {k: config.get_source(k) for k in config.get_source_keys()}

    for key, src_cfg in sources.items():
        if not src_cfg:
            continue
        if src_cfg.readonly:
            results[key] = SnapshotResult(skipped=True, reason="readonly")
            continue

        skills_root = Path(src_cfg.skills_root).expanduser()
        baseline_dir = Path(config.data_dir) / "skills" / key
        baseline_dir.mkdir(parents=True, exist_ok=True)

        # 1. 哈希计算
        source_hash = tree_hash(skills_root)
        baseline_hash = tree_hash(baseline_dir) if not init else {}

        # 2. Diff
        added, modified, deleted = diff_trees(source_hash, baseline_hash)
        changes = group_by_skill(added, modified, deleted)

        if not changes:
            results[key] = SnapshotResult(empty=True)
            continue

        # 3. 写入操作日志（带 platform 和 source_key）
        entries = []
        for skill_name, change in changes.items():
            entry = _build_log_entry(skill_name, change,
                                     platform=src_cfg.platform,
                                     source_key=key)
            entries.append(entry)
        ops_log.write_batch(entries)

        # 4. 同步 SQLite
        stats_db.sync_from_log(ops_log)

        # 5. 同步文件到独立镜像目录
        _sync_files(source_root=skills_root,
                    target_root=baseline_dir,
                    added=added, modified=modified, deleted=deleted)

        # 6. Git commit（带源标签）
        message = _build_commit_message(changes, source_key=key, label=src_cfg.label)
        git_commit(message, subdir=f"skills/{key}")

        results[key] = SnapshotResult(changes=changes, entries=len(entries))

    return results
```
```

**`hss watch` 的防抖机制（v1.0.1：多目录监听）**：

```python
# src/watcher.py
import time
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

class DebouncedHandler(FileSystemEventHandler):
    """分通道处理：IN_ACCESS → 使用事件 | IN_MODIFY/IN_CLOSE_WRITE → 变更事件"""
    MODIFY_DEBOUNCE_MS = 500
    ACCESS_DEBOUNCE_MS = 1_000   # 🔥 1 秒防抖：合并同一 I/O 操作的重复事件

    def __init__(self, snapshot_callback, use_callback, platform: str):
        self._snapshot = snapshot_callback
        self._use = use_callback
        self._platform = platform                   # 🔥 区分是哪个平台的事件
        self._modify_timer: threading.Timer | None = None
        self._modify_pending: set = set()
        self._access_timer: threading.Timer | None = None
        self._access_pending: set = set()
        self._access_last: dict[str, float] = {}

    def on_any_event(self, event):
        path = event.src_path
        if not path.endswith("SKILL.md"):
            return

        if event.event_type in ("IN_MODIFY", "IN_CLOSE_WRITE", "IN_CREATE",
                                 "IN_DELETE", "IN_MOVED_FROM", "IN_MOVED_TO"):
            self._modify_pending.add(path)
            if self._modify_timer:
                self._modify_timer.cancel()
            self._modify_timer = threading.Timer(
                self.MODIFY_DEBOUNCE_MS / 1000, self._fire_modify
            )
            self._modify_timer.start()

        elif event.event_type == "IN_ACCESS":
            now = time.time()
            last = self._access_last.get(path, 0)
            if now - last >= self.ACCESS_DEBOUNCE_MS / 1000:
                self._access_last[path] = now
                skill_name = self._extract_skill_name(path)
                # 🔥 带 platform 回调
                self._use(skill_name, self._platform)

    def _fire_modify(self):
        self._snapshot(self._modify_pending, self._platform)
        self._modify_pending.clear()

    @staticmethod
    def _extract_skill_name(skill_path: str) -> str:
        """从路径提取 skill 名称：.../<category>/<name>/SKILL.md → <name>"""
        return Path(skill_path).parent.name


def watch(sources: dict[str, SkillSourceConfig], ops_log: OpsLog):
    """
    为每个启用了 watch_enabled 的源启动独立的 Observer。
    每个 observer 使用自己的 handler，平台标签由 config 注入。
    """
    observers = []
    for source_key, source_cfg in sources.items():
        if not source_cfg.watch_enabled or source_cfg.readonly:
            continue

        def on_use(skill_name: str, platform: str):
            # 从 skills_root 查找 category
            category = _find_category(Path(source_cfg.skills_root), skill_name)
            entry = LogEntry(
                ts=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") +
                   f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z",
                op=OpType.USE,
                skill=skill_name,
                category=category or source_cfg.platform,  # 扁平结构用平台名
                platform=source_cfg.platform,
                use_source="watch"
            )
            ops_log.write(entry)

        def on_change(_paths: set, _platform: str):
            # 对指定源执行 snapshot
            snapshot(source_key=source_key)

        handler = DebouncedHandler(
            snapshot_callback=on_change,
            use_callback=on_use,
            platform=source_cfg.platform,
        )
        observer = Observer()
        observer.schedule(handler, str(Path(source_cfg.skills_root).expanduser()), recursive=True)
        observer.start()
        observers.append((source_key, observer))
        print(f"  👁️  Watching {source_cfg.label}: {source_cfg.skills_root}")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        for src_key, obs in observers:
            obs.stop()
        for src_key, obs in observers:
            obs.join()
```

---

### 2.6b OpenClaw Plugin：hss-skill-tracker（v1.0.1 新增）

**位置**：`plugins/hss-skill-tracker/`

**目的**：通过 OpenClaw 插件 Hook `after_tool_call` 实现精确的 Skill 使用追踪。

#### 插件结构

```
plugins/hss-skill-tracker/
├── SKILL.md                  # 插件描述
├── package.json              # npm 包声明 + openclaw.hooks
├── tsconfig.json             # TypeScript 配置
├── handler.ts                # after_tool_call 实现
└── README.md                 # 安装说明
```

#### 安装方式

```bash
# 链接到 OpenClaw 的 extraDirs
openclaw plugins install -l /path/to/plugins/hss-skill-tracker

# 或启用后手动复制
openclaw plugins install /path/to/plugins/hss-skill-tracker
```

#### 数据流

```
OpenClaw Agent
  │ 调用 defuddle parse (工具)
  ▼
hss-skill-tracker.after_tool_call
  │
  ├─ toolName = "defuddle_parse"
  ├─ resolveToolToSkill("defuddle_parse") → "defuddle"
  ├─ _writeLog({op:"use", skill:"defuddle", platform:"openclaw", use_source:"plugin"})
  │
  ▼
skill_ops.log (JSONL)
  │
  ▼
hss db-sync → stats.db.use_count += 1
```

#### 工具名 → Skill 映射策略

```typescript
// 命名规范推断
function resolveToolToSkill(toolName: string): string | null {
  // 1. 前缀匹配：toolName.startsWith(skillName + "_")
  const parts = toolName.split("_");
  if (parts.length >= 2) return parts[0];

  // 2. 精确匹配：维护已知映射表
  // 3. 后缀匹配：某些工具以 skill 名结尾
  return null;
}
```

错误映射会通过 `use_source="plugin"` 标记，Dashboard 可区分精度。

---

### 2.7 `src/server.py` + `src/api.py` — Web 服务

#### 2.7.1 FastAPI 应用

```python
# src/server.py
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path

app = FastAPI(title="Hermes Skill Stats", version="1.0.0")

# 静态文件
app.mount("/static", StaticFiles(directory="static"), name="static")

# 模板
templates = Jinja2Templates(directory="templates")

# 注入全局变量
@app.middleware("http")
async def inject_config(request, call_next):
    request.state.config = app.state.config
    request.state.db = app.state.db
    request.state.ops_log = app.state.ops_log
    return await call_next(request)

# API 路由
from src.api import router as api_router
app.include_router(api_router, prefix="/api")

# 页面路由
from src.api import pages_router
app.include_router(pages_router)
```

#### 2.7.2 API 路由设计（v1.0.1：+ ?platform= 过滤）

```python
# src/api.py
router = APIRouter()

@router.get("/stats")
def get_stats(request: Request, platform: str | None = None):
    """全局统计摘要。支持 ?platform= 过滤。"""
    db: StatsDB = request.state.db
    return {"ok": True, "data": db.global_stats(platform=platform)}

@router.get("/skills")
def list_skills(
    request: Request,
    platform: str | None = None,
    category: str | None = None,
    source: str | None = None,
    sort_by: str = "name",
    search: str | None = None,
):
    """Skill 列表。支持 ?platform= 过滤。"""
    db: StatsDB = request.state.db
    skills = db.skill_list(platform=platform, category=category,
                           source=source, sort_by=sort_by)
    if search:
        skills = [s for s in skills
                  if search.lower() in s["name"].lower()
                  or search.lower() in s.get("description", "").lower()]
    return {"ok": True, "data": skills}

@router.get("/skills/{name}")
def skill_detail(request: Request, name: str, platform: str | None = None):
    """Skill 详情（统计 + 文件列表 + 文档内容）。"""
    db: StatsDB = request.state.db
    config = request.state.config
    stat = db.skill_detail(name, platform=platform)
    if not stat:
        raise HTTPException(404, f"Skill '{name}' not found")

    # 多源中查找文件路径
    skills_root = _find_skill_root(config, name, platform=platform)
    if skills_root:
        skill_path = _find_skill_path(skills_root, name)
        if skill_path:
            frontmatter, body = parse_skill_md(skill_path / "SKILL.md")
            html_content = markdown_to_html(body)
            files = list_files(skill_path)
        else:
            frontmatter, html_content, files = {}, "", []

    return {
        "ok": True,
        "data": {
            "stat": stat,
            "html_content": html_content,
            "files": files,
            "frontmatter": frontmatter,
            "platform": platform or "all",
        }
    }

@router.get("/trends")
def trends(request: Request, days: int = 30, interval: int = 0,
           platform: str | None = None):
    """变更趋势。支持 ?platform= 过滤。"""
    if interval > 0 and interval < 1440:
        ops_log: OpsLog = request.state.ops_log
        return {"ok": True, "data": _bucket_from_log(ops_log, days, interval)}
    db: StatsDB = request.state.db
    return {"ok": True, "data": db.trends(days, platform=platform)}

@router.get("/usage")
def usage_trends(request: Request, days: int = 30, interval: int = 0,
                 platform: str | None = None):
    """使用趋势。支持 ?platform= 过滤。"""
    if interval > 0 and interval < 1440:
        ops_log: OpsLog = request.state.ops_log
        return {"ok": True, "data": _bucket_from_log(ops_log, days, interval, use_only=True)}
    db: StatsDB = request.state.db
    return {"ok": True, "data": db.usage_trends(days, platform=platform)}

@router.get("/top-uses")
def top_uses(request: Request, n: int = 10, platform: str | None = None):
    """常用 Skills Top N。支持 ?platform= 过滤。"""
    db: StatsDB = request.state.db
    return {"ok": True, "data": db.top_used_skills(n, platform=platform)}

@router.get("/events")
def events(request: Request, since: str | None = None, limit: int = 20,
           platform: str | None = None):
    """最近的操作事件。支持 ?platform= 过滤（日志 grep）。"""
    ops_log: OpsLog = request.state.ops_log
    entries = ops_log.tail(limit, since)
    if platform:
        entries = [e for e in entries if e.get("platform") == platform]
    return {"ok": True, "data": entries}

@router.get("/platforms")
def list_platforms(request: Request):
    """🔥 v1.0.1: 返回可用的平台列表（前端的 platform selector 数据源）。"""
    return {
        "ok": True,
        "data": [
            {"key": "", "label": "All Platforms"},
            {"key": "hermes", "label": "Hermes Agent"},
            {"key": "openclaw", "label": "OpenClaw"},
        ]
    }

@router.get("/config")
def get_config(request: Request):
    """当前配置（前端用轮询间隔等）。"""
    cfg = request.state.config
    return {
        "ok": True,
        "data": {
            "polling_interval": cfg.polling.interval_seconds,
            "auto_refresh": cfg.polling.dashboard_auto_refresh,
            "platforms": [p for p in cfg.active_platforms],  # 🔥 v1.0.1
        }
    }
```

#### 2.7.2b 日志分桶辅助函数

```python
def _bucket_from_log(ops_log: OpsLog, days: int, interval_min: int,
                     use_only: bool = False) -> list[dict]:
    """从日志文件直接读取指定时间范围内的条目，按 interval_min 分钟分桶聚合。

    当 interval_min > 0 时，跳过 SQLite 直接从 skill_ops.log（含轮转文件）扫描。
    返回: [{"label": "15:00", "creates": 1, "updates": 0, "uses": 0}, ...]
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    interval_s = interval_min * 60
    buckets: dict[int, dict] = defaultdict(
        lambda: {"creates": 0, "updates": 0, "deletes": 0, "uses": 0})

    for f in ops_log._all_log_files():
        for line in open(f):
            e = json.loads(line)
            if e["ts"] < cutoff_str: continue
            epoch = int(datetime.fromisoformat(e["ts"].replace("Z","+00:00")).timestamp())
            key = (epoch // interval_s) * interval_s
            if e["op"] in ("create","init"): buckets[key]["creates"] += 1
            elif e["op"] == "update": buckets[key]["updates"] += 1
            elif e["op"] == "delete": buckets[key]["deletes"] += 1
            elif e["op"] == "use": buckets[key]["uses"] += 1

    return [{"label": format_label(ts, interval_min), **v}
            for ts, v in sorted(buckets.items())]
```

**何时选择分桶 vs SQLite**：

| `interval` 参数 | 数据源 | 粒度 | 适用 |
|----------------|--------|------|------|
| `0`（默认） | SQLite `daily_stats` / `daily_usage` | 按天 | 日常趋势查看 |
| `30` | `skill_ops.log` 直接扫描 | 30 分钟 | 当天实时监控 |
| `60` | `skill_ops.log` 直接扫描 | 1 小时 | 当天粗粒度 |

#### 2.7.3 启动流程

```python
def serve(host: str, port: int):
    """hss serve 入口。"""
    config = load_config()
    config.server.host = host or config.server.host
    config.server.port = port or config.server.port

    ops_log = OpsLog(config.log)
    stats_db = StatsDB("data/stats.db")
    stats_db.init_schema()

    # 启动时同步一次
    result = stats_db.sync_from_log(ops_log)
    if result["processed"] > 0:
        print(f"  ↳ Synced {result['processed']} new events to SQLite")

    # 注入到 app state
    app.state.config = config
    app.state.db = stats_db
    app.state.ops_log = ops_log

    import uvicorn
    print(f"🚀 hss dashboard at http://{config.server.host}:{config.server.port}")
    uvicorn.run(app, host=config.server.host, port=config.server.port)
```

---

## 3. 前端设计

### 3.1 技术栈

| 层 | 技术 | 理由 |
|----|------|------|
| HTML | Jinja2 模板 + HTML5 | 服务端渲染，SEO 不相关但开发简单 |
| CSS | 纯 CSS3 + CSS 变量 | 暗色主题通过变量切换，零构建 |
| JS | 原生 JS (ES2020+) | 无框架依赖，fetch + DOM 操作 |
| 图表 | Chart.js v4 (CDN) | 轻量，API 简洁 |
| 高亮 | highlight.js (CDN) | 服务端渲染代码块，前端着色 |
| 字体 | Google Fonts (CDN) | Inter + JetBrains Mono |

### 3.2 实时刷新机制

```javascript
// static/app.js (或内联 script)

const POLLING_INTERVAL = {{ config.polling.interval_seconds }} * 1000;
let refreshTimer = null;
let countdownTimer = null;

// 页面加载时获取配置
async function initPolling() {
    const resp = await fetch('/api/config');
    const { data } = await resp.json();

    if (data.auto_refresh) {
        startAutoRefresh(data.polling_interval * 1000);
    }
}

function startAutoRefresh(interval) {
    let remaining = interval;

    refreshTimer = setInterval(async () => {
        await refreshDashboard();
        remaining = interval;
    }, interval);

    // 倒计时显示
    countdownTimer = setInterval(() => {
        remaining -= 1000;
        updateCountdownDisplay(remaining);
    }, 1000);
}

async function refreshDashboard() {
    try {
        const resp = await fetch('/api/stats');
        const { data } = await resp.json();

        // 平滑更新卡片数字（animateNumber）
        animateNumber('stat-skills', data.total_skills);
        animateNumber('stat-creates', data.total_creates);
        animateNumber('stat-updates', data.total_updates);
        animateNumber('stat-deletes', data.total_deletes);

        // 更新图表数据（不重建 canvas）
        trendsChart.data.datasets[0].data = data.trends.creates;
        trendsChart.data.datasets[1].data = data.trends.updates;
        trendsChart.data.datasets[2].data = data.trends.deletes;
        trendsChart.update('none');  // 无动画过渡

        // 更新最近事件
        const eventsResp = await fetch('/api/events?limit=20');
        const eventsData = await eventsResp.json();
        updateEventList(eventsData.data);

        document.getElementById('last-refresh').textContent =
            new Date().toLocaleTimeString();

    } catch (e) {
        console.error('Refresh failed:', e);
    }
}

// 手动刷新按钮
document.getElementById('btn-refresh').addEventListener('click', refreshDashboard);
```

### 3.3 CSS 变量体系

```css
/* static/app.css */
:root {
    /* 背景 */
    --bg-primary:    #0a0e17;
    --bg-card:       #111827;
    --bg-card-hover: #1a2332;
    --border-color:  #1e2d3d;

    /* 文字 */
    --text-primary:  #e2e8f0;
    --text-secondary:#94a3b8;
    --text-muted:    #64748b;

    /* 品牌色 */
    --accent:        #06b6d4;
    --accent-dark:   #0891b2;
    --amber:         #f59e0b;
    --green:         #10b981;
    --red:           #ef4444;

    /* 间距 */
    --gap-sm:        8px;
    --gap-md:        16px;
    --gap-lg:        24px;

    /* 圆角 */
    --radius-sm:     4px;
    --radius-md:     8px;

    /* 字体 */
    --font-sans:     'Inter', system-ui, -apple-system, sans-serif;
    --font-mono:     'JetBrains Mono', 'Consolas', monospace;

    /* 阴影 */
    --shadow-glow:   0 0 20px rgba(6, 182, 212, 0.08);
    --shadow-card:   0 2px 8px rgba(0, 0, 0, 0.3);
}

* { box-sizing: border-box; margin: 0; padding: 0; }

body {
    font-family: var(--font-sans);
    font-size: 14px;
    line-height: 1.6;
    color: var(--text-primary);
    background: var(--bg-primary);
    min-height: 100vh;
}
```

### 3.4 关键组件样式

```css
/* 卡片 */
.card {
    background: var(--bg-card);
    border: 1px solid rgba(6, 182, 212, 0.08);
    border-radius: var(--radius-md);
    padding: 20px;
    box-shadow: var(--shadow-card);
    transition: border-color 0.2s;
}
.card:hover {
    border-color: rgba(6, 182, 212, 0.15);
}

/* 统计卡片 */
.stat-card {
    text-align: center;
    padding: 24px;
}
.stat-card .number {
    font-size: 36px;
    font-weight: 700;
    font-family: var(--font-mono);
    color: var(--accent);
}
.stat-card .label {
    font-size: 13px;
    color: var(--text-secondary);
    margin-top: 4px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}

/* 标签 */
.tag {
    display: inline-block;
    padding: 2px 10px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 500;
    background: rgba(6, 182, 212, 0.1);
    color: var(--accent);
}

/* 时间线 */
.timeline {
    position: relative;
    padding-left: 24px;
}
.timeline::before {
    content: '';
    position: absolute;
    left: 7px;
    top: 0;
    bottom: 0;
    width: 1px;
    background: var(--border-color);
}
.timeline-item {
    position: relative;
    padding-bottom: 20px;
}
.timeline-item::before {
    content: '';
    position: absolute;
    left: -20px;
    top: 5px;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--accent);
}
.timeline-item:first-child::before {
    box-shadow: 0 0 8px var(--accent);
}

/* 导航栏 */
.navbar {
    position: sticky;
    top: 0;
    z-index: 100;
    height: 56px;
    background: rgba(10, 14, 23, 0.85);
    backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--border-color);
    display: flex;
    align-items: center;
    padding: 0 24px;
}

/* 代码块 — 由 highlight.js 主题 atom-one-dark 控制 */
```

---

## 4. 配置文件规范

### `config.yaml`（项目默认，v1.0.1）

```yaml
# Hermes Skill Stats — 配置文件
# 用户可通过 ~/.hermes/hss_config.yaml 覆盖

# 操作日志配置
log:
  path: "~/.hermes/logs/skill_ops.log"
  max_size_mb: 10        # 单文件最大 10MB
  max_files: 5           # 保留 5 个轮转文件
  retention_days: 90     # 日志保留 90 天（0=永久）

# UI 轮询配置
polling:
  interval_seconds: 30            # Dashboard 自动刷新间隔
  dashboard_auto_refresh: true    # 是否默认开启

# Web 服务配置
server:
  host: "127.0.0.1"
  port: 8742

# ── 多源配置（v1.0.1） ─────────────────────────────
# 未配置 sources 时回退到 skills_root 单源模式
sources:
  hermes:
    label: "Hermes Agent"
    skills_root: "~/.hermes/skills"
    category_provider: filesystem
    manifest: .bundled_manifest
    platform: hermes
    compact: false
    watch_enabled: true

  openclaw-builtin:
    label: "OpenClaw Built-in"
    skills_root: "~/.npm-global/lib/node_modules/openclaw/skills"
    category_provider: fixed
    manifest: null
    platform: openclaw
    compact: true
    watch_enabled: false
    readonly: true

  openclaw-installed:
    label: "OpenClaw Installed"
    skills_root: "~/.openclaw/skills"
    category_provider: fixed
    manifest: _meta.json
    platform: openclaw
    compact: true
    watch_enabled: true

  openclaw-workspace:
    label: "OpenClaw Workspace"
    skills_root: "~/.openclaw/workspace/skills"
    category_provider: fixed
    manifest: null
    platform: openclaw
    compact: true
    resolve_symlinks: true
    watch_enabled: true

data_dir: "data"                  # 项目数据目录（相对路径）
```

---

## 5. CLI 命令一览（v1.0.1：+ --platform 参数）

| 命令 | 说明 |
|------|------|
| `hss snapshot --init [--source KEY]` | 🔥 初始基线：指定源或全部 |
| `hss snapshot [--source KEY]` | 🔥 增量快照：指定源或全部 |
| `hss watch` | 实时监听所有启用了 watch 的源 |
| `hss db-sync` | 手动将日志增量同步到 SQLite |
| `hss db-rebuild` | 从日志全量重建 SQLite |
| `hss stats [--top N] [--top-uses N] [--platform P] [--category X]` | 🔥 统计概览，支持平台筛选 |
| `hss info <skill-name> [--platform P]` | 🔥 Skill 详情，指定平台 |
| `hss list [--platform P] [--category X] [--source X] [--sort-by X]` | 🔥 Skill 列表，支持平台筛选 |
| `hss log [--tail N] [--since Y] [--platform P]` | 🔥 查看操作日志，支持平台筛选 |
| `hss log --cleanup` | 清理过期日志（按 retention_days） |
| `hss track-use <name> [--platform P]` | 🔥 手动记录使用，指定平台 |
| `hss serve [--port P] [--host H]` | 启动 Web Dashboard |
| `hss config` | 显示当前生效配置 |
| `hss config --path` | 显示配置文件路径 |

---

## 6. 关键时序

### 6.1 Skill 被修改时的完整数据流

```
1. Hermes Agent 调用 skill_manage(action='patch', ...)
       │ 修改 /home/hw/.hermes/skills/creative/humanizer/SKILL.md
       │
2. hss watch (inotify) 检测到文件变更
       │ 500ms 防抖
       │
3. hss snapshot 执行
       ├── tree_hash(~/.hermes/skills/) vs tree_hash(data/skills/)
       │   → detected: modified: ["creative/humanizer/SKILL.md"]
       │
       ├── group_by_skill() → {"humanizer": {"action": "update", ...}}
       │
       ├── ops_log.write(LogEntry(op="update", skill="humanizer", ...))
       │   → skill_ops.log 新增一行 JSON
       │
       ├── stats_db.sync_from_log()
       │   → skills 表: humanizer.update_count += 1, last_seen = now
       │   → daily_stats 表: {date, "humanizer", updates+=1}
       │
       ├── 拷贝文件: data/skills/creative/humanizer/SKILL.md
       │
       └── git commit: "🔄 Updated: humanizer (1 file)"
       │
4. Dashboard 下一次轮询 (30s 后)
       ├── GET /api/stats → SQLite → total_updates += 1
       ├── GET /api/events?since=... → log tail → 新事件
       │
       └── UI 更新: 卡片数字 + 1, Top 排名刷新, 事件列表新增一条
```

### 6.2 首次安装时序

```
用户: pip install hermes-skill-stats
用户: cd ~/workspace/hermes-skill-stats
用户: hss snapshot --init

  → 扫描 ~/.hermes/skills/ (88 skills, ~800 文件)
  → 写入 88 条 LogEntry(op="init") 到 skill_ops.log
  → stats_db.init_schema()
  → stats_db.rebuild_from_log()  → SQLite 填充 88 条
  → 拷贝 800 文件到 data/skills/
  → git init && git commit "📸 Initial baseline: 88 skills"
  → 输出: ✅ Ready. Run 'hss serve' to start dashboard.
```

---

## 7. 错误处理矩阵

| 错误 | 处理 |
|------|------|
| `~/.hermes/skills/` 不存在 | 退出 + 提示 "Skills directory not found" |
| 日志文件无法写入 | 退出 + 提示权限问题 |
| 日志轮转失败 | 警告 + 继续写入当前文件 |
| SQLite 锁冲突 (WAL) | SQLite 自动重试 (busy_timeout=5000) |
| Git 不可用 | 跳过 commit，警告但不中断 snapshot |
| 端口被占用 | 退出 + 提示 "Port 8742 in use" |
| SKILL.md 无 frontmatter | 降级显示，不报错 |
| YAML 解析失败 | 降级为 `{"_parse_error": true}` |
| Chart.js CDN 不可达 | 图表区域显示 "⚠ Charts unavailable"，文字数据仍可见 |
| 连续 3 次 API 轮询失败 | 显示黄色警告横幅 "⚠ Connection lost — retrying..." |

---

## 8. 里程碑与模块依赖

### v1.0.0（已完成）

```
M2: log.py ──┬──▶ M3: snapshot.py + diff.py
M2: config.py┘         │
                        ▼
M2: db.py ────────▶ M4: stats.py + info.py + cli.py
                           │
                           ▼
                    M5: server.py + api.py
                           │
                           ▼
                    M6: templates/ + static/ + watcher.py → v1.0.0
```

### v1.0.1（计划中）

```
M8: config.py (多源) ──┬──▶ M9: snapshot.py (多源循环)
                        │       │
                        ├──▶ M9: watcher.py (多目录)
                        │       │
                        ├──▶ M9: diff.py (symlink 解析)
                        │
M8: db.py (Schema v3) ─┤──▶ M11: stats.py + info.py (platform 过滤)
                        │       │
                        │       ├──▶ M11: cli.py (--platform)
                        │       ├──▶ M11: api.py ?platform=
                        │       └──▶ M11: templates/ (平台切换器)
                        │
                        └──▶ M10: plugins/hss-skill-tracker/ (OpenClaw Hook)
                                │
                                └──▶ 通过 skill_ops.log 写回统一日志
```

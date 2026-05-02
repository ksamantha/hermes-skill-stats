"""操作日志系统 — JSONL 格式的 Skill 事件记录。

日志格式：每行一条独立 JSON，字段定义见 REQUIREMENTS.md §F12。
核心类型：OpType（6 种操作类型）+ LogEntry（不可变事件记录）。
"""

from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
import json


class OpType(str, Enum):
    """操作类型枚举。值是 JSON 中存储的小写字符串。"""
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    RENAME = "rename"
    INIT   = "init"
    USE    = "use"    # 🔥 使用事件（SKILL.md 被读取，非文件变更）


@dataclass(frozen=True, slots=True)
class LogEntry:
    """一条不可变的操作日志条目。

    不同 op 类型对应不同的可选字段：
      create / init: source, files, size_bytes
      update:         changed_files, diff_bytes
      delete:         无额外字段
      rename:         old_name
      use:            use_source ("watch" | "manual")
    """

    ts: str           # ISO8601 with milliseconds, e.g. "2026-05-02T14:30:00.123Z"
    op: OpType
    skill: str
    category: str

    # create / init
    source: str | None = None
    files: int | None = None
    size_bytes: int | None = None

    # update
    changed_files: list[str] | None = None
    diff_bytes: int | None = None

    # rename
    old_name: str | None = None

    # use
    use_source: str | None = None  # "watch" | "manual"

    def to_json(self) -> str:
        """序列化为单行 JSON。None 值不出现在输出中。"""
        d: dict[str, object] = {
            "ts": self.ts,
            "op": self.op.value,    # 输出小写字符串
            "skill": self.skill,
            "category": self.category,
        }
        for field_name in ["source", "files", "size_bytes", "changed_files",
                           "diff_bytes", "old_name", "use_source"]:
            value = getattr(self, field_name)
            if value is not None:
                d[field_name] = value
        return json.dumps(d, ensure_ascii=False)


# ──────────────────────────────────────────────────
#  OpsLog — JSONL 日志文件管理
# ──────────────────────────────────────────────────

import fcntl
import os
from pathlib import Path


class OpsLog:
    """JSONL 操作日志。线程/进程安全（fcntl.flock 排他锁）。

    使用方式：
      log = OpsLog(config.log)
      log.write(entry)         # 单条写入
      log.write_batch(entries) # 批量写入
    """

    def __init__(self, path: str, max_size_mb: int = 10, max_files: int = 5,
                 retention_days: int = 90):
        self.path = Path(path)
        self.max_size = max_size_mb * 1024 * 1024
        self.max_files = max_files
        self.retention_days = retention_days
        self._lock_fd: int | None = None

    # ── 写入 API ───────────────────────────────

    def write(self, entry: LogEntry) -> None:
        """追加一条日志。自动检查轮转。"""
        self._acquire_lock()
        try:
            self._rotate_if_needed()
            self._append(entry.to_json() + "\n")
        finally:
            self._release_lock()

    def write_batch(self, entries: list[LogEntry]) -> None:
        """批量写入（初始基线时使用）。单次加锁，逐条 fsync。"""
        if not entries:
            return
        self._acquire_lock()
        try:
            for e in entries:
                self._rotate_if_needed()
                self._append(e.to_json() + "\n")
        finally:
            self._release_lock()

    # ── 轮转 API（骨架，T2.5 实现）──────────────

    def _rotate_if_needed(self) -> None:
        """size-based rotation。当前文件超过 max_size 时触发。"""
        if self.path.exists() and self.path.stat().st_size >= self.max_size:
            self._rotate()

    def _rotate(self) -> None:
        """占位——T2.5 实现。"""
        pass

    # ── 内部 ────────────────────────────────────

    def _acquire_lock(self) -> None:
        """fcntl.flock 排他锁。锁文件独立于日志文件。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = Path(str(self.path) + ".lock")
        self._lock_fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
        fcntl.flock(self._lock_fd, fcntl.LOCK_EX)

    def _release_lock(self) -> None:
        """释放锁并关闭锁文件描述符。"""
        if self._lock_fd is not None:
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            os.close(self._lock_fd)
            self._lock_fd = None

    def _append(self, line: str) -> None:
        """写入一行并 fsync 到磁盘。"""
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

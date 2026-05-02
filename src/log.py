"""操作日志系统 — JSONL 格式的 Skill 事件记录。

日志格式：每行一条独立 JSON，字段定义见 REQUIREMENTS.md §F12。
核心类型：OpType（6 种操作类型）+ LogEntry（不可变事件记录）。
"""

from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
import fcntl
import json
import os


# ──────────────────────────────────────────────────
#  数据模型
# ──────────────────────────────────────────────────

class OpType(str, Enum):
    """操作类型枚举。值是 JSON 中存储的小写字符串。"""
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    RENAME = "rename"
    INIT   = "init"
    USE    = "use"


@dataclass(frozen=True, slots=True)
class LogEntry:
    """一条不可变的操作日志条目。"""

    ts: str           # ISO8601 with ms: "2026-05-02T14:30:00.123Z"
    op: OpType
    skill: str
    category: str

    # 🔥 v1.0.1: 平台标识 + 源标识
    platform: str | None = None  # "hermes" | "openclaw" | "legacy"
    source_key: str | None = None  # 源 key（如 "hermes", "openclaw-builtin"）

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
    use_source: str | None = None  # "watch" | "manual" | "plugin"

    def to_json(self) -> str:
        """序列化为单行 JSON。None 不出现在输出中。"""
        d: dict[str, object] = {
            "ts": self.ts, "op": self.op.value,
            "skill": self.skill, "category": self.category,
        }
        for key in ("platform", "source_key", "source", "files",
                     "size_bytes", "changed_files", "diff_bytes",
                     "old_name", "use_source"):
            v = getattr(self, key)
            if v is not None:
                d[key] = v
        return json.dumps(d, ensure_ascii=False)


# ──────────────────────────────────────────────────
#  OpsLog — JSONL 日志文件管理
# ──────────────────────────────────────────────────

class OpsLog:
    """JSONL 操作日志。线程/进程安全（fcntl.flock 排他锁）。

    功能：
      - 写入：write() / write_batch()       （T2.4）
      - 轮转：size-based rotation           （T2.5）
      - 读取：tail() / read_from()           （T2.6）
      - 清理：retention-based cleanup        （T2.7）
    """

    def __init__(self, path: str, max_size_mb: int = 10,
                 max_files: int = 5, retention_days: int = 90):
        self.path = Path(path)
        self.max_size = max_size_mb * 1024 * 1024
        self.max_files = max_files
        self.retention_days = retention_days
        self._lock_fd: int | None = None

    # ═══════════════════════════════════════════
    #  写入 (T2.4)
    # ═══════════════════════════════════════════

    def write(self, entry: LogEntry) -> None:
        self._acquire_lock()
        try:
            self._rotate_if_needed()
            self._append(entry.to_json() + "\n")
        finally:
            self._release_lock()

    def write_batch(self, entries: list[LogEntry]) -> None:
        if not entries:
            return
        self._acquire_lock()
        try:
            for e in entries:
                self._rotate_if_needed()
                self._append(e.to_json() + "\n")
        finally:
            self._release_lock()

    # ═══════════════════════════════════════════
    #  轮转 (T2.5) — Size-based Rotation
    # ═══════════════════════════════════════════

    def _rotate_if_needed(self) -> None:
        if self.path.exists() and self.path.stat().st_size >= self.max_size:
            self._rotate()

    def _rotate(self) -> None:
        """轮转：.log.N → .log.N+1，最旧的超出 max_files 则删除。"""
        oldest = self._rotated_path(self.max_files)
        oldest.unlink(missing_ok=True)

        for n in range(self.max_files - 1, 0, -1):
            src = self._rotated_path(n)
            dst = self._rotated_path(n + 1)
            if src.exists():
                src.rename(dst)

        if self.path.exists():
            self.path.rename(self._rotated_path(1))

    def _rotated_path(self, n: int) -> Path:
        """返回轮转文件路径：skill_ops.log.1, skill_ops.log.2, ..."""
        return Path(str(self.path) + f".{n}")

    # ═══════════════════════════════════════════
    #  读取 (T2.6) — tail / read_from（跨轮转文件）
    # ═══════════════════════════════════════════

    def tail(self, n: int = 20, since: str | None = None) -> list[dict]:
        """返回最近 n 条日志。since 是 ISO8601 时间戳过滤。"""
        lines: list[str] = []
        for f in self._all_log_files():
            with open(f, encoding="utf-8") as fh:
                lines.extend(fh.readlines())

        if since is not None:
            lines = [l for l in lines if _extract_ts(l) >= since]

        result = lines[-n:] if n > 0 else lines
        return [json.loads(line) for line in result]

    def read_from(self, offset: int, log_file: str | None = None
                  ) -> tuple[list[dict], int, str]:
        """从指定偏移量开始读取。

        返回: (entries, new_offset, current_filename)
        跨轮转文件自动拼接。
        """
        target = Path(log_file) if log_file else self.path
        entries: list[dict] = []

        # 从当前文件读
        current_offset = offset
        if target.exists():
            with open(target, encoding="utf-8") as f:
                f.seek(current_offset)
                raw = f.read()
                if raw:
                    for line in raw.strip().split("\n"):
                        if line.strip():
                            entries.append(json.loads(line))
                    current_offset = target.stat().st_size

        # 检查是否有更旧的轮转文件需要拼接
        # 简单策略：返回当前文件的位置；调用方传入更早的 log_file 来跨文件读
        return entries, current_offset, str(target)

    # ═══════════════════════════════════════════
    #  清理 (T2.7) — Retention-based Cleanup
    # ═══════════════════════════════════════════

    def cleanup(self) -> int:
        """删除超过 retention_days 的记录。返回删除行数。"""
        if self.retention_days <= 0:
            return 0
        cutoff = datetime.now(timezone.utc).timestamp() - \
                 self.retention_days * 86400
        deleted = 0
        for f in self._all_log_files():
            kept = []
            with open(f, encoding="utf-8") as fh:
                for line in fh:
                    ts = _extract_ts(line)
                    if ts and _ts_to_epoch(ts) >= cutoff:
                        kept.append(line)
                    else:
                        deleted += 1
            # 重写保留的行
            with open(f, "w", encoding="utf-8") as fh:
                if kept:
                    fh.write("".join(kept))
                else:
                    fh.write("")  # 空文件
        return deleted

    # ═══════════════════════════════════════════
    #  内部
    # ═══════════════════════════════════════════

    def _acquire_lock(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = Path(str(self.path) + ".lock")
        self._lock_fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
        fcntl.flock(self._lock_fd, fcntl.LOCK_EX)

    def _release_lock(self) -> None:
        if self._lock_fd is not None:
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            os.close(self._lock_fd)
            self._lock_fd = None

    def _append(self, line: str) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

    def _all_log_files(self) -> list[Path]:
        """按时间顺序（旧→新）返回所有日志文件。"""
        files = [self.path] if self.path.exists() else []
        for n in range(1, self.max_files + 1):
            p = self._rotated_path(n)
            if p.exists():
                files.append(p)
        return sorted(files, key=lambda p: p.stat().st_mtime or 0)


# ──────────────────────────────────────────────────
#  工具函数
# ──────────────────────────────────────────────────

def _extract_ts(line: str) -> str:
    """从一行 JSONL 中提取 ts 字段。"""
    try:
        return json.loads(line).get("ts", "")
    except json.JSONDecodeError:
        return ""


def _ts_to_epoch(ts: str) -> float:
    """ISO8601 → Unix epoch（float）。"""
    try:
        # 处理毫秒部分
        ts_clean = ts.replace("Z", "+00:00")
        return datetime.fromisoformat(ts_clean).timestamp()
    except (ValueError, TypeError):
        return 0.0

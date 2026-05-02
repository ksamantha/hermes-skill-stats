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

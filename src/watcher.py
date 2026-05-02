"""实时监听 — 双通道 watchdog 监听 Skills 目录变更。

通道 A: IN_MODIFY / IN_CLOSE_WRITE → 防抖 500ms → 自动 snapshot
通道 B: IN_ACCESS               → 防抖 1s   → 写入 use 日志
"""

from __future__ import annotations
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from src.log import LogEntry, OpType, OpsLog
from src.diff import _find_category


class DebouncedHandler(FileSystemEventHandler):
    """双通道: IN_ACCESS → use 事件 | 其他文件事件 → snapshot。"""

    MODIFY_DEBOUNCE_S = 0.5    # 修改类事件防抖 500ms
    ACCESS_DEBOUNCE_S  = 1.0   # 读取类事件防抖 1s (仅去 I/O 噪音)

    def __init__(self, snapshot_cb, use_cb):
        super().__init__()
        self._snapshot = snapshot_cb
        self._use = use_cb
        self._modify_timer: threading.Timer | None = None
        self._modify_pending: set = set()
        self._access_last: dict[str, float] = {}  # path → last logged epoch

    def on_any_event(self, event):
        path = event.src_path
        if not path.endswith("SKILL.md"):
            return

        etype = event.event_type

        if etype in ("modified", "created", "deleted", "moved", "closed"):
            # 修改类事件 → 防抖后调 snapshot
            self._modify_pending.add(path)
            if self._modify_timer:
                self._modify_timer.cancel()
            self._modify_timer = threading.Timer(
                self.MODIFY_DEBOUNCE_S, self._fire_modify,
            )
            self._modify_timer.start()

        elif etype == "opened":
            # 读取事件 → 1 秒防抖去 I/O 噪音，不做语义去重
            now = time.time()
            last = self._access_last.get(path, 0)
            if now - last >= self.ACCESS_DEBOUNCE_S:
                self._access_last[path] = now
            else:
                return  # 合并噪音
            skill_name = Path(path).parent.name
            self._use(skill_name)

    def _fire_modify(self):
        self._snapshot(self._modify_pending)
        self._modify_pending.clear()


def watch(skills_root: str, ops_log: OpsLog) -> None:
    """启动实时文件监听。

    - 修改/创建/删除 SKILL.md → 自动执行 snapshot(init=False)
    - 读取 SKILL.md          → 自动写入 op=use 日志
    """
    src = Path(skills_root)
    if not src.exists():
        print(f"❌ Skills directory not found: {skills_root}")
        sys.exit(1)

    print(f"🔍 Watching {src} for changes...")
    print(f"   IN_MODIFY → auto snapshot")
    print(f"   IN_ACCESS → auto use logging")
    print(f"   Press Ctrl+C to stop\n")

    from src.snapshot import snapshot
    from src.db import StatsDB

    # 初始化 SQLite
    data_dir = Path("data")
    stats_db = StatsDB(str(data_dir / "stats.db"))
    stats_db.init_schema()

    # 同步一次最新状态
    snapshot(str(src), str(data_dir), ops_log=ops_log, stats_db=stats_db,
             init=False)

    def on_change(paths):
        print(f"  🔔 Detected change in {len(paths)} file(s) → snapshot")
        result = snapshot(str(src), str(data_dir),
                          ops_log=ops_log, stats_db=stats_db, init=False)
        if result.get("empty"):
            print("     (no changes)")
        else:
            for skill, info in result.get("changes", {}).items():
                print(f"     {info['action']} {skill}")

    def on_use(skill_name: str):
        cat = _find_category(src, skill_name)
        now = _now_iso()
        entry = LogEntry(
            ts=now, op=OpType.USE, skill=skill_name,
            category=cat, use_source="watch",
        )
        ops_log.write(entry)
        stats_db.sync_from_log(ops_log)
        print(f"  🐝 use: {skill_name} ({cat})")

    handler = DebouncedHandler(on_change, on_use)
    observer = Observer()
    observer.schedule(handler, str(src), recursive=True)
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
        observer.join()
        print("\n⏹ Watch stopped.")


def _now_iso() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"

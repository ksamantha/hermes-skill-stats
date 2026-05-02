"""实时监听 — 多目录 watchdog 监听。

v1.0.1: 支持多个源同时监听，每个源独立 Observer。
"""

from __future__ import annotations
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from src.log import LogEntry, OpType, OpsLog
from src.diff import _find_category
from src.config import AppConfig, SkillSourceConfig


class DebouncedHandler(FileSystemEventHandler):
    """双通道: IN_ACCESS → use 事件 | 其他文件事件 → snapshot。"""

    MODIFY_DEBOUNCE_S = 0.5
    ACCESS_DEBOUNCE_S = 1.0

    def __init__(
        self,
        snapshot_cb: Callable,
        use_cb: Callable[[str, str, str], None],
        platform: str,
        source_key: str,
    ):
        super().__init__()
        self._snapshot = snapshot_cb
        self._use = use_cb
        self._platform = platform
        self._source_key = source_key
        self._modify_timer: threading.Timer | None = None
        self._modify_pending: set = set()
        self._access_last: dict[str, float] = {}

    def on_any_event(self, event):
        path = event.src_path
        if not path.endswith("SKILL.md"):
            return

        etype = event.event_type

        if etype in ("modified", "created", "deleted", "moved", "closed"):
            self._modify_pending.add(path)
            if self._modify_timer:
                self._modify_timer.cancel()
            self._modify_timer = threading.Timer(
                self.MODIFY_DEBOUNCE_S, self._fire_modify,
            )
            self._modify_timer.start()

        elif etype == "opened":
            now = time.time()
            last = self._access_last.get(path, 0)
            if now - last >= self.ACCESS_DEBOUNCE_S:
                self._access_last[path] = now
            else:
                return
            skill_name = Path(path).parent.name
            self._use(skill_name, self._platform, self._source_key)

    def _fire_modify(self):
        self._snapshot(self._modify_pending, self._source_key)
        self._modify_pending.clear()


def watch(
    config: AppConfig,
    ops_log: OpsLog,
) -> None:
    """为所有 watch_enabled=true 的源启动独立 Observer。"""
    from src.snapshot import snapshot
    from src.db import StatsDB

    data_dir = Path(config.data_dir)
    stats_db = StatsDB(str(data_dir / "stats.db"))
    stats_db.init_schema()

    observers: list[tuple[str, Observer]] = []

    # 同步一次最新状态 + 启动监听
    for source_key, src_cfg in config.sources.items() if config.sources else []:
        if not src_cfg.watch_enabled or src_cfg.readonly:
            continue

        src_root = Path(src_cfg.skills_root).expanduser()
        if not src_root.exists():
            print(f"  ⚠ Skip {src_cfg.label}: directory not found ({src_root})")
            continue

        # 先同步一次
        snapshot(source_key=source_key, init=False)

        def on_change(_paths, sk=source_key):
            print(f"  🔔 [{sk}] Detected change → snapshot")
            result = snapshot(source_key=sk, init=False)
            if isinstance(result, dict) and result.get("empty"):
                pass
            elif isinstance(result, dict):
                for skill, info in result.get("changes", {}).items():
                    print(f"     {info['action']} {skill}")

        def on_use(skill_name: str, platform: str, sk: str):
            cat = _find_category(src_root, skill_name)
            if not cat:
                cat = platform
            now = _now_iso()
            entry = LogEntry(
                ts=now, op=OpType.USE, skill=skill_name,
                category=cat, platform=platform,
                use_source="watch", source_key=sk,
            )
            ops_log.write(entry)
            stats_db.sync_from_log(ops_log)
            print(f"  🐝 use [{sk}]: {skill_name}")

        handler = DebouncedHandler(
            on_change, on_use,
            platform=src_cfg.platform,
            source_key=source_key,
        )
        observer = Observer()
        observer.schedule(handler, str(src_root), recursive=True)
        observer.start()
        observers.append((source_key, observer))
        print(f"  👁️ Watching {src_cfg.label}: {src_root}")

    if not observers:
        print("  ⚠ No watcher-enabled sources found.")
        print("     Enable watch_enabled in config or set sources.")
        return

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n⏹ Stopping watchers...")
        for sk, obs in observers:
            obs.stop()
        for sk, obs in observers:
            obs.join()
        print("⏹ Watch stopped.")


def _now_iso() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"

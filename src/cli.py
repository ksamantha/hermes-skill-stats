"""Hermes Skill Stats — CLI 命令入口。"""

from __future__ import annotations
import argparse
import shutil
import subprocess
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path

from src.config import load_config, AppConfig
from src.log import LogEntry, OpType, OpsLog
from src.db import StatsDB
from src.snapshot import snapshot
from src.stats import stats_global, stats_top, stats_top_uses
from src.info import info_skill


# ═══════════════════════════════════════════
#  命令路由
# ═══════════════════════════════════════════

def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        prog="hss",
        description="Hermes Skill Stats — Skill 变更追踪与统计分析",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Run 'hss <command> --help' for command details.",
    )
    sub = parser.add_subparsers(dest="command")

    # hss snapshot
    snap = sub.add_parser("snapshot", help="拍摄技能快照")
    snap.add_argument("--init", action="store_true",
                      help="首次运行，建立初始基线")

    # hss stats
    stat = sub.add_parser("stats", help="查看统计")
    stat.add_argument("--top", type=int, default=10,
                      help="修改次数 Top N (default: 10)")
    stat.add_argument("--top-uses", type=int, default=10,
                      help="使用次数 Top N (default: 10)")
    stat.add_argument("--category", help="按分类过滤")

    # hss info
    info = sub.add_parser("info", help="查看 Skill 详情")
    info.add_argument("name", help="Skill 名称")

    # hss list
    lst = sub.add_parser("list", help="列出所有 Skills")
    lst.add_argument("--category", help="按分类过滤")
    lst.add_argument("--source", choices=["bundled", "bundled(modified)", "user-created"],
                     help="按来源过滤")
    lst.add_argument("--sort-by", default="name",
                     choices=["name", "update_count", "use_count"],
                     help="排序方式 (default: name)")

    # hss log
    lg = sub.add_parser("log", help="查看/管理操作日志")
    lg.add_argument("--tail", type=int, default=20, help="显示最近 N 条")
    lg.add_argument("--cleanup", action="store_true", help="清理过期日志")

    # hss track-use
    tu = sub.add_parser("track-use", help="手动记录 Skill 使用")
    tu.add_argument("name", help="Skill 名称")

    # hss db-sync / db-rebuild
    dbs = sub.add_parser("db-sync", help="将日志增量同步到 SQLite")
    dbr = sub.add_parser("db-rebuild", help="从日志全量重建 SQLite")

    # hss config
    cfg = sub.add_parser("config", help="查看当前配置")
    cfg.add_argument("--path", action="store_true", help="显示配置文件路径")

    # hss watch
    wt = sub.add_parser("watch", help="实时监听 Skill 变更")
    # hss serve
    sv = sub.add_parser("serve", help="启动 Web Dashboard")
    sv.add_argument("--port", type=int, default=0, help="端口")
    sv.add_argument("--host", default="", help="绑定地址")

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return

    config = None
    try:
        config = load_config()
    except Exception:
        print("⚠ 无法加载配置，使用默认值", file=sys.stderr)

    try:
        _dispatch(args, config or AppConfig())
    except KeyboardInterrupt:
        print("\n⏹ Interrupted")
        sys.exit(0)


# ═══════════════════════════════════════════
#  命令实现
# ═══════════════════════════════════════════

def _dispatch(args, cfg):
    cmd = args.command

    if cmd == "snapshot":
        _cmd_snapshot(args, cfg)
    elif cmd == "stats":
        _cmd_stats(args, cfg)
    elif cmd == "info":
        _cmd_info(args, cfg)
    elif cmd == "list":
        _cmd_list(args, cfg)
    elif cmd == "log":
        _cmd_log(args, cfg)
    elif cmd == "track-use":
        _cmd_track_use(args, cfg)
    elif cmd == "db-sync":
        _cmd_db_sync(cfg)
    elif cmd == "db-rebuild":
        _cmd_db_rebuild(cfg)
    elif cmd == "config":
        _cmd_config(args, cfg)
    elif cmd == "watch":
        _cmd_watch(cfg)
    elif cmd == "serve":
        _cmd_serve(args, cfg)
    else:
        print(f"Unknown command: {cmd}")


# ── snapshot ──────────────────────────────────

def _cmd_snapshot(args, cfg):
    ops_log = OpsLog(
        cfg.log.path, cfg.log.max_size_mb,
        cfg.log.max_files, cfg.log.retention_days,
    )
    db = StatsDB(str(Path(cfg.data_dir) / "stats.db"))
    db.init_schema()

    result = snapshot(
        cfg.skills_root,
        cfg.data_dir,
        ops_log=ops_log,
        stats_db=db,
        init=args.init,
    )

    if result.get("error"):
        print(f"❌ {result['error']}")
        return
    if result.get("empty"):
        print("📸 No changes detected.")
        return

    changes = result.get("changes", {})
    if args.init:
        print(f"📸 Initial baseline snapshot")
        print(f"   {result.get('bundled_count', 0)} bundled skills "
              f"({result.get('user_count', 0)} user-created)")
        print(f"   {result['entries']} total skills")
        print(f"   ↳ {result['entries']} log entries written")
        print(f"   ↳ SQLite initialized")
        if result.get("commit"):
            print(f"   Commit: {result['commit']}")
    else:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"📸 Snapshot @ {now}")
        icons = {"create": "✨", "update": "🔄", "delete": "🗑️",
                 "rename": "🔀"}
        for skill, info in changes.items():
            icon = icons.get(info["action"], "•")
            cat = info.get("category", "")
            extra = ""
            if info["action"] == "update":
                nf = len(info.get("changed_files", []))
                extra = f" ({nf} file{'s' if nf != 1 else ''})"
            print(f"   {icon} {info['action'].capitalize():7s}: {skill} ({cat}){extra}  → logged")
        print(f"   ↳ {result['entries']} events → SQLite synced")
        if result.get("commit"):
            print(f"   Commit: {result['commit']}")


# ── stats ─────────────────────────────────────

def _cmd_stats(args, cfg):
    db = _get_db(cfg)
    db.init_schema()
    # 先 sync 一次保证最新
    ops_log = _get_log(cfg)
    db.sync_from_log(ops_log)

    print(stats_global(db))
    print()
    print(stats_top(db, args.top))
    print()
    print(stats_top_uses(db, getattr(args, 'top_uses', 10)))


# ── info ──────────────────────────────────────

def _cmd_info(args, cfg):
    db = _get_db(cfg)
    db.init_schema()
    print(info_skill(args.name, db, cfg.skills_root))


# ── list ──────────────────────────────────────

def _cmd_list(args, cfg):
    db = _get_db(cfg)
    db.init_schema()
    skills = db.skill_list(
        category=getattr(args, "category", None),
        source=getattr(args, "source", None),
        sort_by=getattr(args, "sort_by", "name"),
    )
    if not skills:
        print("No skills found.")
        return
    print(f"{'Name':<35s} {'Category':<18s} {'Source':<16s} Updates  Uses")
    print("-" * 90)
    for s in skills:
        src = s["source"]
        # 检测 bundled(M)
        if src == "bundled":
            # 无法在此层判断是否 modified，简化显示
            pass
        src_label = {"bundled": "bundled", "bundled(modified)": "bundled(M)",
                     "user-created": "user"}.get(src, src)
        print(f"{s['name']:<35s} {s['category']:<18s} {src_label:<16s} "
              f"{s['update_count']:4d}     {s['use_count']:4d}")


# ── log ───────────────────────────────────────

def _cmd_log(args, cfg):
    ops_log = _get_log(cfg)
    if args.cleanup:
        deleted = ops_log.cleanup()
        print(f"🧹 Cleanup complete: {deleted} expired entries removed.")
        return
    entries = ops_log.tail(args.tail)
    if not entries:
        print("(no log entries)")
        return
    for e in entries:
        ts = e.get("ts", "")[:19]
        op = e.get("op", "?")
        skill = e.get("skill", "?")
        cat = e.get("category", "")
        print(f"{ts}  {op:6s}  {skill:<30s}  [{cat}]")


# ── track-use ─────────────────────────────────

def _cmd_track_use(args, cfg):
    # 先查 category
    skill_dir = None
    src = Path(cfg.skills_root)
    for cat_dir in sorted(src.iterdir()):
        if cat_dir.is_dir() and not cat_dir.name.startswith("."):
            sd = cat_dir / args.name
            if sd.exists():
                skill_dir = sd
                category = cat_dir.name
                break
    if skill_dir is None:
        print(f"❌ Skill '{args.name}' not found in {cfg.skills_root}")
        return

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
          f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"
    entry = LogEntry(ts=now, op=OpType.USE, skill=args.name,
                     category=category, use_source="manual")
    ops_log = _get_log(cfg)
    ops_log.write(entry)
    print(f"✅ Tracked use: {args.name} ({category})")

    # 自动 sync
    db = _get_db(cfg)
    db.init_schema()
    r = db.sync_from_log(ops_log)
    if r.get("processed", 0) > 0:
        print(f"   ↳ SQLite synced ({r['processed']} event{'s' if r['processed'] != 1 else ''})")


# ── db-sync / db-rebuild ──────────────────────

def _cmd_db_sync(cfg):
    db = _get_db(cfg)
    db.init_schema()
    ops_log = _get_log(cfg)
    r = db.sync_from_log(ops_log)
    print(f"📊 db-sync: {r['processed']} event{'s' if r['processed'] != 1 else ''} processed.")


def _cmd_db_rebuild(cfg):
    db = _get_db(cfg)
    db.init_schema()
    ops_log = _get_log(cfg)
    r = db.rebuild_from_log(ops_log)
    print(f"📊 db-rebuild: {r['processed']} event{'s' if r['processed'] != 1 else ''} replayed.")


# ── config ────────────────────────────────────

def _cmd_config(args, cfg):
    import yaml
    if args.path:
        print(f"Project default: {Path('config.yaml').resolve()}")
        user = Path("~/.hermes/hss_config.yaml").expanduser()
        print(f"User override:   {user} ({'exists' if user.exists() else 'not found'})")
        return
    # 输出当前生效配置
    d = {
        "log": {"path": cfg.log.path, "max_size_mb": cfg.log.max_size_mb,
                "max_files": cfg.log.max_files, "retention_days": cfg.log.retention_days},
        "polling": {"interval_seconds": cfg.polling.interval_seconds,
                    "dashboard_auto_refresh": cfg.polling.dashboard_auto_refresh},
        "server": {"host": cfg.server.host, "port": cfg.server.port},
        "skills_root": cfg.skills_root,
        "data_dir": cfg.data_dir,
    }
    print(yaml.dump(d, default_flow_style=False, allow_unicode=True))


# ── watch / serve (stubs for M7/M5) ───────────

def _cmd_watch(cfg):
    try:
        from src.watcher import watch
        watch(cfg.skills_root)
    except ImportError:
        print("⚠ watcher module not yet implemented (M7)")


def _cmd_serve(args, cfg):
    try:
        from src.server import serve
        serve(
            host=args.host or cfg.server.host,
            port=args.port or cfg.server.port,
        )
    except ImportError:
        print("⚠ server module not yet implemented (M5)")


# ── helpers ───────────────────────────────────

def _get_db(cfg) -> StatsDB:
    return StatsDB(str(Path(cfg.data_dir) / "stats.db"))


def _get_log(cfg) -> OpsLog:
    return OpsLog(cfg.log.path, cfg.log.max_size_mb,
                  cfg.log.max_files, cfg.log.retention_days)

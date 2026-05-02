"""快照引擎 — 对比源目录与基线，写入操作日志，同步 SQLite，维护 Git 镜像。

快照类型：
  init=True :  初始基线（扫描全部 → op=init 日志 → SQLite → 拷贝 → commit）
  init=False:  增量快照（diff → op=create/update/delete/rename → SQLite → 拷贝 → commit）
"""

from __future__ import annotations
import hashlib
import json
import shutil
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from src.diff import tree_hash, diff_trees, group_by_skill, _find_category
from src.log import LogEntry, OpType, OpsLog
from src.db import StatsDB


# ── 公共入口 ──────────────────────────────────

def snapshot(
    skills_root: str,
    data_dir: str = "data",
    ops_log: OpsLog | None = None,
    stats_db: StatsDB | None = None,
    bundled_manifest_path: str | None = None,
    *,
    init: bool = False,
) -> dict[str, Any]:
    """执行一次快照。

    返回:
      {"changes": {skill: info, ...}, "entries": n, "commit": hash|None, "empty": bool}
    """
    src = Path(skills_root)
    data = Path(data_dir)
    skills_data = data / "skills"

    # 若未传入日志/DB 实例则创建默认
    if ops_log is None:
        ops_log = OpsLog(str(Path("~/.hermes/logs/skill_ops.log").expanduser()))
    if stats_db is None:
        stats_db = StatsDB(str(data / "stats.db"))
        stats_db.init_schema()

    if init:
        return _init_snapshot(src, skills_data, ops_log, stats_db,
                              bundled_manifest_path)
    else:
        return _incremental_snapshot(src, skills_data, ops_log, stats_db)


# ── 初始基线 ──────────────────────────────────

def _init_snapshot(
    src: Path,
    skills_data: Path,
    ops_log: OpsLog,
    stats_db: StatsDB,
    bundled_manifest_path: str | None,
) -> dict[str, Any]:
    """首次运行：扫描全部 Skill，写入 init 日志，同步 SQLite，拷贝文件。"""
    if not src.exists():
        return {"empty": True, "changes": {}, "entries": 0, "commit": None,
                "error": f"Skills directory not found: {src}"}

    # 加载 bundled_manifest
    bundled: dict[str, str] = {}
    if bundled_manifest_path:
        bm = Path(bundled_manifest_path)
    else:
        bm = src / ".bundled_manifest"
    if bm.exists():
        for line in bm.read_text().strip().split("\n"):
            if ":" in line:
                name, md5 = line.split(":", 1)
                bundled[name.strip()] = md5.strip()

    # 扫描并构建 entry
    entries: list[LogEntry] = []
    categories = {}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
          f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"

    for cat_dir in sorted(src.iterdir()):
        if not cat_dir.is_dir() or cat_dir.name.startswith("."):
            continue
        for skill_dir in sorted(cat_dir.iterdir()):
            if not skill_dir.is_dir() or skill_dir.name.startswith("."):
                continue
            skill_name = skill_dir.name
            category = cat_dir.name
            categories[skill_name] = category

            # 计算文件数 + 大小
            file_count = 0
            total_size = 0
            for f in skill_dir.rglob("*"):
                if f.is_file():
                    file_count += 1
                    total_size += f.stat().st_size

            # 判断 source
            sk_md = skill_dir / "SKILL.md"
            if sk_md.exists():
                sk_hash = hashlib.sha256(sk_md.read_bytes()).hexdigest()
            else:
                sk_hash = ""
            source = "user-created"
            if skill_name in bundled:
                # 不精确比对（bundled 存的是 MD5，这里是 SHA256）
                # 改用文件名判断：bundled 中存在即认为是 bundled
                source = "bundled"

            entry = LogEntry(
                ts=now,
                op=OpType.INIT,
                skill=skill_name,
                category=category,
                source=source,
                files=file_count,
                size_bytes=total_size,
            )
            entries.append(entry)

    if not entries:
        return {"empty": True, "changes": {}, "entries": 0, "commit": None}

    # 写日志
    ops_log.write_batch(entries)

    # 同步 SQLite
    stats_db.init_schema()
    sync_result = stats_db.sync_from_log(ops_log)

    # 拷贝文件
    _copy_all(src, skills_data)

    # Git commit（T3.4 完善）
    commit_hash = _git_commit(skills_data, _initial_commit_msg(
        entries, bundled, categories
    ))

    return {
        "empty": False,
        "changes": {e.skill: {"action": "init", "category": e.category,
                               "source": e.source}
                     for e in entries},
        "entries": len(entries),
        "commit": commit_hash,
        "bundled_count": sum(1 for e in entries if e.source == "bundled"),
        "user_count": sum(1 for e in entries if e.source == "user-created"),
    }


# ── 增量快照 ──────────────────────────────────

def _incremental_snapshot(
    src: Path,
    skills_data: Path,
    ops_log: OpsLog,
    stats_db: StatsDB,
) -> dict[str, Any]:
    """对比源与基线，生成对应的操作日志。"""
    if not src.exists():
        return {"empty": True, "changes": {}, "entries": 0, "commit": None,
                "error": f"Skills directory not found: {src}"}

    source_hash = tree_hash(src)
    baseline_hash = tree_hash(skills_data)

    added, modified, deleted = diff_trees(source_hash, baseline_hash)

    if not added and not modified and not deleted:
        return {"empty": True, "changes": {}, "entries": 0, "commit": None}

    changes = group_by_skill(added, modified, deleted, src)

    # 重命名检测
    _detect_renames(changes, src, skills_data)

    # 写入日志
    entries = _changes_to_entries(changes, src)
    if entries:
        ops_log.write_batch(entries)
    stats_db.sync_from_log(ops_log)

    # 拷贝变更文件
    _sync_changes(src, skills_data, added, modified, deleted)

    # Git commit
    commit_hash = _git_commit(skills_data, _changes_commit_msg(changes))

    return {
        "empty": False,
        "changes": changes,
        "entries": len(entries),
        "commit": commit_hash,
    }


# ── 重命名检测 ────────────────────────────────

def _detect_renames(
    changes: dict[str, dict],
    src: Path,
    skills_data: Path,
    threshold: float = 0.80,
) -> None:
    """若同时存在 delete 和 create 的 skill，比对 SKILL.md 相似度。"""
    created = {s: i for s, i in changes.items() if i["action"] == "create"}
    deleted = {s: i for s, i in changes.items() if i["action"] == "delete"}

    if not created or not deleted:
        return

    for old_name, old_info in deleted.items():
        old_cat = old_info.get("category", "unknown")
        for new_name, new_info in created.items():
            new_cat = new_info.get("category", "unknown")
            # 如果旧 category 找不到，尝试从基线找
            if old_cat == "unknown":
                old_cat = _find_category(skills_data, old_name)
            # 放宽限制：任一为 unknown 时不跳过
            if old_cat != "unknown" and new_cat != "unknown" \
                    and old_cat != new_cat:
                continue

            # 读旧内容（从基线），新内容（从源）
            old_md_cat = old_cat if old_cat != "unknown" else new_cat
            old_md = skills_data / old_md_cat / old_name / "SKILL.md"
            new_md = src / new_cat / new_name / "SKILL.md"

            if old_md.exists() and new_md.exists():
                old_text = old_md.read_text()
                new_text = new_md.read_text()
                sim = SequenceMatcher(None, old_text, new_text).ratio()
                if sim >= threshold:
                    old_info["action"] = "rename"
                    old_info["new_name"] = new_name
                    old_info["category"] = new_cat
                    del changes[new_name]
                    break


# ── 日志生成 ──────────────────────────────────

def _changes_to_entries(
    changes: dict[str, dict],
    src: Path,
) -> list[LogEntry]:
    """将变更 dict 转为 LogEntry 列表。"""
    entries: list[LogEntry] = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
          f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"

    for skill, info in changes.items():
        action = info["action"]
        category = info.get("category", "unknown")

        if action == "create":
            # 统计文件
            skill_dir = src / category / skill
            file_count = 0
            total_size = 0
            if skill_dir.exists():
                for f in skill_dir.rglob("*"):
                    if f.is_file():
                        file_count += 1
                        total_size += f.stat().st_size
            entries.append(LogEntry(
                ts=now, op=OpType.CREATE, skill=skill, category=category,
                source="user-created", files=file_count,
                size_bytes=total_size,
            ))

        elif action == "update":
            entries.append(LogEntry(
                ts=now, op=OpType.UPDATE, skill=skill, category=category,
                changed_files=info.get("changed_files", []),
                diff_bytes=info.get("diff_bytes", 0),
            ))

        elif action == "delete":
            entries.append(LogEntry(
                ts=now, op=OpType.DELETE, skill=skill, category=category,
            ))

        elif action == "rename":
            entries.append(LogEntry(
                ts=now, op=OpType.RENAME, skill=info.get("new_name", skill),
                category=category, old_name=skill,
            ))

    return entries


# ── 文件同步 ──────────────────────────────────

def _copy_all(src: Path, dst: Path) -> None:
    """全量拷贝 src 到 dst。"""
    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst, dirs_exist_ok=True)
    # 删除目标中可能的 .git 残留
    git_dir = dst / ".git"
    if git_dir.exists():
        shutil.rmtree(git_dir)


def _sync_changes(
    src: Path, dst: Path,
    added: set[str], modified: set[str], deleted: set[str],
) -> None:
    """增量同步文件变更。"""
    dst.mkdir(parents=True, exist_ok=True)
    for path in added | modified:
        src_file = src / path
        dst_file = dst / path
        if src_file.exists():
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)
    for path in deleted:
        dst_file = dst / path
        if dst_file.exists():
            dst_file.unlink()
            # 清理空的父目录
            _cleanup_empty_dirs(dst_file.parent, dst)


def _cleanup_empty_dirs(dir_path: Path, root: Path) -> None:
    """递归删除空目录。"""
    if dir_path == root or not dir_path.exists():
        return
    if not any(dir_path.iterdir()):
        dir_path.rmdir()
        _cleanup_empty_dirs(dir_path.parent, root)


# ── Git 操作 ──────────────────────────────────

def _git_commit(repo_dir: Path, message: str) -> str | None:
    """在 repo_dir 执行 git add -A && git commit。

    返回 commit hash，若 git 不可用返回 None。
    """
    import subprocess

    try:
        subprocess.run(
            ["git", "add", "-A"],
            cwd=str(repo_dir.parent), capture_output=True, check=True,
            timeout=10,
        )
        result = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=str(repo_dir.parent), capture_output=True, text=True,
            timeout=10,
        )
        if result.returncode == 0:
            # 提取 commit hash
            log = subprocess.run(
                ["git", "log", "-1", "--format=%h"],
                cwd=str(repo_dir.parent), capture_output=True, text=True,
                timeout=5,
            )
            return log.stdout.strip() or None
        return None
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return None


def _initial_commit_msg(
    entries: list[LogEntry],
    bundled: dict[str, str],
    categories: dict[str, str],
) -> str:
    total = len(entries)
    bundled_count = sum(1 for e in entries if e.source == "bundled")
    user_count = sum(1 for e in entries if e.source == "user-created")
    return (
        f"📸 Initial baseline: {total} skills "
        f"({bundled_count} bundled, {user_count} user)"
    )


def _changes_commit_msg(changes: dict[str, dict]) -> str:
    lines = ["📸 Snapshot"]
    for skill, info in changes.items():
        action = info["action"]
        icon = {"create": "✨", "update": "🔄", "delete": "🗑️",
                "rename": "🔀"}.get(action, "•")
        cat = info.get("category", "")
        lines.append(f"  {icon} {action}: {skill} ({cat})")
    return "\n".join(lines)

"""快照引擎 — 对比源目录与基线，写入操作日志，同步 SQLite，维护 Git 镜像。

v1.0.1: 支持多源模式。snapshot_source(source_key) 指定单个源。
        向后兼容：snapshot(skills_root, ...) 保持原有接口。
"""

from __future__ import annotations
import hashlib
import shutil
import subprocess
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from src.config import AppConfig, SkillSourceConfig
from src.diff import tree_hash, diff_trees, group_by_skill, _find_category
from src.log import LogEntry, OpType, OpsLog
from src.db import StatsDB


# ═══════════════════════════════════════════
#  公共入口（v1.0.1 多源版）
# ═══════════════════════════════════════════

def snapshot(
    skills_root: str | None = None,
    data_dir: str = "data",
    ops_log: OpsLog | None = None,
    stats_db: StatsDB | None = None,
    bundled_manifest_path: str | None = None,
    *,
    init: bool = False,
    source_key: str | None = None,
    config: AppConfig | None = None,
) -> dict[str, Any]:
    """执行快照。

    v1.0.1 多源模式：
      - 指定 source_key: 只对该源执行快照
      - 不指定 source_key: 循环所有 watch_enabled 的源

    向后兼容模式：
      - 传 skills_root: 使用单源模式（Legacy）
      - 结果字典 key 为 "default"
    """
    # 初始化日志/DB
    if ops_log is None:
        ops_log = OpsLog(str(Path("~/.hermes/logs/skill_ops.log").expanduser()))
    if stats_db is None:
        data = Path(data_dir)
        stats_db = StatsDB(str(data / "stats.db"))
        stats_db.init_schema()

    # 加载配置
    if config is None:
        config = _load_config_for_snapshot(skills_root)

    # 使用传入的 data_dir 覆盖配置中的值（测试兼容）
    config.data_dir = data_dir

    # 确定要处理的源
    # 如果传了 skills_root（向后兼容），强制使用单源 + 旧路径
    if skills_root:
        keys = ["default"]
        config.sources = {
            "default": SkillSourceConfig(
                label="Legacy",
                skills_root=str(Path(skills_root).expanduser()),
                platform="legacy",
            )
        }
    elif source_key:
        keys = [source_key]
    else:
        keys = config.get_source_keys()

    # 读取 bundled_manifest（向后兼容）
    bundled_names: set[str] = set()
    if skills_root:
        bm = Path(skills_root) / ".bundled_manifest"
        if bm.exists():
            for line in bm.read_text().strip().split("\n"):
                if ":" in line:
                    bundled_names.add(line.split(":", 1)[0].strip())

    results: dict[str, Any] = {}
    for key in keys:
        src_cfg = config.get_source(key)
        if src_cfg is None:
            continue
        if src_cfg.readonly:
            continue

        src = Path(src_cfg.skills_root).expanduser()
        data = Path(config.data_dir)

        # 向后兼容：单源模式用 data/skills/（不含子目录）
        if skills_root and key == "default":
            baseline_dir = data / "skills"
        else:
            baseline_dir = data / "skills" / key

        if init:
            result = _init_snapshot(
                src, baseline_dir, ops_log, stats_db,
                src_cfg, source_key=key,
                bundled_names=bundled_names,
            )
        else:
            result = _incremental_snapshot(
                src, baseline_dir, ops_log, stats_db,
                src_cfg, source_key=key,
            )
        results[key] = result

    # 单源模式返回直接结果（向后兼容）
    if len(results) == 1:
        return list(results.values())[0]
    return results


def _load_config_for_snapshot(
    skills_root: str | None,
) -> AppConfig:
    """加载配置。当 skills_root 为 None 时（多源模式）从项目配置加载。"""
    try:
        cfg = __import__("src.config", fromlist=["load_config"]).load_config()
    except Exception:
        cfg = __import__("src.config", fromlist=["AppConfig"]).AppConfig()
    return cfg


# ═══════════════════════════════════════════
#  初始基线
# ═══════════════════════════════════════════

def _init_snapshot(
    src: Path,
    baseline_dir: Path,
    ops_log: OpsLog,
    stats_db: StatsDB,
    src_cfg: SkillSourceConfig,
    *,
    source_key: str,
    bundled_names: set[str] | None = None,
) -> dict[str, Any]:
    """首次运行：扫描全部 Skill，写入 init 日志，同步 SQLite，拷贝文件。"""
    if not src.exists():
        return {"empty": True, "error": f"Skill source not found: {src}"}

    entries: list[LogEntry] = []
    now = _now()
    bn = bundled_names or set()

    # 扫描
    if src_cfg.compact:
        skills = _scan_flat(src, src_cfg, now, source_key, bundled_names=bn)
    else:
        skills = _scan_hierarchical(src, src_cfg, now, source_key, bundled_names=bn)

    entries.extend(skills)

    if not entries:
        return {"empty": True, "changes": {}, "entries": 0, "commit": None}

    # 写日志
    ops_log.write_batch(entries)

    # 同步 SQLite
    stats_db.init_schema()
    stats_db.sync_from_log(ops_log)

    # 拷贝文件
    _copy_all(src, baseline_dir)

    # Git commit
    commit_hash = _git_commit(baseline_dir.parent,
                              f"📸 Initial baseline [{source_key}]: {len(entries)} skills")

    # 统计 bundled/user count（用于向后兼容）
    bundled_count = sum(1 for e in entries if e.skill in bn)
    user_count = len(entries) - bundled_count

    return {
        "empty": False,
        "changes": {e.skill: {"action": "init", "category": e.category,
                               "platform": e.platform, "source": e.source}
                     for e in entries},
        "entries": len(entries),
        "commit": commit_hash,
        "bundled_count": bundled_count,
        "user_count": user_count,
    }


def _scan_hierarchical(
    src: Path,
    src_cfg: SkillSourceConfig,
    now: str,
    source_key: str,
    bundled_names: set[str] | None = None,
) -> list[LogEntry]:
    """层级结构扫描（Hermes）：skill_root/<cat>/<name>/SKILL.md"""
    entries: list[LogEntry] = []
    bn = bundled_names or set()
    for cat_dir in sorted(src.iterdir()):
        if not cat_dir.is_dir() or cat_dir.name.startswith("."):
            continue
        for skill_dir in sorted(cat_dir.iterdir()):
            if not skill_dir.is_dir() or skill_dir.name.startswith("."):
                continue
            entry = _make_init_entry(skill_dir, cat_dir.name,
                                     src_cfg, now, source_key,
                                     bundled_names=bn)
            entries.append(entry)
    return entries


def _scan_flat(
    src: Path,
    src_cfg: SkillSourceConfig,
    now: str,
    source_key: str,
    bundled_names: set[str] | None = None,
) -> list[LogEntry]:
    """扁平结构扫描（OpenClaw）：skill_root/<name>/SKILL.md"""
    entries: list[LogEntry] = []
    for child in sorted(src.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if not (child / "SKILL.md").exists():
            continue
        entry = _make_init_entry(child, src_cfg.platform,
                                 src_cfg, now, source_key)
        entries.append(entry)
    return entries


def _make_init_entry(
    skill_dir: Path,
    category: str,
    src_cfg: SkillSourceConfig,
    now: str,
    source_key: str,
    bundled_names: set[str] | None = None,
) -> LogEntry:
    """为单个 skill 构建 init 日志条目。"""
    skill_name = skill_dir.name
    file_count = 0
    total_size = 0
    for f in skill_dir.rglob("*"):
        if f.is_file():
            file_count += 1
            total_size += f.stat().st_size

    # 来源判断：bundled_manifest 匹配 vs 通用标签
    bn = bundled_names or set()
    if skill_name in bn:
        source_label = "bundled"
    elif src_cfg.platform == "legacy" or src_cfg.platform == "hermes":
        source_label = "user-created"
    else:
        source_label = src_cfg.platform

    return LogEntry(
        ts=now,
        op=OpType.INIT,
        skill=skill_name,
        category=category,
        platform=src_cfg.platform,
        source=source_label,
        files=file_count,
        size_bytes=total_size,
        source_key=source_key,
    )


# ═══════════════════════════════════════════
#  增量快照
# ═══════════════════════════════════════════

def _incremental_snapshot(
    src: Path,
    baseline_dir: Path,
    ops_log: OpsLog,
    stats_db: StatsDB,
    src_cfg: SkillSourceConfig,
    *,
    source_key: str,
) -> dict[str, Any]:
    """对比源与基线，生成对应的操作日志。"""
    if not src.exists():
        return {"empty": True, "error": f"Skill source not found: {src}"}

    source_hash = tree_hash(src, resolve_symlinks=src_cfg.resolve_symlinks)
    baseline_hash = tree_hash(baseline_dir, resolve_symlinks=src_cfg.resolve_symlinks)

    added, modified, deleted = diff_trees(source_hash, baseline_hash)

    if not added and not modified and not deleted:
        return {"empty": True, "changes": {}, "entries": 0, "commit": None}

    changes = group_by_skill(added, modified, deleted, src)

    # 重命名检测
    _detect_renames(changes, src, baseline_dir)

    # 写入日志（带 platform + source_key）
    entries = _changes_to_entries(changes, src, src_cfg, source_key)
    if entries:
        ops_log.write_batch(entries)
    stats_db.sync_from_log(ops_log)

    # 拷贝变更文件
    _sync_changes(src, baseline_dir, added, modified, deleted)

    # Git commit
    commit_hash = _git_commit(baseline_dir.parent,
                              _changes_commit_msg(changes, source_key))

    return {
        "empty": False,
        "changes": changes,
        "entries": len(entries),
        "commit": commit_hash,
    }


# ═══════════════════════════════════════════
#  重命名检测
# ═══════════════════════════════════════════

def _detect_renames(
    changes: dict[str, dict],
    src: Path,
    baseline_dir: Path,
    threshold: float = 0.80,
) -> None:
    """若同时存在 delete 和 create 的 skill，比对 SKILL.md 相似度。"""
    created = {s: i for s, i in changes.items() if i["action"] == "create"}
    deleted = {s: i for s, i in changes.items() if i["action"] == "delete"}

    if not created or not deleted:
        return

    for old_name, old_info in deleted.items():
        old_cat = old_info.get("category", "unknown")
        # 如果 category 未知，尝试从基线目录查找
        if old_cat == "unknown":
            old_cat = _find_category(baseline_dir, old_name)

        for new_name, new_info in created.items():
            new_cat = new_info.get("category", "unknown")

            if old_cat != "unknown" and new_cat != "unknown" \
                    and old_cat != new_cat:
                continue

            # 尝试多种路径组合
            old_md = None
            for candidate in [
                baseline_dir / old_cat / old_name / "SKILL.md",
                baseline_dir / old_name / "SKILL.md",
            ]:
                if candidate.exists():
                    old_md = candidate
                    break

            new_md = None
            for candidate in [
                src / new_cat / new_name / "SKILL.md",
                src / new_name / "SKILL.md",
            ]:
                if candidate.exists():
                    new_md = candidate
                    break

            if old_md and new_md:
                sim = SequenceMatcher(None,
                                      old_md.read_text(),
                                      new_md.read_text()).ratio()
                if sim >= threshold:
                    old_info["action"] = "rename"
                    old_info["new_name"] = new_name
                    old_info["category"] = new_cat if new_cat != "unknown" else old_cat
                    del changes[new_name]
                    break


# ═══════════════════════════════════════════
#  日志生成
# ═══════════════════════════════════════════

def _changes_to_entries(
    changes: dict[str, dict],
    src: Path,
    src_cfg: SkillSourceConfig,
    source_key: str,
) -> list[LogEntry]:
    """将变更 dict 转为 LogEntry 列表（带 platform + source_key）。"""
    entries: list[LogEntry] = []
    now = _now()

    for skill, info in changes.items():
        action = info["action"]
        category = info.get("category", src_cfg.platform)

        if action == "create":
            # 兼容扁平/层级
            skill_dir = src
            if src_cfg.compact:
                skill_dir = src / skill
            else:
                skill_dir = src / category / skill

            file_count = 0
            total_size = 0
            if skill_dir.exists():
                for f in skill_dir.rglob("*"):
                    if f.is_file():
                        file_count += 1
                        total_size += f.stat().st_size
            entries.append(LogEntry(
                ts=now, op=OpType.CREATE, skill=skill,
                category=category,
                platform=src_cfg.platform,
                source=src_cfg.platform if src_cfg.platform != "legacy" else "user-created",
                files=file_count, size_bytes=total_size,
                source_key=source_key,
            ))

        elif action == "update":
            entries.append(LogEntry(
                ts=now, op=OpType.UPDATE, skill=skill,
                category=category,
                platform=src_cfg.platform,
                changed_files=info.get("changed_files", []),
                diff_bytes=info.get("diff_bytes", 0),
                source_key=source_key,
            ))

        elif action == "delete":
            entries.append(LogEntry(
                ts=now, op=OpType.DELETE, skill=skill,
                category=category,
                platform=src_cfg.platform,
                source_key=source_key,
            ))

        elif action == "rename":
            entries.append(LogEntry(
                ts=now, op=OpType.RENAME,
                skill=info.get("new_name", skill),
                category=category,
                platform=src_cfg.platform,
                old_name=skill,
                source_key=source_key,
            ))

    return entries


# ═══════════════════════════════════════════
#  文件同步
# ═══════════════════════════════════════════

def _copy_all(src: Path, dst: Path) -> None:
    """全量拷贝 src 到 dst。"""
    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst, dirs_exist_ok=True)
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
            _cleanup_empty_dirs(dst_file.parent, dst)


def _cleanup_empty_dirs(dir_path: Path, root: Path) -> None:
    """递归删除空目录。"""
    if dir_path == root or not dir_path.exists():
        return
    if not any(dir_path.iterdir()):
        dir_path.rmdir()
        _cleanup_empty_dirs(dir_path.parent, root)


# ═══════════════════════════════════════════
#  Git 操作
# ═══════════════════════════════════════════

def _git_commit(repo_dir: Path, message: str) -> str | None:
    """在 repo_dir 执行 git add -A && git commit。"""
    try:
        subprocess.run(
            ["git", "add", "-A"],
            cwd=str(repo_dir), capture_output=True, check=True, timeout=10,
        )
        result = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=str(repo_dir), capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0:
            log = subprocess.run(
                ["git", "log", "-1", "--format=%h"],
                cwd=str(repo_dir), capture_output=True, text=True, timeout=5,
            )
            return log.stdout.strip() or None
        return None
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return None


def _changes_commit_msg(changes: dict[str, dict],
                         source_key: str = "") -> str:
    lines = [f"📸 Snapshot [{source_key}]"]
    for skill, info in changes.items():
        action = info["action"]
        icon = {"create": "✨", "update": "🔄", "delete": "🗑️",
                "rename": "🔀"}.get(action, "•")
        cat = info.get("category", "")
        lines.append(f"  {icon} {action}: {skill} ({cat})")
    return "\n".join(lines)


# ═══════════════════════════════════════════
#  工具
# ═══════════════════════════════════════════

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
           f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"

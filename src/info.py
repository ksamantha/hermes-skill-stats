"""CLI Skill 详情 — 从文件系统 + SQLite 获取并格式化。"""

from __future__ import annotations
import os
from pathlib import Path
import yaml
from src.db import StatsDB


def info_skill(name: str, db: StatsDB, skills_root: str) -> str:
    """hss info <name> — 显示 Skill 完整档案。"""
    stat = db.skill_detail(name)
    if stat is None or not stat["is_active"]:
        return f"❌ Skill '{name}' not found."

    # 查找 skill 目录
    skill_dir = _find_skill_dir(Path(skills_root), name)
    fm, _ = _parse_frontmatter(skill_dir / "SKILL.md") if skill_dir else ({}, "")

    # 文件清单
    files_info = ""
    if skill_dir and skill_dir.exists():
        files = sorted(
            (f for f in skill_dir.rglob("*") if f.is_file()),
            key=lambda f: str(f.relative_to(skill_dir)),
        )
        for f in files:
            rel = f.relative_to(skill_dir)
            size = f.stat().st_size
            files_info += f"    {rel!s:<40s} {_human_size(size)}\n"
        total = sum(f.stat().st_size for f in files)
        files_info += f"    {'Total':<40s} {_human_size(total)}\n"

    src_label = {"bundled": "内置(未修改)", "bundled(modified)": "内置(已修改)",
                 "user-created": "用户自建"}.get(stat["source"], stat["source"])

    lines = [
        f"╔{'═'*48}╗",
        f"║  Skill: {name:<40s} ║",
        f"╚{'═'*48}╝",
        "",
        "📋 Metadata",
        f"  Name:         {fm.get('name', name)}",
        f"  Description:  {fm.get('description', '-')}",
        f"  Version:      {fm.get('version', '-')}",
        f"  Author:       {fm.get('author', '-')}",
        f"  License:      {fm.get('license', '-')}",
        f"  Category:     {stat['category']}",
    ]
    if fm.get("metadata", {}).get("hermes", {}).get("tags"):
        tags = fm["metadata"]["hermes"]["tags"]
        lines.append(f"  Tags:         [{', '.join(tags)}]")
    if fm.get("metadata", {}).get("hermes", {}).get("related_skills"):
        rel = fm["metadata"]["hermes"]["related_skills"]
        lines.append(f"  Related:      [{', '.join(rel)}]")

    lines += [
        "",
        "📊 Statistics",
        f"  Source:       {src_label}",
        f"  Created:      {stat.get('first_seen', '-')[:16] if stat.get('first_seen') else '-'}",
        f"  Last update:  {stat.get('last_seen', '-')[:16] if stat.get('last_seen') else '-'}",
        f"  Creates: {stat['create_count']:3d}   Updates: {stat['update_count']:3d}   "
        f"Deletes: {stat['delete_count']:3d}   Uses: {stat['use_count']:3d}",
    ]
    if stat.get("last_used"):
        lines.append(f"  Last used:    {stat['last_used'][:16]}")

    lines += [
        "",
        "📁 Files",
    ]
    if files_info:
        lines.append(files_info.rstrip())
    else:
        lines.append("  (no files)")

    return "\n".join(lines)


def _find_skill_dir(root: Path, name: str) -> Path | None:
    for cat_dir in sorted(root.iterdir()):
        if cat_dir.is_dir() and not cat_dir.name.startswith("."):
            sd = cat_dir / name
            if sd.exists():
                return sd
    return None


def _parse_frontmatter(md_path: Path) -> tuple[dict, str]:
    if not md_path or not md_path.exists():
        return {}, ""
    content = md_path.read_text()
    if not content.startswith("---"):
        return {}, content
    parts = content.split("---", 2)
    if len(parts) < 3:
        return {}, content
    try:
        fm = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        fm = {"_parse_error": True}
    return fm, parts[2]


def _human_size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:>6,d} {unit}"
        n //= 1024
    return f"{n:>6,d} GB"

"""多源文件系统路由 — 根据 platform 和 skill 名称查找对应的源目录。

v1.0.1: 支持从 AppConfig 的 sources 配置中定位 skill 文件。
"""

from __future__ import annotations
from pathlib import Path
from src.config import AppConfig


def find_skill_root(
    config: AppConfig,
    skill_name: str,
    platform: str | None = None,
) -> Path | None:
    """查找指定 skill 所在的源根目录。

    参数：
        config: AppConfig（含 sources 配置）
        skill_name: Skill 名称（如 'defuddle'）
        platform: 平台过滤（'hermes' / 'openclaw' / None）

    返回：
        包含该 skill 的源根目录路径，未找到返回 None。

    行为：
        - platform 指定时：只在该平台的源中查找
        - platform 未指定时：按优先级查找（hermes > openclaw-workspace > openclaw-installed > openclaw-builtin）
        - 同一个平台有多个源时：按 source_keys 顺序返回第一个匹配的
    """
    if not config.sources:
        # 向后兼容：无 sources → 用 skills_root
        root = Path(config.skills_root) if config.skills_root else None
        if root and root.exists():
            found = _find_in_tree(root, skill_name)
            if found:
                return root
        return None

    # 确定源遍历顺序
    candidate_keys: list[str] = list(config.sources.keys())

    if platform:
        # 只遍历指定平台的源
        candidate_keys = [
            k for k in candidate_keys
            if config.sources[k].platform == platform
        ]

    # 按候选顺序查找
    for key in candidate_keys:
        src = config.sources[key]
        root = Path(src.skills_root).expanduser()
        if not root.exists():
            continue

        if src.compact:
            # 扁平结构：skills_root/<name>/
            skill_dir = root / skill_name
            if skill_dir.is_dir():
                return root
        else:
            # 层级结构：skills_root/<category>/<name>/
            found = _find_in_tree(root, skill_name)
            if found:
                return root

    return None


def find_skill_path(
    root: Path,
    skill_name: str,
    compact: bool = False,
) -> Path | None:
    """在指定源根目录下查找 skill 目录。

    Args:
        root: 源根目录
        skill_name: Skill 名称
        compact: 是否扁平结构

    Returns:
        Skill 目录路径，未找到返回 None
    """
    if not root.exists():
        return None

    if compact:
        candidate = root / skill_name
        if candidate.is_dir():
            return candidate
        return None

    return _find_in_tree(root, skill_name)


def _find_in_tree(root: Path, skill_name: str) -> Path | None:
    """在层级目录树中递归查找 skill 目录。"""
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        # 直接子目录匹配
        target = child / skill_name
        if target.is_dir():
            return target
        # 如果包含 SKILL.md 则跳过深层递归
        # （避免无限递归，只检查两层）
    return None

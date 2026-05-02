"""树级哈希 Diff — 比较两个目录树的文件级差异，聚合成 Skill 级变更。

核心函数：
  tree_hash(root) → {relpath: sha256_hex}
  diff_trees(source, baseline) → (added, modified, deleted)
  group_by_skill(added, modified, deleted, source_root) → {skill: change_info}
"""

from __future__ import annotations
import hashlib
from pathlib import Path


def tree_hash(root: Path, resolve_symlinks: bool = False) -> dict[str, str]:
    """递归遍历目录，计算每个文件的 SHA256。

    参数：
        root: 根目录路径
        resolve_symlinks: 
          - True: symlink 解析到真实路径后读取内容（避免重复哈希）
          - False: 按文件系统默认行为处理（跟随目录 symlink）

    跳过 .git 目录和目录条目本身。
    返回 {相对路径: 十六进制哈希}。
    """
    result: dict[str, str] = {}
    if not root.exists():
        return result

    for f in sorted(root.rglob("*")):
        if ".git" in f.parts:
            continue

        if resolve_symlinks and f.is_symlink() and not f.is_dir():
            # 解析到真实路径再哈希
            real = f.resolve()
            if real.exists() and real.is_file():
                rel = f.relative_to(root)
                result[str(rel)] = hashlib.sha256(real.read_bytes()).hexdigest()
            continue

        if f.is_file():
            rel = f.relative_to(root)
            result[str(rel)] = hashlib.sha256(f.read_bytes()).hexdigest()

    return result


def diff_trees(
    source: dict[str, str],
    baseline: dict[str, str],
) -> tuple[set[str], set[str], set[str]]:
    """比较两棵树，返回 (added, modified, deleted) 的文件路径集合。

    不比较 mtime，仅按内容哈希判断变更。
    """
    s_keys = set(source)
    b_keys = set(baseline)

    added    = s_keys - b_keys
    deleted  = b_keys - s_keys
    modified = {k for k in s_keys & b_keys if source[k] != baseline[k]}

    return added, modified, deleted


def group_by_skill(
    added: set[str],
    modified: set[str],
    deleted: set[str],
    source_root: Path,
) -> dict[str, dict]:
    """将文件级变更聚合成 Skill 级变更。

    返回: {
        "skill-name": {
            "action": "create" | "update" | "delete",
            "category": "creative",
            "files": ["SKILL.md", "references/api.md", ...],
            "size_bytes": 12345,           # 新增 skill 的总大小
            "changed_files": ["SKILL.md"], # update 时变更的文件
            "diff_bytes": 340,             # update 时变更字节数（近似）
        }
    }
    """
    # 找出受影响的 skill 集合
    skill_actions: dict[str, set[str]] = {}  # skill → {action_fragments}

    for path in added:
        skill = _skill_from_path(path)
        skill_actions.setdefault(skill, set()).add("added")

    for path in modified:
        skill = _skill_from_path(path)
        skill_actions.setdefault(skill, set()).add("modified")

    for path in deleted:
        skill = _skill_from_path(path)
        skill_actions.setdefault(skill, set()).add("deleted")

    result: dict[str, dict] = {}
    for skill, actions in skill_actions.items():
        category = _find_category(source_root, skill)

        # 决定主 action
        if actions == {"added"}:
            action = "create"
        elif actions == {"deleted"}:
            action = "delete"
        elif actions == {"modified"} or actions == {"added", "modified"}:
            action = "update"
        elif actions == {"added", "deleted"}:
            # 文件先删除后新增 → 视为 update
            action = "update"
        else:
            action = "update"

        info: dict = {"action": action, "category": category}

        # 收集文件列表
        if action == "create":
            info["files"] = sorted(
                p for p in added if _skill_from_path(p) == skill
            )
            # 计算总大小
            skill_dir = _find_skill_dir(source_root, skill)
            if skill_dir:
                total = 0
                for f in info["files"]:
                    fp = skill_dir / f
                    if fp.exists():
                        total += fp.stat().st_size
                # Also include non-SKILL.md existing files for new skills
                if skill_dir.exists():
                    for subf in skill_dir.rglob("*"):
                        if subf.is_file():
                            rel = subf.relative_to(skill_dir)
                            if str(rel) not in info["files"]:
                                info["files"].append(str(rel))
                # Recalculate full size
                total = 0
                for f in info["files"]:
                    fp = source_root / category / skill / f
                    if fp.exists():
                        total += fp.stat().st_size
                info["size_bytes"] = total

        elif action == "update":
            changed = [p for p in modified if _skill_from_path(p) == skill]
            info["changed_files"] = sorted(changed)
            # 粗略估计 diff 大小
            diff_total = 0
            skill_dir = _find_skill_dir(source_root, skill)
            old_dir = None  # baseline files
            if skill_dir:
                for cf in changed:
                    fp = skill_dir / cf
                    if fp.exists():
                        diff_total += fp.stat().st_size
            info["diff_bytes"] = diff_total

        elif action == "delete":
            info["files"] = sorted(
                p for p in deleted if _skill_from_path(p) == skill
            )

        result[skill] = info

    return result


def _skill_from_path(relpath: str) -> str:
    """从相对路径提取 skill 名称。
    'creative/humanizer/SKILL.md' → 'humanizer'
    """
    parts = Path(relpath).parts
    if len(parts) >= 2:
        return parts[1]  # parts[0]=category, parts[1]=skill_name
    return parts[0]


def _find_category(root: Path, skill_name: str) -> str:
    """在 root 目录下查找 skill 所属的 category。"""
    if not root.exists():
        return "unknown"
    for cat_dir in sorted(root.iterdir()):
        if cat_dir.is_dir() and (cat_dir / skill_name).exists():
            return cat_dir.name
    return "unknown"


def _find_skill_dir(root: Path, skill_name: str) -> Path | None:
    """查找 skill 目录路径。"""
    for cat_dir in sorted(root.iterdir()):
        if cat_dir.is_dir():
            skill_dir = cat_dir / skill_name
            if skill_dir.exists():
                return skill_dir
    return None

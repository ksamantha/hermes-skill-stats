# Hermes Skill Stats — 架构设计

## 1. 总体架构

```
┌─────────────────────────────────────────────────────┐
│                    用户 (CLI)                         │
│   hss snapshot | hss stats | hss info | hss list    │
└──────────┬──────────────────────────────────────────┘
           │
┌──────────▼──────────────────────────────────────────┐
│                   src/cli.py                          │
│             (argparse 命令路由)                        │
└──┬──────────┬──────────┬──────────┬─────────────────┘
   │          │          │          │
   ▼          ▼          ▼          ▼
┌──────┐ ┌──────┐ ┌──────┐ ┌──────────┐
│snap- │ │stats │ │info  │ │manifest  │
│shot  │ │      │ │      │ │          │
└──┬───┘ └──┬───┘ └──┬───┘ └────┬─────┘
   │        │        │          │
   ▼        ▼        ▼          ▼
┌──────────────────────────────────────┐
│             src/git.py               │
│     (git log / diff / commit)         │
└──────────────────────────────────────┘
          │
          ▼
┌──────────────────────────────────────┐
│           Git Repository              │
│    data/skills/  (skill 镜像)         │
│    data/skills_manifest.json         │
└──────────────────────────────────────┘
          ▲
          │  读取
┌──────────────────────────────────────┐
│    ~/.hermes/skills/  (源目录)        │
└──────────────────────────────────────┘
```

**核心原则**：
- **单向镜像**：`~/.hermes/skills/` → `data/skills/`，只读源、只写目标
- **Git 是数据库**：不引入 SQLite，所有历史查询走 `git log`
- **内容哈希驱动**：用 SHA256 而非 mtime 判断文件变更
- **模块化分层**：每个子命令独立模块，共享 `git.py` 和 `manifest.py`

---

## 2. 模块设计

### 2.1 `src/cli.py` — 入口 & 命令路由

```python
# 职责：argparse 定义、子命令分发、--help、错误友好输出
# 依赖：snapshot, stats, info 模块
# 约 80 行

def main():
    parser = argparse.ArgumentParser(prog="hss")
    sub = parser.add_subparsers(dest="command")

    # hss snapshot [--init]
    snap = sub.add_parser("snapshot")
    snap.add_argument("--init", action="store_true")

    # hss stats [--skill X] [--category X] [--since X] [--top N]
    stat = sub.add_parser("stats")
    stat.add_argument("--skill")
    stat.add_argument("--category")
    stat.add_argument("--since")
    stat.add_argument("--top", type=int)

    # hss info <skill-name>
    info = sub.add_parser("info")
    info.add_argument("name")

    # hss list [--category X] [--source bundled|user] [--modified] [--sort-by X]
    lst = sub.add_parser("list")
    lst.add_argument("--category")
    lst.add_argument("--source")
    lst.add_argument("--modified", action="store_true")
    lst.add_argument("--sort-by", default="name")

    args = parser.parse_args()
    # ... dispatch
```

**设计决策**：不使用 Click/Typer 等第三方库，保持零依赖（标准库 only），与 Hermes 自身风格一致。

---

### 2.2 `src/snapshot.py` — 快照引擎

```python
# 职责：
#   1. 扫描 ~/.hermes/skills/ 构建文件树哈希字典
#   2. 扫描 data/skills/ 构建基线哈希字典
#   3. 执行树级 diff（新增/修改/删除/可能重命名）
#   4. 将源拷贝到 data/skills/
#   5. 生成 commit message
#   6. 调用 git.commit()
#   7. 更新 manifest
# 约 150 行

def snapshot(init: bool = False) -> SnapshotResult:
    """执行一次快照。init=True 表示首次基线构建。"""
    ...

class SnapshotResult:
    added: list[str]      # 新增的 skill 名称列表
    modified: list[str]   # 修改的 skill 名称列表
    deleted: list[str]    # 删除的 skill 名称列表
    renamed: list[tuple[str, str]]  # 可能的重命名 (old, new)
    commit_hash: str | None
```

**关键算法 — 树级 diff**：

```python
def build_tree_hash(root: Path) -> dict[str, str]:
    """递归遍历目录，返回 {相对路径: SHA256}。"""
    result = {}
    for f in root.rglob("*"):
        if f.is_file() and ".git" not in f.parts:
            rel = f.relative_to(root)
            result[str(rel)] = hashlib.sha256(f.read_bytes()).hexdigest()
    return result

def diff_trees(
    source: dict[str, str],
    baseline: dict[str, str]
) -> tuple[set[str], set[str], set[str]]:
    """返回 (added_keys, modified_keys, deleted_keys)。"""
    source_keys = set(source)
    base_keys = set(baseline)
    added = source_keys - base_keys
    deleted = base_keys - source_keys
    modified = {
        k for k in source_keys & base_keys
        if source[k] != baseline[k]
    }
    return added, modified, deleted
```

**重命名启发式**：

```python
def detect_renames(
    deleted_skills: list[str],  # 如 ["old-name"]
    added_skills: list[str],    # 如 ["new-name"]
    source_root: Path,
    threshold: float = 0.8
) -> list[tuple[str, str]]:
    """对每对 (deleted, added)，比较 SKILL.md 相似度。"""
    # 只比较同一分类下的 skill（减少组合爆炸）
    # 相似度用 difflib.SequenceMatcher
    ...
```

---

### 2.3 `src/stats.py` — 统计引擎

```python
# 职责：
#   1. 解析 git log 提取每个 skill 的操作历史
#   2. 聚合统计（按 skill / 按分类 / 全局）
#   3. 表格化输出
# 约 120 行

@dataclass
class SkillStats:
    name: str
    category: str
    source: str           # "bundled" | "bundled(modified)" | "user-created"
    created_at: datetime | None
    last_updated: datetime | None
    creates: int
    updates: int
    deletes: int
    total_commits: int

def compute_stats(
    skill_name: str | None = None,
    category: str | None = None,
    since: datetime | None = None,
) -> list[SkillStats]:
    ...
```

**统计计算算法**：

```python
def parse_git_log(skill_path: str) -> list[CommitInfo]:
    """对 data/skills/<skill>/ 执行 git log --follow --format=..."""
    # 输出示例：
    # 2026-05-01T18:45:00|e4f5g6h|Fix TCO formula
    # 2026-04-30T10:22:00|c3d4e5f|Add section
    # ...
    output = git.run([
        "log", "--follow", "--format=%aI|%h|%s",
        "--", f"data/skills/{skill_path}/"
    ])
    return [CommitInfo.from_line(l) for l in output.splitlines()]

def classify_commits(commits: list[CommitInfo]) -> tuple[int, int, int]:
    """根据 commit message 分类：创建 / 更新 / 删除。"""
    creates = sum(1 for c in commits if "Created:" in c.subject)
    deletes = sum(1 for c in commits if "Deleted:" in c.subject)
    updates = len(commits) - creates - deletes
    return creates, updates, deletes
```

**表格渲染**：自带 Unicode 边框表格（不使用 tabulate 等第三方库），手动处理 CJK 字符宽度：

```python
import unicodedata

def display_width(s: str) -> int:
    """计算字符串的终端显示宽度（CJK 字符占 2 列）。"""
    w = 0
    for ch in s:
        w += 2 if unicodedata.east_asian_width(ch) in "FW" else 1
    return w
```

---

### 2.4 `src/info.py` — Skill 详情

```python
# 职责：
#   1. 解析 SKILL.md 的 YAML frontmatter
#   2. 统计文件大小（主文件 + 附属文件）
#   3. 查询 git 历史
#   4. 格式化输出为结构化面板
# 约 100 行

def skill_info(name: str) -> str:
    """返回格式化的 Skill 详情字符串。"""
    # 1. 定位 SKILL.md 路径
    skill_path = resolve_skill_path(name)  # 从 manifest 查

    # 2. 解析 frontmatter
    fm, body = parse_frontmatter(skill_path / "SKILL.md")

    # 3. 统计文件
    files = list(skill_path.rglob("*"))
    total_size = sum(f.stat().st_size for f in files if f.is_file())

    # 4. 查 git 历史
    stats = compute_stats(skill_name=name)

    # 5. 最近变更
    recent = get_recent_commits(name, limit=10)

    # 6. 渲染输出
    return render_info_panel(fm, stats, files, recent, total_size)
```

**YAML 解析容错**：

```python
def parse_frontmatter(path: Path) -> tuple[dict, str]:
    content = path.read_text()
    if not content.startswith("---"):
        return {}, content
    # 找第二个 ---
    m = re.search(r"\n---\s*\n", content[3:])
    if not m:
        return {}, content
    fm_text = content[3:3 + m.start()]
    body = content[3 + m.end():]
    try:
        fm = yaml.safe_load(fm_text) or {}
    except yaml.YAMLError:
        fm = {"_parse_error": True}
    return fm, body
```

---

### 2.5 `src/manifest.py` — 清单管理

```python
# 职责：
#   1. 读取/写入 data/skills_manifest.json
#   2. 快速查询 skill 的 category / source / hash
#   3. 初始化时解析 .bundled_manifest
# 约 80 行

MANIFEST_PATH = Path("data/skills_manifest.json")

@dataclass
class SkillEntry:
    name: str
    category: str
    source: str           # "bundled" | "bundled(modified)" | "user-created"
    bundled_hash: str | None  # 来自 .bundled_manifest 的 MD5
    current_hash: str | None  # SKILL.md 的当前 SHA256
    first_seen: str | None
    last_seen: str | None

def load_manifest() -> dict[str, SkillEntry]: ...
def save_manifest(entries: dict[str, SkillEntry]): ...
def build_manifest(skills_root: Path, bundled: dict[str, str]) -> dict[str, SkillEntry]: ...
```

**Manifest 用途**：避免每次命令都扫描整个 skills 目录（尤其是 `hss list` 和 `hss info`）。

---

### 2.6 `src/git.py` — Git 操作封装

```python
# 职责：
#   1. run() - 执行 git 命令，返回 (stdout, stderr, returncode)
#   2. init() - 初始化仓库
#   3. commit() - 生成 commit
#   4. 错误处理 - Git 不可用 / 仓库损坏 / 权限问题
# 约 60 行

import subprocess

REPO_ROOT = Path(__file__).resolve().parent.parent  # hermes-skill-stats/

def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git"] + args,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

def commit(message: str, files: list[str] | None = None) -> str | None:
    """Stage + commit。返回 commit hash，失败返回 None。"""
    ...

def is_clean() -> bool:
    """检查工作区是否有未提交变更。"""
    ...
```

---

## 3. 数据流

### 3.1 快照流程

```
用户运行 hss snapshot
        │
        ▼
┌──────────────────┐
│ 1. 扫描源目录     │  ~/.hermes/skills/ → tree_hash_dict
│    build_tree()   │
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 2. 读取基线       │  data/skills/ (git HEAD) → tree_hash_dict
│    build_tree()   │  首次运行基线为空
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 3. 树级 diff     │  added / modified / deleted
│    diff_trees()   │  提取 skill 层级变更
└────────┬─────────┘
         │
         ▼
    ┌────┴────┐
    │ 有变更？ │──No──▶ 输出 "No changes." → 结束
    └────┬────┘
         │Yes
         ▼
┌──────────────────┐
│ 4. 检测重命名     │  对 (deleted, added) 对计算相似度
│    detect_rename()│
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 5. 同步文件       │  rsync/拷贝：源 → data/skills/
│    sync_files()   │
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 6. 生成 commit    │  描述性 message，包含 skill 名
│     message       │
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 7. git add +      │  git add data/skills/ && git commit
│    commit         │
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 8. 更新 manifest  │  更新 hash / last_seen
│    update_manifest│
└────────┬─────────┘
         ▼
       输出摘要
```

### 3.2 统计查询流程

```
用户运行 hss stats [--skill X]
        │
        ▼
┌──────────────────┐
│ 确定查询范围      │  --skill → 单 skill
│                   │  默认 → 全部
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 读取 manifest     │  获取 skill → category 映射
│                   │  加载 source 信息
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 遍历目标 skill    │  对每个 skill 路径执行 git log
│                   │  解析 commit 分类为 创建/更新/删除
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 聚合 + 排序       │  按分类聚合 / 按更新次数排序
└────────┬─────────┘
         ▼
┌──────────────────┐
│ 格式化为表格      │  Unicode 边框，CJK 宽度适配
└────────┬─────────┘
         ▼
       输出
```

---

## 4. 项目文件结构

```
hermes-skill-stats/
│
├── README.md                     # 项目说明、安装、快速开始
├── FEASIBILITY.md                # 可行性分析
├── REQUIREMENTS.md               # 需求说明
├── DESIGN.md                     # 本文件
├── pyproject.toml                # 项目配置 + 依赖声明
│
├── src/                          # 源代码
│   ├── __init__.py
│   ├── cli.py                    # 命令路由（~80 行）
│   ├── snapshot.py               # 快照引擎（~150 行）
│   ├── stats.py                  # 统计引擎（~120 行）
│   ├── info.py                   # Skill 详情（~100 行）
│   ├── manifest.py               # 清单管理（~80 行）
│   ├── git.py                    # Git 封装（~60 行）
│   └── diff.py                   # 树级 diff（~50 行）
│
├── data/                         # ⚠️ 由 Git 追踪
│   ├── skills/                   # ~/.hermes/skills/ 的镜像
│   │   └── ...                   # (由 hss snapshot 填充)
│   └── skills_manifest.json      # 快速索引
│
├── tests/                        # 测试
│   ├── __init__.py
│   ├── test_snapshot.py
│   ├── test_stats.py
│   ├── test_diff.py
│   └── fixtures/                 # 测试用的 mock skill 目录
│       └── ...
│
├── scripts/                      # 辅助脚本
│   └── install.sh                # 安装为系统命令（软链接或 PATH）
│
└── .gitignore
    __pycache__/
    *.pyc
    .venv/
    .pytest_cache/
```

---

## 5. 关键设计决策

### 5.1 为什么不用 SQLite？

| 方案 | 存储 | 查询 | 备份 | 复杂度 |
|------|------|------|------|--------|
| SQLite | 额外数据库文件 | SQL | 需单独备份 | 高 |
| **Git log** ✅ | 复用 Git 仓库 | `git log` 子命令 | Git 自带 | 低 |

Git log 天然适合"文件变更历史"这个场景。`git log --follow -- data/skills/<skill>/` 直接给出操作序列。

### 5.2 为什么是内容哈希而非 mtime？

- `git clone` / `rsync` / 批量操作会重置 mtime
- 内容哈希能精确判断"文件真的变了吗"
- 性能：对 800 个文件做 SHA256 < 0.5s（实测约 50ms）

### 5.3 Commit message 约定

| 变更类型 | Message 格式 | 示例 |
|----------|-------------|------|
| 新建 | `✨ Created: <skill-name>` | `✨ Created: aws-msp-checkpoint-prep` |
| 修改 | `🔄 Updated: <skill1>, <skill2>` | `🔄 Updated: humanizer (2 files changed)` |
| 删除 | `🗑️  Deleted: <skill-name>` | `🗑️  Deleted: old-skill` |
| 初始基线 | `📸 Initial baseline: N skills` | `📸 Initial baseline: 88 skills (83 bundled, 5 user)` |
| 混合 | 多行 message | 每行一个变更 |

这套约定使统计引擎能直接通过解析 commit message 分类操作类型。

### 5.4 零外部依赖

```
标准库 only:
  - argparse      CLI
  - subprocess    git 调用
  - pathlib       路径操作
  - hashlib       文件哈希
  - yaml          frontmatter 解析（Python 3.11+ 无内建 YAML）
  - json          manifest 读写
  - dataclasses   数据结构
  - difflib       重命名检测
  - unicodedata   CJK 宽度
```

唯一的问题：Python 标准库不含 YAML 解析器。在实际实现时有两种选择：
- **A**：添加 `pyyaml` 依赖（最省事）
- **B**：手写微型 YAML 解析器（只解析 flat key-value，够用）

考虑到 SKILL.md 的 frontmatter 结构简单（全是 `key: value`，无嵌套映射/列表），方案 B 可行。如果 users 修改了 YAML 结构（添加嵌套），降级为无法解析该字段——不影响主流程。

**决定**：当前 `pyproject.toml` 中不声明依赖。如果 SKILL.md frontmatter 复杂性增加，再引入 `pyyaml`。

---

## 6. 错误处理策略

| 错误场景 | 处理方式 |
|----------|---------|
| Git 未安装 | 启动时检测，友好提示 "git not found" |
| 仓库未初始化 | `hss snapshot` 自动 `git init`（首次） |
| 源目录不存在 | 友好提示，不崩溃 |
| SKILL.md 缺少 frontmatter | info 命令显示 "No metadata"，不影响 stats |
| YAML 解析失败 | 降级显示，标注 "⚠ parse error" |
| Git 操作失败 | 输出 stderr，不阻塞后续操作 |
| 权限不足 | 捕获 PermissionError，提示用户 |

---

## 7. 测试策略

```
tests/
├── test_diff.py       # 单元测试：tree_hash、diff、rename 检测
├── test_stats.py      # 单元测试：commit 分类、聚合逻辑
├── test_snapshot.py   # 集成测试：完整快照流程（用 fixtures/）
└── fixtures/
    ├── source/        # 模拟 ~/.hermes/skills/ 结构
    └── bundled_manifest.txt
```

**测试覆盖目标**：
- `diff.py`：100%（纯函数，无副作用）
- `stats.py`：核心分类逻辑 100%
- `snapshot.py`：关键路径 80%（含文件 I/O）
- `info.py`：frontmatter 解析边界情况

---

## 8. 版本规划

| 版本 | 内容 | 预计代码量 |
|------|------|-----------|
| v0.1.0 | snapshot --init + snapshot | ~300 行 |
| v0.2.0 | stats + info + list | ~500 行 |
| v0.3.0 | watch 模式 + 重命名检测 | ~600 行 |
| v1.0.0 | 文档完善 + 测试 80%+ | ~600 行 + 测试 |

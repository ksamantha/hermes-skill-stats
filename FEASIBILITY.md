# Hermes Skill Stats — 可行性分析

> 目标：统计 `~/.hermes/skills/` 下每个 Skill 的创建、删除、更新次数，并查看每个 Skill 的详细信息。

---

## 1. 现状分析

### 1.1 Skills 存储结构

```
~/.hermes/skills/
├── .bundled_manifest          # 83 个内置 Skill 的 MD5 清单
├── <category>/
│   └── <skill-name>/
│       ├── SKILL.md           # 核心文件（YAML frontmatter + Markdown body）
│       ├── references/        # 参考文档
│       ├── templates/         # 模板文件
│       ├── scripts/           # 脚本
│       └── assets/            # 资源文件
```

**当前统计**（截至分析时）：
| 项目 | 数量 |
|------|------|
| SKILL.md 文件 | **88** 个 |
| 内置 Skill（bundled） | **83** 个 |
| 用户自建 Skill | **5** 个 |
| 顶级分类 | ~20 个 |

### 1.2 现有可用的元数据源

| 数据源 | 内容 | 局限 |
|--------|------|------|
| `.bundled_manifest` | `name:md5` 键值对，83 条 | 只有内置 Skill 的初始哈希 |
| SKILL.md frontmatter | `name`, `description`, `version`, `author`, `license`, `metadata` | 只有当前状态，无历史 |
| 文件系统 mtime | 最后修改时间 | 不精确，可能被 git clone / 批量操作覆盖 |
| Hermes 对话历史 | `skill_manage` 操作记录 | 分散在大量 session 中，检索困难 |

### 1.3 核心矛盾

**没有历史记录。** 当前 Skills 目录从未被 git 追踪，Hermes Agent 也没有内建的 Skill 操作日志。我们**只能从今天开始向前追踪**，无法回溯过去的确切操作次数。

---

## 2. 方案对比

### 方案 A：Git 快照追踪（✅ 推荐）

**原理**：将 `~/.hermes/skills/` 的内容镜像到项目仓库中，定期运行 `hss snapshot` 对比并提交变更。通过 `git log` 解析每个 Skill 的创建/修改/删除历史。

**优点**：
- 完整的历史记录（从初始化起）
- Git 自动处理 diff、commit message、时间戳
- 标准工具链，可与其他 Git 工具集成
- 不侵入 Hermes Agent 运行

**缺点**：
- 需要定时/手动触发快照（非实时）
- 无法回溯快照开启前的历史
- 需要额外存储镜像副本

**核心工作量**：~300 行 Python（snapshot + stats + CLI）

### 方案 B：inotify 实时监听

**原理**：使用 Linux inotify API 监听 `~/.hermes/skills/` 的文件变更事件，实时记录操作日志到 SQLite。

**优点**：
- 实时性最强
- 不依赖定时触发

**缺点**：
- 需要后台常驻进程
- inotify 在 WSL 环境下有限制（无法监听 Windows 侧文件系统变更）
- 大量小事件需要聚合（一次 `skill_manage` 可能触发多次文件写入）
- 进程崩溃会丢失事件
- **复杂度高，维护成本大**

### 方案 C：Hermes Hook 注入

**原理**：通过 Hermes Agent 的 hooks 机制或 skill manager 扩展点拦截 `skill_manage` 调用。

**优点**：
- 最精确（直接捕获操作意图）

**缺点**：
- Hermes Agent 当前 **没有 skill 操作 hook**（`hooks/` 目录为空，无可用的 hook 规范）
- 需要修改 Hermes Agent 源码
- 跟随 Hermes 版本升级可能失效
- **不可行，除非 Hermes 未来支持**

### 方案 D：对话历史解析

**原理**：通过 `session_search` 回溯所有包含 `skill_manage` 操作的 session。

**优点**：
- 可回溯部分历史

**缺点**：
- 解析自然语言不可靠
- session 数量多，成本高
- 只能找到"被对话记录"的操作，不完整
- **不推荐作为主要方案**

---

## 3. 方案 A 详细设计

### 3.1 初始基线构建

首次运行 `hss snapshot --init` 时：

1. 扫描 `~/.hermes/skills/` 下所有 `SKILL.md` 文件
2. 计算每个 Skill 目录的文件树哈希
3. 与 `.bundled_manifest` 交叉比对：
   - `manifest 有，hash 一致` → **bundled（未修改）**
   - `manifest 有，hash 不一致` → **bundled（已修改）⭐**
   - `manifest 无` → **user-created ⭐**
4. 将整个 skills 树拷贝到 `data/skills/`，产生初始 commit

> ⭐ 标记的差异点会在初始 commit message 中详细列出。

### 3.2 增量快照

`hss snapshot`（后续运行）：

1. 重新扫描 `~/.hermes/skills/`
2. 与 `data/skills/`（即上次 commit 状态）逐文件对比
3. 检测三类变更：
   - **新增 Skill**：目录在 current 中存在，在 baseline 中不存在
   - **修改 Skill**：目录在两处都存在，但文件内容不同
   - **删除 Skill**：目录在 baseline 中存在，在 current 中不存在
4. 更新 `data/skills/`，生成描述性 commit message
5. 输出变更摘要

### 3.3 统计计算

```
hss stats [--skill <name>] [--since <date>] [--category <cat>]
```

从 git log 解析：

```python
for commit in git_log("data/skills/<name>/"):
    if is_creation(commit):    creates += 1
    elif is_deletion(commit):  deletes += 1
    else:                      updates += 1
```

### 3.4 详细信息查看

```
hss info <skill-name>
```

输出：
- 基本信息：name, description, version, author, license, category
- 标签：tags, related_skills
- 文件统计：SKILL.md 大小、附属文件数、总大小
- 操作历史：创建时间、最后更新时间、创建/更新/删除次数
- 来源：bundled / bundled(modified) / user-created

---

## 4. 风险与限制

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| **Skill 重命名** | 被识别为"删除旧 + 创建新"，丢失连续性 | `hss snapshot` 启发式检测（相似度 > 80% 提示可能重命名） |
| **Skill 跨分类移动** | 同上 | 同上 |
| **快照间隔内多次修改** | 合并为一次 commit，丢失中间状态 | 提高快照频率；或开启 `hss watch` |
| **WSL 文件系统延迟** | Windows 侧文件的 mtime/inotify 不可靠 | 所有 Skill 在 WSL 侧 `~/.hermes/` 下，不受影响 |
| **并发冲突** | `skill_manage` 和 `hss snapshot` 同时运行 | 快照时间 < 1s，概率极低；可加文件锁 |
| **Git 仓库膨胀** | 大量 Skill 文件多次修改导致 repo 变大 | `git gc` 定期清理；Skill 文件一般是文本，增长可控 |

---

## 5. 结论

**方案 A（Git 快照追踪）是唯一可行的方案。**

- ✅ 技术上完全可行
- ✅ 不依赖 Hermes Agent 内部修改
- ✅ 用标准 Git 工具链，维护成本低
- ✅ 可以立即开始实施
- ⚠️ 无法回溯快照前的历史（但可以通过 bundled manifest 提供初始基线洞察）
- ⚠️ 非实时（需要手动或 cron 触发快照）

**推荐实施路线**：
1. 创建项目骨架，git init
2. 实现 `hss snapshot --init`（初始基线）
3. 实现 `hss stats`（统计查询）
4. 实现 `hss info`（详细信息）
5. 实现 `hss snapshot`（增量快照）
6. 可选：`hss watch`（实时监听）+ cron 自动快照

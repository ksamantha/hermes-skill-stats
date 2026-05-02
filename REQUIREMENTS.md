# Hermes Skill Stats — 项目需求说明

## 项目概述

**项目名称**：Hermes Skill Stats（简称 `hss`）

**一句话描述**：对 Hermes Agent 的 Skills 进行变更追踪、统计分析、详情查看的命令行工具。

**核心价值**：填补 Hermes Agent 当前没有 Skill 操作审计能力的空白，让用户了解每个 Skill 的生命周期（何时创建、修改了几次、是否被删除过）。

---

## 功能需求

### F1：初始基线构建（`hss snapshot --init`）

**触发条件**：用户首次运行该命令。

**行为**：
1. 扫描 `~/.hermes/skills/` 下所有 Skill 目录
2. 将完整目录树拷贝到项目 `data/skills/`
3. 解析 `.bundled_manifest`，交叉比对当前文件哈希
4. 在 Git commit message 中标注：
   - 哪些是 bundled（未修改）的 Skill
   - 哪些是 bundled 但已修改的 Skill
   - 哪些是用户自建的 Skill
5. 生成 `data/skills_manifest.json` 作为快速索引

**输出示例**：
```
📸 Initial baseline snapshot
   83 bundled skills (5 modified)
   5 user-created skills
   88 total skills
   Commit: a1b2c3d
```

**验收标准**：
- [ ] `data/skills/` 与 `~/.hermes/skills/` 内容完全一致（除 `.git` 目录）
- [ ] commit message 包含完整的变更分类
- [ ] `data/skills_manifest.json` 生成正确

---

### F2：增量快照（`hss snapshot`）

**触发条件**：初始基线建立后，用户手动或 cron 触发。

**行为**：
1. 重新扫描 `~/.hermes/skills/`
2. 与 `data/skills/`（Git HEAD 状态）逐文件对比
3. 识别三类变更并生成列表
4. 更新 `data/skills/` 以匹配当前状态
5. Git commit 并输出变更摘要
6. 更新 `data/skills_manifest.json`

**输出示例**：
```
📸 Snapshot @ 2026-05-02 14:30:00
   ✨ Created: my-new-skill (productivity)
   🔄 Updated: aws-msp-case-study-writing (1 file changed)
   🗑️  Deleted: old-unused-skill
   Commit: e4f5g6h
```

**特殊处理**：
- **无变更**：输出 "No changes detected." 且不产生 commit
- **重命名启发式**：若一个 Skill 消失、另一个新增且 SKILL.md 内容相似度 > 80%，提示 "⚠ Possible rename detected: A → B"

**验收标准**：
- [ ] 正确检测所有文件级变更（内容模式 + 哈希双重验证）
- [ ] 能区分文件内容修改 vs 仅有 mtime 变化的假修改
- [ ] 无变更时不产生空 commit
- [ ] 重命名启发式能正确提示

---

### F3：统计概览（`hss stats`）

**子命令**：
```bash
hss stats                          # 全局统计概览
hss stats --skill <name>           # 单个 Skill 统计
hss stats --category <cat>         # 按分类统计
hss stats --since 2026-04-01       # 时间范围过滤
hss stats --top 10                 # Top N 最活跃 Skill
```

**全局输出示例**：
```
┌─────────────────────────┬────────┬────────┬────────┬──────────┐
│ Category                │ Skills │ Creates│ Updates│ Deletes  │
├─────────────────────────┼────────┼────────┼────────┼──────────┤
│ creative                │     18 │      2 │     15 │      0   │
│ software-development    │     10 │      1 │      8 │      0   │
│ productivity            │      9 │      1 │      5 │      0   │
│ research                │      7 │      4 │     12 │      1   │
│ mlops                   │     13 │      0 │      3 │      0   │
│ ...                     │    ... │    ... │    ... │    ...   │
├─────────────────────────┼────────┼────────┼────────┼──────────┤
│ TOTAL                   │     88 │      8 │     43 │      1   │
└─────────────────────────┴────────┴────────┴────────┴──────────┘
```

**单个 Skill 输出示例**：
```
Skill: aws-msp-case-study-writing
  Category:    research
  Source:      user-created
  Created:     2026-04-15 10:22:00
  Last update: 2026-05-01 18:45:00
  Creates:     1
  Updates:     7
  Deletes:     0
  Commits:     8
```

**验收标准**：
- [ ] 表格对齐，中文/英文混合宽度正确处理
- [ ] 数字准确，与 `git log` 一致
- [ ] 排序功能正常

---

### F4：详细信息（`hss info <skill-name>`）

**行为**：
解析指定 Skill 的 `SKILL.md` 前端元数据，结合 Git 历史展示完整信息。

**输出**：
```
╔═══════════════════════════════════════════╗
║  Skill: aws-msp-case-study-writing       ║
╚═══════════════════════════════════════════╝

📋 Metadata
  Name:         aws-msp-case-study-writing
  Description:  Write and refine AWS MSP certification case study content...
  Version:      1.0.0
  Author:       Hermes Agent
  License:      MIT
  Category:     research
  Tags:         [aws, msp, case-study, writing, certification]
  Related:      [aws-msp-checkpoint-prep, pdf-image-text-edit]

📊 Statistics
  Source:       user-created
  Created:      2026-04-15 10:22:00
  Last update:  2026-05-01 18:45:00
  Creates:      1   Updates: 7   Deletes: 0

📁 Files
  SKILL.md:     4,523 bytes
  references/:  3 files (12,400 bytes)
  templates/:   0 files
  scripts/:     0 files
  Total:        4 files, 16,923 bytes

📜 Recent Changes
  2026-05-01  e4f5g6h  Fix TCO calculation formula
  2026-04-30  c3d4e5f  Add section about EDP discount handling
  2026-04-28  b2c3d4e  Update case study template structure
```

**验收标准**：
- [ ] YAML frontmatter 解析容错（缺失字段用 `-` 占位）
- [ ] 文件大小显示人类可读格式（B/KB/MB）
- [ ] 最近变更列表最多显示 10 条

---

### F5：Skill 列表（`hss list`）

```bash
hss list                           # 全部列表
hss list --category creative       # 按分类过滤
hss list --source user             # bundled / user-created 过滤
hss list --modified                # 仅显示被修改过的 bundled skill
hss list --sort-by updates         # 按更新次数排序
```

**输出示例**：
```
Name                               Category         Source    Updates
aws-msp-case-study-writing         research         user           7
aws-msp-checkpoint-prep            research         user           5
hermes-api-server-integration      devops           user           3
humanizer                          creative         bundled(M)     2
...
```

**验收标准**：
- [ ] 过滤和排序功能正确
- [ ] `bundled(M)` 标记只对 hash 变化的内置 Skill 显示

---

### F6：（可选）实时监听（`hss watch`）

**行为**：
使用 inotify 监听 `~/.hermes/skills/`，检测到变更后自动运行增量快照。

**适用条件**：
- Linux 环境（WSL2 支持）
- `pip install inotify`（Python `inotify_simple` 或 `watchdog`）

**优先级**：P2（后续迭代）

---

## 非功能需求

### N1：性能
- 初始快照（88 个 Skill，~800 个文件）：< 2 秒
- 增量快照（无变更检测）：< 0.5 秒
- `hss stats`：< 0.5 秒
- `hss info`：< 0.3 秒

### N2：可靠性
- 文件操作异常（权限不足、磁盘满）有友好错误提示
- SKILL.md YAML 解析错误不中断整体流程
- Git 操作失败有重试和回滚机制

### N3：兼容性
- Python 3.10+
- Linux（WSL2 已验证）/ macOS
- 不依赖 Hermes Agent 运行状态

### N4：可维护性
- 代码行数：~500 行 Python（核心逻辑）
- 无外部数据库依赖（纯 Git + 文件系统）
- 单一入口命令 `hss`

---

## 使用场景

| 场景 | 命令 |
|------|------|
| 首次安装，建立基线 | `hss snapshot --init` |
| 每次操作 Skill 后记录 | `hss snapshot` |
| 查看全局变化趋势 | `hss stats` |
| 查看哪个 Skill 改动最频繁 | `hss stats --top 10` |
| 查看某个 Skill 的完整档案 | `hss info aws-msp-case-study-writing` |
| 列出所有用户自建 Skill | `hss list --source user` |
| 检查哪些内置 Skill 被修改了 | `hss list --modified` |
| 设置 cron 自动快照 | `*/30 * * * * cd ~/workspace/hermes-skill-stats && hss snapshot` |

---

## 里程碑

| 阶段 | 内容 | 预计产出 |
|------|------|----------|
| M1 | 项目骨架 + FEASIBILITY + REQUIREMENTS + DESIGN | 本文档 |
| M2 | 核心引擎：snapshot + manifest 解析 | `src/snapshot.py` |
| M3 | 统计引擎 + CLI 基础命令 | `src/stats.py` + `src/cli.py` |
| M4 | 完整 CLI + info/list 命令 | 可发布的 v0.2.0 |
| M5 | 可选功能：watch + cron 集成 | v0.3.0 |

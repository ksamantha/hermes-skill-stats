# Hermes Skill Stats — 项目需求说明

## 项目概述

**项目名称**：Hermes Skill Stats（简称 `hss`）

**一句话描述**：对 Hermes Agent 的 Skills 进行变更追踪、统计分析、详情查看的 CLI 工具 + Web Dashboard。

**核心价值**：
1. **审计追溯**：填补 Hermes Agent 没有 Skill 操作历史的空白，追踪每个 Skill 的创建、修改、删除
2. **可视化洞察**：通过 Web Dashboard 直观查看统计、排名、趋势，无需记忆 CLI 命令
3. **Skill 浏览**：按分类浏览所有 Skill，查看完整文档内容（介绍、使用方法、场景等）

**用户角色**：单个开发者（本人使用），不涉及多用户/权限控制。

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
- `pip install watchdog`

**优先级**：P2（后续迭代）

---

## Web Dashboard 页面结构

```
http://127.0.0.1:8742/
│
├── /                              Dashboard 首页
│   ├── 统计卡片 (Skills / Creates / Updates / Deletes)
│   ├── 变更趋势图 (折线图: 7天/30天/90天)
│   ├── Top 10 最活跃 Skills 排名
│   ├── 分类分布图 (柱状图)
│   └── 最近变更列表
│
├── /skills                        Skill 分类列表页
│   ├── 搜索框 (名称 / description / tags)
│   ├── 分类标签筛选
│   ├── 来源筛选 (bundled / modified / user-created)
│   └── Skill 卡片列表 → 点击进入详情
│
├── /skills/<name>                 Skill 详情页
│   ├── 📖 文档内容 (SKILL.md 完整渲染)
│   ├── 📊 变更统计
│   ├── 📁 文件清单
│   └── 📜 变更时间线
│
└── /api/*                         JSON API (7 个端点)
```

---

## Web Dashboard 功能需求

### 设计理念

CLI 适合脚本/自动化场景，但浏览 Skills、查看趋势、阅读文档时，Web 界面体验远优于终端。Dashboard 定位为**只读可视化层**，数据由 CLI snapshot 引擎生成，Web 服务消费同一份 Git 仓库数据。两者共享 `data/` 目录，互不冲突。

```
hss snapshot (CLI)     hss serve (Web)
       │                      │
       ▼                      ▼
   data/skills/  ◀──共享──▶  JSON API
   (Git 仓库)               HTML 前端
```

**技术选型原则**：
- 后端：轻量 Web 框架，能提供 RESTful JSON API + 静态文件服务
- 前端：无构建工具，纯 HTML + CSS + 原生 JS，CDN 引入图表库
- Markdown 渲染：服务端渲染（Python），前端只负责展示 HTML
- 图表：轻量级 JS 图表库（CDN），用于趋势和分布图

---

### F7：Web 服务启动（`hss serve`）

**命令**：
```bash
hss serve                  # 默认 http://127.0.0.1:8742
hss serve --port 9090      # 自定义端口
hss serve --host 0.0.0.0   # 允许局域网访问（默认 127.0.0.1）
```

**行为**：
1. 启动本地 HTTP 服务器
2. 输出访问地址和 API 端点列表
3. `Ctrl+C` 优雅关闭

**输出示例**：
```
🚀 hss dashboard started at http://127.0.0.1:8742
   Dashboard:  http://127.0.0.1:8742/
   Skill List: http://127.0.0.1:8742/skills
   API:        http://127.0.0.1:8742/api/

   Press Ctrl+C to stop
```

**验收标准**：
- [ ] 启动后浏览器可访问 Dashboard
- [ ] 端口被占用时有友好提示并退出
- [ ] `Ctrl+C` 无残留进程

---

### F8：仪表板首页（Dashboard）

**路由**：`GET /`

**页面布局**：

```
┌─────────────────────────────────────────────────────┐
│  🛠️ Hermes Skill Stats                              │
│  最后更新: 2026-05-02 14:30 | 快照间隔: 30分钟       │
├──────────┬──────────┬──────────┬────────────────────┤
│  📦 88    │  ✨ 8     │  🔄 43   │  🗑️ 1             │
│  Skills  │  Creates │  Updates │  Deletes           │
│  Total   │  Total   │  Total   │  Total             │
├──────────┴──────────┴──────────┴────────────────────┤
│                                                      │
│  📈 变更趋势 (近30天)                                │
│  ┌──────────────────────────────────────────────┐   │
│  │         ▁▃▅▇▆█▅▃▂▁▁▂▄▆█▇▅▃▂▁                  │   │
│  │  ─── Creates  ─── Updates  ─── Deletes       │   │
│  └──────────────────────────────────────────────┘   │
│                                                      │
│  🏆 Top 10 最活跃 Skills        📊 分类分布         │
│  ┌──────────────────────┐  ┌──────────────────┐    │
│  │ 1. aws-msp-...  (7)  │  │ creative    ████  │    │
│  │ 2. aws-msp-...  (5)  │  │ soft-dev    ███   │    │
│  │ 3. hermes-api.. (3)  │  │ mlops       ███   │    │
│  │ ...                   │  │ ...               │    │
│  └──────────────────────┘  └──────────────────┘    │
│                                                      │
│  📋 最近变更 (Latest Commits)                        │
│  ┌──────────────────────────────────────────────┐   │
│  │ 2026-05-02  🔄 Updated humanizer             │   │
│  │ 2026-05-01  ✨ Created new-skill              │   │
│  │ 2026-04-30  🔄 Updated aws-msp (2 files)     │   │
│  └──────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────┘
```

**功能细节**：

| 组件 | 数据来源 | 交互 |
|------|----------|------|
| 统计卡片 (4个) | `git log` 全局聚合 | 静态展示 |
| 变更趋势图 | `git log --since=30.days` 按日聚合 | 折线图，可切换 7天/30天/90天 |
| Top 10 排名 | `git log` 按 Skill 聚合排序 | 点击名称跳转详情页 |
| 分类分布 | manifest 中 category 字段 | 柱状图/饼图 |
| 最近变更 | `git log --max-count=10` | 点击 commit hash 可展开 |

**验收标准**：
- [ ] 4 个统计卡片数字准确
- [ ] 趋势图正确反映每日变更次数
- [ ] 点击 Skill 名称能跳转到 `/skills/<name>`
- [ ] 页面加载时间 < 2 秒（88 个 Skill 规模）

---

### F9：Skill 分类列表页

**路由**：`GET /skills`

**页面布局**：

```
┌─────────────────────────────────────────────────────┐
│  📚 Skills Library                     [搜索框...]   │
│                                                      │
│  分类: [全部] creative  software-dev  productivity   │
│       research  mlops  devops  github  ...           │
│                                                      │
│  来源: [全部]  内置(未修改)  内置(已修改)  用户自建    │
│                                                      │
│  排序: 名称 ↓  更新次数  最后更新                     │
│                                                      │
├─────────────────────────────────────────────────────┤
│  分类: creative (18 skills)                          │
│                                                      │
│  ┌─────────────────────────────────────────────┐    │
│  │ 📄 architecture-diagram                     │    │
│  │    Dark-themed SVG architecture/cloud...     │    │
│  │    bundled(M) · 2 updates · 2026-04-28      │    │
│  │    Tags: architecture, svg, diagram         │    │
│  ├─────────────────────────────────────────────┤    │
│  │ 📄 ascii-art                                │    │
│  │    ASCII art: pyfiglet, cowsay, boxes...     │    │
│  │    bundled · 0 updates · never modified      │    │
│  │    Tags: ascii, art, terminal               │    │
│  ├─────────────────────────────────────────────┤    │
│  │ ...                                          │    │
│  └─────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────┘
```

**每项 Skill 卡片信息**：
- Skill 名称（可点击进入详情）
- Description 摘要（截断到 120 字符）
- 来源标记：`bundled` / `bundled(M)=已修改` / `user-created`
- 统计概要：更新次数、最后更新时间
- Tags 标签

**交互功能**：
- 🔍 搜索框：输入关键字实时过滤（匹配名称 + description + tags）
- 分类标签切换：点选分类立即过滤
- 来源过滤：三个单选按钮
- 排序切换：名称 / 更新次数 / 最后更新时间
- 全部在前端完成，无需请求后端

**验收标准**：
- [ ] 分类过滤即时响应（< 100ms）
- [ ] 搜索至少匹配名称和 description
- [ ] 点击 Skill 名称进入详情页
- [ ] 来源标记准确（bundled / bundled(M) / user-created）

---

### F10：Skill 详情页

**路由**：`GET /skills/<name>`

**页面布局**：

```
┌─────────────────────────────────────────────────────┐
│  ← 返回列表          Skill 详情                      │
│                                                      │
│  ┌──────────────────────────────────────────────┐   │
│  │                                              │   │
│  │  📄 aws-msp-case-study-writing               │   │
│  │  Write and refine AWS MSP certification...   │   │
│  │                                              │   │
│  │  ┌─────────┐ ┌─────────┐ ┌────────┐ ┌─────┐ │   │
│  │  │research │ │  v1.0.0 │ │ 7次更新│ │用户 │ │   │
│  │  │  分类   │ │  版本   │ │  修改  │ │自建 │ │   │
│  │  └─────────┘ └─────────┘ └────────┘ └─────┘ │   │
│  │                                              │   │
│  │  🏷️ Tags: aws  msp  case-study  writing     │   │
│  │  🔗 Related: aws-msp-checkpoint-prep         │   │
│  │                                              │   │
├──┼──────────────────────────────────────────────┼───┤
│  │                                              │   │
│  │  📖 文档内容 (SKILL.md)                      │   │
│  │  ┌──────────────────────────────────────┐   │   │
│  │  │                                      │   │   │
│  │  │  # AWS MSP Case Study Writing        │   │   │
│  │  │                                      │   │   │
│  │  │  ## Overview                         │   │   │
│  │  │  This skill helps write and refine   │   │   │
│  │  │  AWS MSP certification case study... │   │   │
│  │  │                                      │   │   │
│  │  │  ## When to Use                      │   │   │
│  │  │  - Writing new case studies          │   │   │
│  │  │  - Refining existing content         │   │   │
│  │  │  - ...                               │   │   │
│  │  │                                      │   │   │
│  │  │  ## Common Pitfalls                  │   │   │
│  │  │  1. ...                              │   │   │
│  │  │                                      │   │   │
│  │  └──────────────────────────────────────┘   │   │
│  │                                              │   │
├──┼──────────────────────────────────────────────┼───┤
│  │                                              │   │
│  │  📊 变更统计                                 │   │
│  │  ┌──────────────────────────────────────┐   │   │
│  │  │  Created:  2026-04-15                │   │   │
│  │  │  Updated:  7 times                   │   │   │
│  │  │  Deleted:  0 times                   │   │   │
│  │  │  Last:     2026-05-01 18:45          │   │   │
│  │  └──────────────────────────────────────┘   │   │
│  │                                              │   │
│  │  📁 文件清单                                 │   │
│  │  ┌──────────────────────────────────────┐   │   │
│  │  │  SKILL.md ............ 4,523 bytes    │   │   │
│  │  │  references/guide.md . 8,200 bytes    │   │   │
│  │  │  references/api.md ... 4,200 bytes    │   │   │
│  │  │  Total: 3 files, 16,923 bytes         │   │   │
│  │  └──────────────────────────────────────┘   │   │
│  │                                              │   │
│  │  📜 变更时间线                                │   │
│  │  ┌──────────────────────────────────────┐   │   │
│  │  │  ● 2026-05-01  Fix TCO formula       │   │   │
│  │  │  │                                    │   │   │
│  │  │  ● 2026-04-30  Add EDP discount      │   │   │
│  │  │  │                                    │   │   │
│  │  │  ● 2026-04-28  Update template       │   │   │
│  │  │  │                                    │   │   │
│  │  │  ○ 2026-04-15  Initial creation      │   │   │
│  │  └──────────────────────────────────────┘   │   │
│  │                                              │   │
└──┴──────────────────────────────────────────────┴───┘
```

**四大板块说明**：

#### 板块 1：文档内容（最重要）

这是详情页的核心价值所在。将 `SKILL.md` 的 body 内容（去掉 frontmatter）完整渲染为 HTML：

- **Markdown → HTML**：支持标题、列表、代码块、表格、链接等标准 Markdown 语法
- **代码高亮**：代码块带语法高亮（Python / bash / yaml 等）
- **内部链接处理**：`references/` 和 `scripts/` 等相对路径链接需正确解析
- **目录导航（可选）**：如果 SKILL.md 包含 `##` 标题，自动生成右侧目录锚点

#### 板块 2：变更统计

展示该 Skill 的生命周期数据，数据来自 `git log`。

#### 板块 3：文件清单

列出 Skill 目录下的所有文件及其大小，按文件名排序。点击文件名可查看内容（纯文本文件直接展示，二进制文件提示下载）。

#### 板块 4：变更时间线

按时间倒序展示该 Skill 的所有 commit，用竖线连接形成时间线。点击 commit hash 可跳转到对应的 git commit diff（可选）。

**验收标准**：
- [ ] SKILL.md 正文完整渲染为 HTML，格式正确
- [ ] 代码块带语法高亮
- [ ] 变更统计数字准确
- [ ] 文件清单显示所有附属文件
- [ ] 时间线至少显示 10 条最近记录
- [ ] 不存在的 Skill 返回 404 页面

---

### F11：JSON API

**设计原则**：API 与页面共享同一数据源。API 也可用于外部脚本/自动化。

| 端点 | 方法 | 说明 | 参数 |
|------|------|------|------|
| `/api/stats` | GET | 全局统计摘要 | `?since=YYYY-MM-DD` |
| `/api/skills` | GET | Skill 列表 | `?category=X&source=X&sort=X&search=X` |
| `/api/skills/<name>` | GET | 单个 Skill 详情（含 stats + 文件列表） | — |
| `/api/skills/<name>/content` | GET | SKILL.md 渲染后的 HTML | — |
| `/api/skills/<name>/file/<path>` | GET | 单个附属文件原始内容 | — |
| `/api/trends` | GET | 趋势数据 | `?days=30` |
| `/api/commits` | GET | Git commit 列表 | `?skill=X&limit=20` |

**响应格式**：统一 JSON 包装

```json
{
  "ok": true,
  "data": { ... },
  "error": null  // 或错误信息字符串
}
```

**验收标准**：
- [ ] 所有端点返回正确 JSON
- [ ] 404 等错误情况有合适的错误响应
- [ ] API 响应时间 < 200ms（单 Skill 查询 < 50ms）

---

## 非功能需求

### N1：性能
| 操作 | CLI | Web |
|------|-----|-----|
| 初始快照（88 个 Skill，~800 个文件） | < 2 秒 | — |
| 增量快照（无变更检测） | < 0.5 秒 | — |
| `hss stats` / `hss info` | < 0.5 秒 | — |
| Dashboard 页面加载 | — | < 2 秒 |
| Skill 列表页加载 | — | < 1 秒 |
| Skill 详情页加载（含 Markdown 渲染） | — | < 1 秒 |
| API 单次查询 | — | < 200ms |

### N2：可靠性
- 文件操作异常（权限不足、磁盘满）有友好错误提示
- SKILL.md YAML 解析错误不中断整体流程
- Git 操作失败有重试和回滚机制
- Web 服务崩溃不影响 CLI 命令（两个入口独立）

### N3：兼容性
- Python 3.10+
- Linux（WSL2 已验证）/ macOS
- 不依赖 Hermes Agent 运行状态
- Web Dashboard 兼容 Chrome / Firefox / Edge 最新版（不兼容 IE）

### N4：可维护性
- CLI 核心逻辑：~500 行 Python
- Web 后端（API + 路由）：~300 行 Python
- 前端（HTML + CSS + JS）：~800 行（单页应用，无构建工具）
- 无外部数据库依赖（纯 Git + 文件系统）

### N5：安全性
- Web 服务默认绑定 127.0.0.1（仅本机可访问）
- 不涉及用户认证（单人使用）
- 不执行用户提交的代码
- `--host 0.0.0.0` 时提示安全警告

### N6：依赖策略
```
核心依赖（必须）：
  - Python 标准库 (argparse, subprocess, pathlib, hashlib, json, http.server, ...)

Web 后端（必须，选其一）：
  方案 A: FastAPI + uvicorn + python-markdown + Pygments      ← 推荐
  方案 B: Flask + python-markdown + Pygments                   ← 备选
  方案 C: 纯标准库 http.server + 手写 Markdown 解析器          ← 不推荐（工作量大）

前端（CDN 引入，无安装依赖）：
  - Chart.js (图表) — 约 80KB gzipped
  - highlight.js (代码高亮) — 约 25KB gzipped
```

---

## 使用场景

### CLI 场景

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

### Web Dashboard 场景

| 场景 | 操作 |
|------|------|
| 查看所有 Skill 的统计仪表板 | 浏览器打开 `http://127.0.0.1:8742` |
| 按分类浏览 Skill 列表 | 点击导航栏 "Skills" 或分类标签 |
| 搜索特定 Skill | 在搜索框输入关键字 |
| 阅读 Skill 的完整文档 | 点击 Skill 名称进入详情页，查看 SKILL.md 渲染内容 |
| 了解一个 Skill 是什么、怎么用、什么场景 | 详情页 "📖 文档内容" 板块 |
| 查看变更趋势 | 仪表板趋势图，切换 7/30/90 天 |
| 查看哪些 Skill 最活跃 | 仪表板 "🏆 Top 10" 排名 |
| 查看某个 Skill 的修改历史 | 详情页 "📜 变更时间线" |
| 对外提供数据（脚本/自动化） | 调用 `/api/skills` 等 JSON API |

---

## 里程碑

| 阶段 | 内容 | 预计产出 |
|------|------|----------|
| M1 | 项目骨架 + FEASIBILITY + REQUIREMENTS + DESIGN | ✅ 已完成 |
| M2 | CLI 核心引擎：snapshot + manifest 解析 | `src/snapshot.py` + `src/manifest.py` + `src/git.py` |
| M3 | CLI 命令：stats + info + list | `src/stats.py` + `src/info.py` + `src/cli.py` |
| M4 | Web 后端：API 路由 + Markdown 渲染 | `src/server.py` + `src/api.py` |
| M5 | Web 前端：Dashboard + Skill列表 + Skill详情 | `templates/*.html` + `static/*.css` + `static/*.js` |
| M6 | 集成测试 + watch 模式 + cron 模板 | v1.0.0 发布 |

### 技术方案待决策

在进入 M2 之前需要确定以下技术选型：

| 决策项 | 选项 | 推荐理由 |
|--------|------|----------|
| Web 框架 | FastAPI vs Flask | FastAPI：异步支持、自动 OpenAPI 文档、类型验证；Flask：更轻量但需手动处理更多 |
| Markdown 渲染 | python-markdown + Pygments vs mistune | python-markdown 生态成熟，Pygments 语法高亮效果好 |
| 图表库 | Chart.js vs ECharts | Chart.js 更轻量（80KB），API 简洁；ECharts 功能更丰富但更大 |
| 前端架构 | 多页 SSR (Jinja2) vs SPA (原生 JS) | 多页 SSR：更简单，SEO 友好；SPA：交互更流畅但增加复杂度

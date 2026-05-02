# Hermes Skill Stats · `hss`

> 🔭 对 Hermes Agent 和 OpenClaw 的 Skills 进行变更追踪、使用统计、文档浏览——CLI + 实时 Web Dashboard。

[![Version](https://img.shields.io/badge/version-1.0.1-blue)](#)
[![Tests](https://img.shields.io/badge/tests-92_passed-brightgreen)](#)
[![Python](https://img.shields.io/badge/python-3.10+-blue)](#)
[![License](https://img.shields.io/badge/license-MIT-green)](#)

---

## 项目状态：🔄 v1.0.1 开发中

**v1.0.0 已完成** | **v1.0.1 新增** 双平台支持（Hermes + OpenClaw） | 4 个新增里程碑 | ~19 个任务

---

## 功能概况

### ✅ 已完成

#### CLI 命令（11 个）

| 命令 | 说明 |
|------|------|
| `hss snapshot --init` | 扫描所有 Skill，建立初始基线，写入日志 + SQLite + Git |
| `hss snapshot` | 增量快照：对比源目录与基线，自动识别 create / update / delete |
| `hss stats` | 全局统计概览（Unicode 表格），`--top` 修改排名，`--top-uses` 使用排名 |
| `hss info <name>` | Skill 完整档案：metadata + 统计 + 文件清单 |
| `hss list` | Skill 列表，支持按分类/来源过滤 + 排序 |
| `hss log --tail N` | 查看操作日志，`--cleanup` 清理过期记录 |
| `hss track-use <name>` | 手动记录 Skill 使用事件 |
| `hss db-sync` | 将日志增量同步到 SQLite |
| `hss db-rebuild` | 从日志全量重建 SQLite |
| `hss config` | 显示当前生效配置 |
| `hss watch` | 后台实时监听文件变更（inotify），自动 snapshot + use 检测 |
| `hss serve` | 启动 Web Dashboard（FastAPI + 科技风 UI） |

#### 核心系统

| 系统 | 说明 |
|------|------|
| **操作日志** | JSONL 格式，`fcntl.flock` 并发安全，支持 size-based rotation + retention 清理 |
| **SQLite 统计** | WAL 模式，4 表 6 索引，增量子幂同步，8 个查询 API |
| **快照引擎** | SHA256 哈希对比，文件级 → Skill 级聚合，rename 检测（相似度 80%） |
| **文件监听** | watchdog 双通道：IN_MODIFY → 自动 snapshot，IN_ACCESS → use 日志 |
| **Web Dashboard** | 5 张统计卡片 + 变更/使用趋势图（支持按天/1h/30m 间隔）+ Top 10 排名 + 分类分布 + 事件列表 + 30 秒自动刷新 |
| **Skills 列表页** | 搜索 + 分类标签筛选 + 来源过滤 + 排序 |
| **Skill 详情页** | SKILL.md 完整渲染（Markdown → HTML + 代码高亮）+ 统计 + 文件清单 + 变更时间线 |

#### 4 种数据更新机制

```
1. hss snapshot      手动 / cron 定时
2. hss watch         后台自动监听（inotify）
3. hss track-use     手动打点
4. Dashboard 轮询    30 秒自动刷新（只读）
```

#### 架构（v1.0.1：多源）

```
┌─ hermes        ~/.hermes/skills/                          ─┐
├─ openclaw-builtin    npm-global/.../openclaw/skills/        │
├─ openclaw-installed  ~/.openclaw/skills/                    │
└─ openclaw-workspace  ~/.openclaw/workspace/skills/          │
         │                       │
  hss watch (逐源)        hss snapshot (逐源循环)
         │                       │
         ▼                       ▼
    skill_ops.log (JSONL)  ◀── OpLog (含 platform 字段)
              │
              ▼
    SQLite (stats.db)  ◀── hss db-sync (Schema v3)
              │
      hss serve (FastAPI, 支持 ?platform= 过滤)
              │
        Dashboard (平台切换器: All / Hermes / OpenClaw)
```

---

### 🔥 v1.0.1 新增 / 计划中

| 功能 | 状态 | 说明 |
|------|------|------|
| **双平台支持** | 📋 已规划 | Hermes + OpenClaw 统一统计 |
| **多源配置** | 📋 已规划 | `config.yaml` 支持 4 个 skill 来源 |
| **OpenClaw Plugin Hook** | 📋 已规划 | `after_tool_call` 精确 skill 使用追踪 |
| **Dashboard 平台切换器** | 📋 已规划 | All / Hermes / OpenClaw 筛选 |
| **CLI --platform 过滤** | 📋 已规划 | stats/info/list/log 跨平台查询 |
| **Schema v3 升级** | 📋 已规划 | SQLite + platform 列，复合主键 |

### ⚠️ 已知限制

| 限制 | 说明 |
|------|------|
| **使用检测非精确** | `hss watch` 通过 IN_ACCESS 检测 SKILL.md 被读取。同一会话内 Agent 使用内存缓存时不触发文件读取，导致漏计。可通过 `hss track-use` 手动补充；OpenClaw 可通过 `after_tool_call` 插件 Hook 精确追踪。 |
| **OpenClaw 知识型 Skill** | 纯知识型 Skill（无工具注册）无法通过 Hook 追踪，仍依赖 inotify 近似。 |
| **不支持 Windows** | `fcntl.flock` 文件锁仅限 Linux/macOS |
| **单人使用** | 无用户认证，Web 默认绑定 127.0.0.1 |
| **无 WebSocket** | 实时更新依赖轮询（30 秒间隔），非推送 |

---

## 一键部署 🚀

```bash
# 完整部署（环境检查 → 安装依赖 → 测试 → 快照 → 启动 → 健康检查）
python scripts/deploy.py

# 或使用 shell 入口
bash scripts/deploy.sh

# 自定义端口
python scripts/deploy.py --port 8080

# 快速模式（已有环境时跳过测试和依赖安装）
python scripts/deploy.py --fast

# 不启动文件监听（仅启动 Dashboard）
python scripts/deploy.py --no-watch
```

部署脚本会完成以下工作：

```
🔍 环境检查 → 📦 安装依赖 → 🧪 运行测试 → 📸 初始化快照 → 🚀 启动服务 → ✅ 健康检查
```

- **环境检查** — 验证 Python 3.10+ / pip / git / venv
- **安装依赖** — 创建 .venv → `pip install -e ".[dev]"`
- **运行测试** — `pytest` 92 个用例全部通过后才继续
- **初始化快照** — `hss snapshot --init` 建立基线，已有基线则增量更新
- **启动服务** — 文件监听 (hss watch) + Web Dashboard (hss serve)
- **健康检查** — 轮询 `/api/health`，确认正常后输出访问 URL

端口冲突时自动处理：已有 hss 实例则复用，其他服务占用则尝试备用端口。
部署日志保存到 `deploy.log`，按 `Ctrl+C` 优雅停止所有服务。

---

## 手动安装（备选）

如果偏好分步操作或需要二次开发：

```bash
# 安装
cd ~/workspace/hermes-skill-stats
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"

# 首次使用：建立基线
hss snapshot --init

# 启动后台监听 + Dashboard
hss watch &
hss serve
# 浏览器打开 http://127.0.0.1:8742
```

### 日常使用

```bash
hss stats --top-uses 10    # 最常用的 Skills
hss info humanizer         # 查看 humanizer 的完整档案
hss list --source user     # 列出所有自建 Skill
hss track-use humanizer    # 手动记录使用
```

---

## 项目结构（v1.0.1）

```
hermes-skill-stats/
├── src/                     # 源代码 (12 模块)
│   ├── cli.py               # 命令路由 (+ --platform 参数)
│   ├── log.py               # JSONL 操作日志 (+ platform 字段)
│   ├── db.py                # SQLite 统计 (Schema v3: + platform 列)
│   ├── config.py            # YAML 配置加载 (+ sources 多源模式)
│   ├── diff.py              # 树级 SHA256 哈希对比 (+ symlink 解析)
│   ├── snapshot.py          # 快照引擎 (+ 多源循环)
│   ├── stats.py             # CLI 统计格式化 (+ platform 过滤)
│   ├── info.py              # CLI Skill 详情 (+ 多源路由)
│   ├── server.py            # FastAPI 应用入口
│   ├── api.py               # API 端点 (+ 平台参数)
│   └── watcher.py           # watchdog 多目录监听
├── templates/               # Jinja2 模板 (4 个页面)
│   ├── base.html            # 基础布局 (+ 平台切换器)
│   ├── dashboard.html       # 仪表板首页 (+ 平台筛选)
│   ├── skills.html          # Skills 分类列表 (+ 平台列)
│   └── skill_detail.html    # Skill 详情页 (+ 平台标签)
├── static/app.css           # 全局样式 (~350 行, + 平台标签色)
├── plugins/
│   └── hss-skill-tracker/   # 🔥 v1.0.1: OpenClaw 使用追踪插件
├── tests/                   # 测试 (92 + ~30 个新用例)
├── scripts/                 # 工具脚本
│   ├── deploy.py
│   ├── deploy.sh
│   └── verify.py
├── data/skills/
│   ├── hermes/              # Hermes 源镜像
│   ├── openclaw-builtin/    # OpenClaw 内置镜像
│   ├── openclaw-installed/  # OpenClaw 已安装镜像
│   └── openclaw-workspace/   # OpenClaw 工作区镜像
├── data/stats.db            # SQLite 数据库 (v3 schema)
├── config.yaml              # 默认配置 (含 sources 多源)
└── docs/
    ├── FEASIBILITY.md
    ├── REQUIREMENTS.md      # 需求说明 (F1-F21)
    ├── DESIGN.md            # 架构设计
    └── TASKS.md             # 任务分解
```

---

## 测试

```bash
.venv/bin/python -m pytest tests/ -v

# 结果: 92 passed, 0 failed
# tests/test_config.py       4   (配置加载/合并/优先级)
# tests/test_log.py         15   (写入/批量/并发/轮转/读取/清理)
# tests/test_db.py          21   (Schema/6种事件/同步/重建/8查询)
# tests/test_diff.py        15   (tree_hash/diff_trees/group_by_skill)
# tests/test_snapshot.py    12   (init/incre/rename/git)
# tests/test_api.py         14   (10端点/MD渲染/文件读取/404)
# tests/test_integration.py 11   (E2E: init→modify→snapshot→serve→API)
```

---

## 配置（v1.0.1：多源）

编辑 `config.yaml`，或创建 `~/.hermes/hss_config.yaml` 覆盖：

```yaml
log:
  path: "~/.hermes/logs/skill_ops.log"
  max_size_mb: 10          # 日志轮转阈值
  max_files: 5             # 保留轮转文件数
  retention_days: 90       # 日志保留天数 (0=永久)

polling:
  interval_seconds: 30     # Dashboard 刷新间隔
  dashboard_auto_refresh: true

server:
  host: "127.0.0.1"
  port: 8742

# 多源配置（v1.0.1）
# 未配置 sources 时回退到 skills_root 单源模式
sources:
  hermes:
    label: "Hermes Agent"
    skills_root: "~/.hermes/skills"
    category_provider: filesystem
    platform: hermes
    compact: false
    watch_enabled: true

  openclaw-builtin:
    label: "OpenClaw Built-in"
    skills_root: "~/.npm-global/lib/node_modules/openclaw/skills"
    category_provider: fixed
    platform: openclaw
    compact: true
    readonly: true
    watch_enabled: false

  openclaw-installed:
    label: "OpenClaw Installed"
    skills_root: "~/.openclaw/skills"
    category_provider: fixed
    platform: openclaw
    compact: true
    watch_enabled: true

  openclaw-workspace:
    label: "OpenClaw Workspace"
    skills_root: "~/.openclaw/workspace/skills"
    category_provider: fixed
    platform: openclaw
    compact: true
    resolve_symlinks: true
    watch_enabled: true

data_dir: "data"
```

---

## 技术栈

| 层 | 技术 | 
|----|------|
| 语言 | Python 3.10+ |
| Web 框架 | FastAPI + uvicorn |
| 模板 | Jinja2 |
| 数据库 | SQLite (WAL 模式) |
| 前端 | 原生 JS + Chart.js + highlight.js (CDN) |
| CSS | 纯 CSS3 变量体系，暗色科技风 |
| 文件监听 | watchdog |
| 配置 | PyYAML |
| Markdown | python-markdown + Pygments |
| 测试 | pytest + httpx |

---

## Git 提交历史（22 次）

```
7f8f559 feat: configurable trend chart interval — 30m / 1h / daily
2d26bd4 fix: chart pointRadius=0 made single-point trend lines invisible
ef1f10e fix: nested script tag in Jinja2 template — Dashboard was blank
5983a31 T7: watcher + integration tests + entry point → v1.0.0
14aa343 T6: Web frontend — Dashboard + Skills list + Detail pages
4a37260 T5: Web backend — FastAPI + 10 API endpoints + markdown
526b27a T4: CLI commands — 11 commands working
0b102e0 T3: snapshot engine — diff / init / incremental / rename
dcca67c T2: SQLite StatsDB — schema / sync / queries
6a1bbb7 T2.7: OpsLog cleanup
f8d8874 T2.6: OpsLog tail/read_from
21f8be3 T2.5: OpsLog rotation
b7175b3 T2.4: OpsLog write + lock
caf39fc T2.3: LogEntry/OpType
3ae8fa8 T2.2: config.py
5f7c3bd T2.1: project setup
88a64d0 🚦 docs: 里程碑检查点
db09439 📋 docs: 40 个任务分解
478c000 🔧 fix: 使用次数策略修正
f5292cb 🔥 feat: 使用次数统计 (F17)
3fb69b6 🏗️ docs: 架构重构
a4b7449 📝 docs: Web Dashboard 需求
484139d 📦 Initial commit
```

---

## 文档

- [可行性分析](FEASIBILITY.md) — 4 种方案对比
- [需求说明](REQUIREMENTS.md) — F1-F21 完整功能需求（v1.0.1 新增 F18-F21）
- [架构设计](DESIGN.md) — 模块级设计 + 代码骨架（v1.0.1 多源架构）
- [任务分解](TASKS.md) — 40 个任务 + 检查点

---

## License

MIT

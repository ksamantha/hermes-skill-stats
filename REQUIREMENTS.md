# Hermes Skill Stats — 项目需求说明

## 项目概述

**项目名称**：Hermes Skill Stats（简称 `hss`）

**一句话描述**：对 Hermes Agent 和 OpenClaw 的 Skills 进行变更追踪、统计分析、详情查看的 CLI 工具 + 实时 Web Dashboard。

**核心价值**：
1. **审计追溯**：通过操作日志完整记录每个 Skill 的创建、修改、删除历史
2. **可视化洞察**：Web Dashboard 实时展示统计、排名、趋势，自动刷新数据，支持跨平台筛选
3. **Skill 浏览**：按分类/平台浏览所有 Skill，查看完整文档内容（介绍、使用方法、场景等）
4. **双平台统一**：一套 CLI + Dashboard 同时管理 Hermes Agent 和 OpenClaw 的 Skill 生态

**用户角色**：单个开发者（本人使用），不涉及多用户/权限控制。

---

## 总体架构

```
                    ┌────────────────────────────────────────────┐
                    │  多源 Skill 目录（三平台四来源）            │
                    │                                            │
                    │  ~/.hermes/skills/                        │
                    │  ~/.npm-global/.../openclaw/skills/       │
                    │  ~/.openclaw/skills/                      │
                    │  ~/.openclaw/workspace/skills/            │
                    └──────────┬──────────────────────┬─────────┘
                               │                      │
                    (inotify)  │              (手动)   │
                    hss watch  │              hss snapshot
                         │     │                      │
                         │     │                      │
                  ┌──────┴─────┴──────────────────────▼──────┐
                  │           skill_ops.log (JSONL)           │  ← unified event log
                  │   ~/.hermes/logs/ 带 platform 字段         │     含 platform 标签
                  └──────────────────────┬─────────────────────┘
                                         │
                             增量同步     │  hss db-sync
                                         ▼
                    ┌──────────────────────────────────────────┐
                    │      stats.db (SQLite) WAL 模式           │
                    │   data/stats.db                          │
                    │   5 表 8 索引, 含 platform 字段           │
                    └──────────────────────┬───────────────────┘
                                           │
                                    SQL 查询
                                           ▼
                    ┌──────────────────────────────────────────┐
                    │     hss serve (FastAPI)                   │
                    │     支持 ?platform= 过滤                  │
                    │     Markdown → HTML                      │
                    └──────────────────────┬───────────────────┘
                                           │ HTTP
                                           ▼
                    ┌──────────────────────────────────────────┐
                    │    浏览器 Dashboard                       │
                    │    + platform 切换器                      │
                    │    + Chart.js 图表                       │
                    └──────────────────────────────────────────┘

        data/skills/hermes/           data/skills/openclaw/
        data/skills/openclaw-builtin/  data/skills/openclaw-workspace/
        (独立 Git 镜像，每源一份)

```

**数据流三原则**（更新）：
1. **日志是事件源头**：所有变更先写入 `skill_ops.log`（JSONL 格式），每条日志带 `platform` 字段
2. **SQLite 是查询引擎**：统计数据预聚合到 SQLite，含 `platform` 列，Dashboard / CLI 查询通过 `platform` 过滤
3. **文件系统是内容源**：Skill 详情（SKILL.md 正文）实时读取对应源的根目录，不缓存

---

## 功能需求

### F1：初始基线构建（`hss snapshot --init`）

**触发条件**：用户首次运行该命令。

**行为**：
1. 扫描 `~/.hermes/skills/` 下所有 Skill 目录
2. 将完整目录树拷贝到项目 `data/skills/`
3. 解析 `.bundled_manifest`，交叉比对当前文件哈希
4. 为每个 Skill 写入一条 `create` 日志记录
5. 将基线数据导入 SQLite
6. Git commit 作为初始快照

**输出示例**：
```
📸 Initial baseline snapshot
   83 bundled skills (5 modified)
   5 user-created skills
   88 total skills
   ↳ 88 log entries written
   ↳ SQLite initialized
   Commit: a1b2c3d
```

**验收标准**：
- [ ] `data/skills/` 与源目录内容一致
- [ ] 88 条日志记录全部写入 `skill_ops.log`
- [ ] SQLite `skills` 表包含全部 88 条记录
- [ ] Git 初始 commit 生成

---

### F2：增量快照 + 日志记录（`hss snapshot`）

**触发条件**：初始基线建立后，用户手动或 cron 触发。

**行为**：
1. 重新扫描 `~/.hermes/skills/`
2. 与 `data/skills/` 逐文件哈希对比
3. 识别变更并**写入操作日志**：
   - 新增 Skill → `{"op": "create", ...}`
   - 修改 Skill → `{"op": "update", "changed_files": [...], ...}`
   - 删除 Skill → `{"op": "delete", ...}`
4. **同步 SQLite**：将日志中的新事件增量应用到数据库
5. 更新 `data/skills/`，Git commit

**输出示例**：
```
📸 Snapshot @ 2026-05-02 14:30:00
   ✨ Created: my-new-skill (productivity)  → logged
   🔄 Updated: aws-msp-case-study-writing (1 file)  → logged
   🗑️  Deleted: old-unused-skill  → logged
   ↳ 3 events → SQLite synced
   Commit: e4f5g6h
```

**特殊处理**：
- **无变更**：不产生日志、不更新 SQLite、不 commit
- **重命名启发式**：相似度 > 80% 时将 `delete(old) + create(new)` 合并为 `rename` 事件

**验收标准**：
- [ ] 操作日志格式正确（合规 JSON，一行一条）
- [ ] SQLite 增量同步原子性（要么全部成功要么回滚）
- [ ] 无变更时不产生任何副作用
- [ ] rename 检测准确率 > 90%

---

### F3：CLI 统计（`hss stats`）

**数据来源**：SQLite。

```bash
hss stats                          # 全局统计
hss stats --skill <name>           # 单个 Skill
hss stats --category <cat>         # 按分类
hss stats --since 2026-04-01       # 时间范围
hss stats --top 10                 # Top N
```

**验收标准**：
- [ ] SQL 查询时间 < 50ms
- [ ] 数字与 `skill_ops.log` 一致（可验证）

---

### F4：CLI 详情（`hss info <name>`）

**数据来源**：SKILL.md 正文（实时读取文件系统）+ SQLite（统计）。

**验收标准**：
- [ ] 读取 `~/.hermes/skills/<cat>/<name>/SKILL.md` 实时解析
- [ ] 统计数据来自 SQLite

---

### F5：CLI 列表（`hss list`）— 同前，数据源改为 SQLite

---

### F6：实时监听（`hss watch`）

**行为**：
使用 inotify / watchdog 监听 `~/.hermes/skills/`：

| 监听事件 | 检测目标 | 触发动作 | 精度 |
|----------|----------|----------|------|
| `IN_CLOSE_WRITE` / `IN_MODIFY` | 文件内容修改 | 增量快照 → `create`/`update`/`delete` 日志 | 精确 |
| `IN_ACCESS` | SKILL.md 被读取 | 记录使用事件 → `use` 日志 | 近似（见下文） |

1. 修改类事件：防抖 500ms，合并后执行增量快照（→ 写变更日志 → 同步 SQLite）
2. **读取类事件**：检测到 SKILL.md 被读取时，写入 `op="use"` 日志
   - 防抖 1 秒：只合并同一 I/O 操作被文件系统多次报告的噪音，不做语义去重
   - 每次检测到 SKILL.md 读取就记录——**尽量多计，不主动丢弃**
   - ⚠️ Hermes Agent 在同一会话内对已缓存的 Skill 不会重新读取文件，因此 IN_ACCESS 无法捕捉缓存命中。但这不意味着应该主动做语义去重——能计到的全部计到

**优先级**：提升至 **P1**（日志系统的实时数据入口）

---

### F7：Web 服务启动（`hss serve`）

```bash
hss serve                  # 默认 http://127.0.0.1:8742
hss serve --port 9090
hss serve --host 0.0.0.0   # ⚠️ 安全警告
```

启动时自动初始化 SQLite（如果不存在），无需用户手动操作。

---

### F8：仪表板首页（Dashboard）

**路由**：`GET /`

**数据来源**：SQLite 聚合查询 + 操作日志 tail

仪表板组件与数据源对照：

| 组件 | 数据来源 |
|------|----------|
| 统计卡片 (Skills/Creates/Updates/Deletes/Uses) | SQLite `skills` 表聚合 |
| 变更趋势图 (折线图 7/30/90天) | SQLite `daily_stats` 表（按天）或 `skill_ops.log` 直接分桶（按分钟） |
| 使用趋势图 (折线图 7/30/90天) | SQLite `daily_usage` 表（按天）或 `skill_ops.log` 直接分桶（按分钟） |
| 趋势图数据间隔选择 | 后端 `?interval=N` 参数：0=按天(SQLite)，30=30分钟分桶，60=1小时分桶 |
| Top 10 最活跃 Skills（按修改次数） | SQLite `skills` 表按 `update_count DESC` |
| 🔥 常用 Skills（按使用次数） | SQLite `skills` 表按 `use_count DESC` |
| 分类分布 (柱状图) | SQLite `skills` 表 `GROUP BY category` |
| 最近变更列表 | `skill_ops.log` tail 最近 20 行 |

**刷新机制**：见 F15。

---

### F9：Skill 分类列表页

**路由**：`GET /skills`

**数据来源**：首次加载从 SQLite 全量拉取，后续前端的搜索/筛选/排序在前端完成。

**验收标准**：分类过滤 < 100ms，搜索匹配名称 + description + tags

---

### F10：Skill 详情页

**路由**：`GET /skills/<name>`

四大板块数据来源：

| 板块 | 数据来源 | 读取方式 |
|------|----------|----------|
| 📖 文档内容 (SKILL.md) | `~/.hermes/skills/<cat>/<name>/SKILL.md` | **实时文件系统读取** |
| 📊 变更统计 | SQLite `skills` 表 | SQL 查询 |
| 📁 文件清单 | `~/.hermes/skills/<cat>/<name>/` 目录扫描 | **实时文件系统读取** |
| 📜 变更时间线 | `skill_ops.log` grep 该 skill | 日志过滤 |
| 🔢 使用统计 | SQLite `skills.use_count` + `skills.last_used` | SQL 查询 |

**关键设计决策**：文档内容和文件清单不走 SQLite 缓存，始终实时读取最新文件。这保证用户打开详情页看到的是当前 Skill 的实际内容，无缓存延迟。

---

### F11：JSON API

| 端点 | 数据源 | 说明 |
|------|--------|------|
| `/api/stats` | SQLite | 全局统计（含 `total_uses`） |
| `/api/skills` | SQLite | Skill 列表（含 `use_count` 字段，支持 `?sort_by=use_count`） |
| `/api/skills/<name>` | SQLite + 文件系统 | Skill 详情 |
| `/api/skills/<name>/content` | 文件系统 | SKILL.md 渲染 HTML |
| `/api/skills/<name>/file/<path>` | 文件系统 | 附属文件内容 |
| `/api/trends` | SQLite `daily_stats`（`?interval=0`）<br>`skill_ops.log` 直接分桶（`?interval=30\|60`） | 变更趋势数据，支持按天/30m/1h 间隔 |
| `/api/usage` | SQLite `daily_usage`（`?interval=0`）<br>`skill_ops.log` 直接分桶（`?interval=30\|60`） | 使用趋势数据，支持按天/30m/1h 间隔 |
| `/api/top-uses` | SQLite | 🔥 常用 Skills Top N（按 `use_count DESC`） |
| `/api/events` | `skill_ops.log` | 操作事件流（含 `op=use` 事件） |
| `/api/config` | 配置文件 | 当前配置 |

---

### F12：操作日志系统（核心新增）

**设计原则**：日志是系统的事件源头（Event Source），所有下游消费方（SQLite、Dashboard）都从日志派生。

#### 日志格式（JSONL）

```json
{"ts":"2026-05-02T14:30:00.123Z","op":"create","skill":"my-skill","category":"productivity","source":"user-created","files":4,"size_bytes":12400}
{"ts":"2026-05-02T14:35:00.456Z","op":"update","skill":"humanizer","category":"creative","changed_files":["SKILL.md"],"diff_bytes":340}
{"ts":"2026-05-02T14:40:00.789Z","op":"delete","skill":"old-skill","category":"devops"}
{"ts":"2026-05-02T14:45:00.000Z","op":"rename","skill":"new-name","old_name":"old-name","category":"research"}
{"ts":"2026-05-02T14:50:00.000Z","op":"init","skill":"ascii-art","category":"creative","source":"bundled","hash":"6eed9eb0c..."}
{"ts":"2026-05-02T15:10:00.000Z","op":"use","skill":"humanizer","category":"creative","source":"watch"}
{"ts":"2026-05-02T15:12:00.000Z","op":"use","skill":"aws-msp-case-study-writing","category":"research","source":"manual"}
```

**字段说明**：

| 字段 | 类型 | 说明 | 哪些 op 有 |
|------|------|------|------------|
| `ts` | ISO8601 | 事件时间 | 全部 |
| `op` | enum | `create` / `update` / `delete` / `rename` / `init` / **`use`** | 全部 |
| `skill` | string | Skill 名称 | 全部 |
| `category` | string | 分类 | 全部 |
| `source` | string | `bundled` / `bundled(modified)` / `user-created` | create / init |
| `source` | string | **`watch`**（inotify 自动检测）/ **`manual`**（hss track-use） | **use** |
| `old_name` | string | 旧名称 | rename |
| `changed_files` | [string] | 变更的文件列表 | update |
| `files` | int | 文件数 | create |
| `size_bytes` | int | 总大小 | create |
| `diff_bytes` | int | 变更字节数 | update |

**`use` 事件的特殊性**：
- 不是文件变更事件——SKILL.md 内容没有变化
- 而是 Hermes Agent **读取了 SKILL.md**（即 `skill_view(name)` 被调用）
- 由 `hss watch` 的 IN_ACCESS 监听自动检测，或 `hss track-use <name>` 手动记录
- 1 秒防抖消除 I/O 噪音，不做语义去重：能计到的全部计入

**日志写入**：
- 所有写入操作由 `hss snapshot` 和 `hss watch` 触发
- 使用文件锁（`fcntl.flock`）保证并发安全
- 每次写入立即 `fsync` 到磁盘

**日志路径**：`~/.hermes/logs/skill_ops.log`（默认，可配置）

**验收标准**：
- [ ] JSONL 格式规范，每行独立合法 JSON
- [ ] 并发写入不会产生交错行
- [ ] 单条记录 < 500 字节
- [ ] 88 个 Skill 的 init 基线 < 50KB

---

### F13：日志生命周期策略（核心新增）

**配置项**（`config.yaml`）：

```yaml
log:
  path: "~/.hermes/logs/skill_ops.log"   # 日志文件路径
  max_size_mb: 10                         # 单文件最大大小
  max_files: 5                            # 保留的轮转文件数
  retention_days: 90                      # 日志保留天数（0=永久）
```

**轮转策略**（size-based rotation）：

```
当前文件: skill_ops.log
轮转文件: skill_ops.log.1  (最新轮转)
          skill_ops.log.2
          skill_ops.log.3
          skill_ops.log.4
          skill_ops.log.5  (最旧轮转，超出 max_files 自动删除)
```

**轮转流程**：
1. `skill_ops.log` 达到 `max_size_mb` → 轮转
2. 重命名 `.log.N` → `.log.N+1`（从高到低）
3. `.log.5` 被覆盖/删除（如果 max_files=5）
4. 创建新 `skill_ops.log` 继续写入

**保留策略**（retention-based cleanup，在 `hss db-sync` 时触发）：
- 扫描所有日志文件（含轮转文件）
- 删除 `ts < now - retention_days` 的记录（重写文件）
- `retention_days=0` 表示永不过期

**SQLite 同步不受影响**：日志轮转/清理是在 SQLite 已同步之后进行的，历史统计数据在 SQLite 中已保留。

**验收标准**：
- [ ] size-based rotation 正确触发（模拟大文件写入）
- [ ] 超出 max_files 的旧文件正确删除
- [ ] retention 清理后有效记录不丢失（SQLite 已验证有对应数据）
- [ ] 轮转过程中写入不中断

---

### F14：SQLite 统计存储（核心新增）

**设计原则**：SQLite 存储预聚合统计，Web Dashboard 和 CLI 统一查询。

**存储位置**：`data/stats.db`（由 Git 追踪，方便统计历史版本回溯）

**Schema**：

```sql
-- Skill 主表
CREATE TABLE IF NOT EXISTS skills (
    name        TEXT PRIMARY KEY,
    category    TEXT NOT NULL,
    source      TEXT NOT NULL,       -- bundled | bundled(modified) | user-created
    description TEXT,
    version     TEXT,
    author      TEXT,
    tags        TEXT,                -- JSON array: '["tag1","tag2"]'
    related     TEXT,                -- JSON array: '["skill-a","skill-b"]'
    file_count  INTEGER DEFAULT 0,
    total_size  INTEGER DEFAULT 0,   -- bytes
    first_seen  TEXT,                -- ISO8601
    last_seen   TEXT,                -- ISO8601
    create_count INTEGER DEFAULT 0,
    update_count INTEGER DEFAULT 0,
    delete_count INTEGER DEFAULT 0,
    use_count    INTEGER DEFAULT 0,  -- 🔥 使用次数（文件读取级）
    last_used    TEXT,               -- 最后一次使用时间
    is_active   INTEGER DEFAULT 1    -- 0=已删除
);

-- 每日变更统计（趋势图数据源）
CREATE TABLE IF NOT EXISTS daily_stats (
    date        TEXT,                -- YYYY-MM-DD
    skill_name  TEXT,
    creates     INTEGER DEFAULT 0,
    updates     INTEGER DEFAULT 0,
    deletes     INTEGER DEFAULT 0,
    PRIMARY KEY (date, skill_name)
);

-- 🔥 每日使用统计（使用趋势图数据源）
CREATE TABLE IF NOT EXISTS daily_usage (
    date        TEXT,                -- YYYY-MM-DD
    skill_name  TEXT,
    uses        INTEGER DEFAULT 0,
    PRIMARY KEY (date, skill_name)
);

-- 日志消费游标（增量同步用）
CREATE TABLE IF NOT EXISTS _sync_cursor (
    id          INTEGER PRIMARY KEY DEFAULT 1,
    log_file    TEXT,                -- 当前消费的日志文件名
    last_offset INTEGER,            -- 上次消费到的字节偏移
    last_ts     TEXT                 -- 上次消费到的时间戳
);
```

**新增索引**：

```sql
CREATE INDEX IF NOT EXISTS idx_skills_use_count ON skills(use_count DESC);
CREATE INDEX IF NOT EXISTS idx_daily_usage_date ON daily_usage(date);
```

**数据同步**（`hss db-sync`）：
1. 读取 `_sync_cursor` 获得上次消费位置
2. 从 `skill_ops.log`（及轮转文件）的 `last_offset` 处开始读取
3. 解析 JSONL 事件，逐个应用到 SQLite：
   - `create` → INSERT 到 `skills` 表 + `daily_stats.create` +1
   - `update` → UPDATE `skills` 表 + `daily_stats.update` +1
   - `delete` → 标记 `is_active=0` + `daily_stats.delete` +1
   - `rename` → UPDATE `skills.name`
   - **`use` → UPDATE `skills.use_count + 1, skills.last_used = ts` + `daily_usage.uses` +1**
4. 更新 `_sync_cursor`

**触发时机**：
- `hss snapshot` 后自动调用
- `hss watch` 检测到变更后自动调用
- `hss db-sync` 手动调用
- `hss serve` 启动时自动同步一次

**验收标准**：
- [ ] 增量同步幂等（重复执行不产生重复数据）
- [ ] Schema 自动创建（首次运行无需手动建表）
- [ ] 单次同步 100 条事件 < 100ms
- [ ] 全量重建（从日志第 0 行开始）正确

---

### F15：实时数据刷新（核心新增）

**设计原则**：Web 前端通过定时轮询 API 获取最新数据，无需 WebSocket。

**刷新架构**：

```
浏览器 (Dashboard)
    │
    │  setInterval(interval_seconds * 1000)
    ▼
GET /api/stats  ──▶ SQLite ──▶ 返回 JSON
GET /api/events?since=<last_ts> ──▶ 读取 log tail ──▶ 返回新事件
```

**配置**（`config.yaml`）：

```yaml
polling:
  interval_seconds: 30       # 轮询间隔（前端自动刷新）
  dashboard_auto_refresh: true  # 是否开启自动刷新
```

**前端实现**：
- 页面加载时首次拉取全量数据
- `setInterval` 定时（默认 30 秒）拉取增量
- 拉取到新数据时平滑更新图表（Chart.js `update()` 而非重建）
- 页面顶部显示「上次刷新: HH:MM:SS」和倒计时进度条
- 用户可以手动点击刷新按钮立即拉取

**API 性能要求**：
- `/api/stats`：SQL 聚合查询，< 50ms
- `/api/events?since=...`：tail 日志文件，< 10ms

**验收标准**：
- [ ] 自动刷新间隔可配置
- [ ] 无新数据时不闪烁、不重建 DOM
- [ ] 手动刷新按钮即时响应
- [ ] 连续 3 次刷新失败时显示警告横幅

---

### F16：UI 设计规范（核心新增）

**整体定位**：简约、大气、科技风。深色主题为主，信息层级清晰。

> 这就是赫菲斯托斯的圣所。他站在那里——不是为了向别人夸耀，而是为了在他自己的造物中辨认出意义。每一件工具、每一行代码、每一次修改，都是锻造的痕迹。他不看别人怎么评价。他只需要看清楚自己做了什么——然后在这片数据中，找到下一次锻造的方向。

#### 色彩体系

```
背景层:
  页面底色:        #0a0e17  (深空蓝黑)
  卡片底色:        #111827  (深灰蓝)
  卡片悬浮:        #1a2332  (微亮)
  边框:           #1e2d3d  (暗蓝灰)

文字层:
  主文字:          #e2e8f0  (浅灰白)
  次文字:          #94a3b8  (灰蓝)
  弱文字:          #64748b  (暗灰)

品牌色:
  主色调:          #06b6d4  (青色 cyan-500)
  主色调深:        #0891b2  (cyan-600)
  强调色:          #f59e0b  (琥珀 amber-500)
  成功:           #10b981  (emerald-500)
  警告:           #f59e0b  (amber-500)
  危险:           #ef4444  (red-500)

图表色板（4 条线）:
  创建:            #10b981  (绿)
  更新:            #06b6d4  (青)
  删除:            #ef4444  (红)
  重命名:          #f59e0b  (琥珀)
```

#### 排版

```css
font-family:
  标题: 'Inter', system-ui, sans-serif
  正文: 'Inter', system-ui, sans-serif
  代码: 'JetBrains Mono', 'Consolas', monospace

字号层级:
  h1: 28px / 700
  h2: 20px / 600
  h3: 16px / 600
  body: 14px / 400
  caption: 12px / 400
  mono: 13px / 500

行高: 1.6 (正文), 1.3 (标题)
```

#### 布局系统

- 最大宽度 `1280px`，居中
- 两侧留白 `24px`（小屏 `16px`）
- 卡片间距 `16px`
- 圆角统一 `8px`（卡片）、`4px`（按钮/标签）

#### 视觉元素

**卡片（Card）**：
- 半透明边框 `1px solid rgba(6, 182, 212, 0.08)`（青色微弱发光）
- 背景 `#111827`
- `backdrop-filter: blur(12px)` 轻微玻璃效果
- hover 时边框亮度提升至 `0.15`

**统计卡片（Stat Card）**：
- 大号数字（`font-size: 36px`, `font-weight: 700`）
- 对应颜色的微光阴影：`box-shadow: 0 0 20px rgba(6, 182, 212, 0.1)`
- 标签文字在数字下方，`font-size: 13px`, 颜色 `#94a3b8`
- 左侧小图标（emoji 或 SVG）

**时间线（Timeline）**：
- 竖线 `1px solid #1e2d3d`
- 节点圆圈 `8px`，当前事件填充青色，历史事件空心
- 事件间距 `24px`
- `op` 类型对应色点

**标签（Tag）**：
- 圆角胶囊形 `border-radius: 12px`
- 背景 `rgba(6, 182, 212, 0.1)`，文字 `#06b6d4`
- `font-size: 11px`, 内边距 `2px 10px`

**代码块**：
- 背景 `#0d1117`（GitHub Dark）
- 圆角 `6px`，内边距 `16px`
- 语法高亮：highlight.js 主题 `atom-one-dark`

**导航栏**：
- 顶部固定，高度 `56px`
- 背景 `rgba(10, 14, 23, 0.85)` + `backdrop-filter: blur(8px)`
- 底部 `1px solid #1e2d3d`
- 左侧 Logo + 右侧导航链接

#### Dashboard 布局

```
┌──────────────────────────────────────────────────────────┐
│ [导航栏: Logo | Dashboard | Skills | 刷新按钮]            │
├──────────┬──────────┬──────────┬──────────┬──────────────┤
│ 📦 Skills│ ✨ Creates│ 🔄 Updates│ 🗑️ Deletes│ 🐝 Uses     │← 5 张统计卡片
│   88     │    8     │   43     │     1    │    156      │
├──────────┴──────────┴──────────┴──────────┴──────────────┤
│                                                            │
│  📈 变更趋势                            [7天|30天|90天]     │
│  ┌────────────────────────────────────────────────────┐   │
│  │        折线图 (Chart.js) — blue/green/red lines     │   │
│  └────────────────────────────────────────────────────┘   │
│                                                            │
│  📈 使用趋势                            [7天|30天|90天]     │
│  ┌────────────────────────────────────────────────────┐   │
│  │        折线图 (Chart.js) — purple line              │   │
│  └────────────────────────────────────────────────────┘   │
│                                                            │
│  🏆 变更活跃 Top 10│ 🔥 常用 Skills│ 📊 分类分布          │
│  ┌──────────────┐ │ ┌────────────┐ │ ┌──────────────┐    │
│  │ Skill (次数)  │ │ │ Skill (次数)│ │ │ 柱状图        │    │
│  └──────────────┘ │ └────────────┘ │ └──────────────┘    │
│                                                            │
│  📋 最近事件                                               │
│  ┌────────────────────────────────────────────────────┐   │
│  │ ● 15:10  Used      humanizer          [creative]   │   │
│  │ ● 14:40  Deleted   old-skill          [devops]     │   │
│  │ ● 14:35  Updated   humanizer          [creative]   │   │
│  │ ● 14:30  Created   my-skill           [productivity]│   │
│  └────────────────────────────────────────────────────┘   │
│                                                            │
│  上次刷新: 14:45:30  [倒计时进度条 ████░░ 22s]            │
└──────────────────────────────────────────────────────────┘
```

#### Skill 详情页布局

---

|  📖 文档内容 (60%)              |  📊 统计卡片            |
|                                |  📁 文件清单            |
|  (SKILL.md 完整 Markdown       |  📜 变更时间线          |
|   渲染，带代码高亮)             |                         |
|                                |                         |
|                                |                         |

---

#### 技术实现

- **CSS**：纯 CSS3，使用 CSS 变量管理色彩体系
- **无预处理器**：不引入 Less/Sass/PostCSS
- **无 JS 框架**：原生 JS + Fetch API + Chart.js (CDN)
- **highlight.js**：CDN 引入，主题 `atom-one-dark`
- **Chart.js**：CDN 引入，v4.x
- **字体**：Google Fonts CDN（Inter + JetBrains Mono）

**验收标准**：
- [ ] 深色主题，颜色体系一致
- [ ] 卡片有半透明边框和微光效果
- [ ] 响应式布局（1280px 以下自适应）
- [ ] 代码块语法高亮正确
- [ ] 页面无 jank（60fps 滚动）

---

### F17：Skill 使用次数统计（核心新增）🔥

**核心问题**：当前架构只追踪了 Skill 的**变更次数**（create/update/delete），没有追踪每个 Skill 被 Hermes Agent **实际加载使用**的次数。这是本次补漏的重点。

**定义**：「使用一次」= Hermes Agent 在一次会话中通过 `skill_view(name)` 加载了该 Skill 的 `SKILL.md` 文件。

#### 数据来源（双通道）

```
通道 A: 自动检测 (精度: 文件读取级)
  hss watch ──IN_ACCESS──▶ SKILL.md 被读取
                              │
                      1 秒防抖（去 I/O 噪音）
                              │
                            op="use"
                          source="watch"

通道 B: 手动记录 (精度: 精确)
  用户在终端执行:
    hss track-use humanizer
  或 Hermes Agent 对话中调用:
    terminal: hss track-use humanizer
                              │
                            op="use"
                          source="manual"
```

#### 精度说明

`use_count` 统计的是**SKILL.md 文件被读取的次数**（文件系统级），而非 Hermes Agent `skill_view()` 的精确调用次数。两者之间有差距，但方向一致——被频繁使用的 Skill，其文件被读取的次数也必然更高。

| 场景 | Hermes 实际行为 | IN_ACCESS 检测结果 |
|------|----------------|-------------------|
| 新会话中首次 `skill_view("X")` | 读取 SKILL.md | ✅ 检测到，use_count +1 |
| 同一会话中再次 `skill_view("X")` | 内存缓存命中，不读文件 | ❌ 漏计（Hermes 缓存导致） |
| 同一 I/O 操作被 OS 多次报告 IN_ACCESS | 噪音 | ✅ 1 秒防抖合并 |
| 新会话中再次 `skill_view("X")` | 重新读取文件 | ✅ 检测到，use_count +1 |
| `hss track-use X` | 人为调用 | ✅ 精确 |

> **设计原则**：在 IN_ACCESS 层面**尽量多计，不主动丢弃**。只做 1 秒防抖消除 I/O 噪音，不做任何语义层去重。Hermes 缓存的漏计是文件系统检测的固有局限，由 `hss track-use` 手动通道补充。

#### CLI 命令

```bash
hss track-use <skill-name>    # 手动记录一次使用
hss stats --top-uses 10       # 🔥 常用 Skills 排名
```

**输出示例**：
```
🔥 Most Used Skills
  1. humanizer                  12 uses  (last: 2026-05-02 15:10)
  2. aws-msp-case-study-writing  9 uses  (last: 2026-05-02 14:30)
  3. aws-msp-checkpoint-prep     7 uses  (last: 2026-05-01 18:45)
  4. hermes-agent                5 uses  (last: 2026-04-30 10:22)
  5. pdf-image-text-edit         4 uses  (last: 2026-04-29 16:15)
```

#### Dashboard 新增组件

| 组件 | 位置 | 内容 |
|------|------|------|
| 🐝 Uses 统计卡片 | 仪表板第 5 张卡片 | 全局总使用次数 |
| 📈 使用趋势图 | 仪表板第二行 | 每日使用次数折线图（7/30/90 天） |
| 🔥 常用 Skills | 仪表板左侧 | Top 10 按 `use_count DESC` |
| 🔢 使用统计 | Skill 详情页 | `use_count` + `last_used` |

#### 验收标准
- [ ] IN_ACCESS 检测到 SKILL.md 读取 → 产生 `use` 日志
- [ ] 1 秒防抖去 I/O 噪音正确
- [ ] `hss track-use <name>` 手动记录正确
- [ ] SQLite `use_count` + `daily_usage` 正确同步
- [ ] Dashboard 使用排名数据准确

---

---

### F18：多源配置体系（v1.0.1 新增）

**核心问题**：当前只支持单一 `skills_root`（`~/.hermes/skills/`），需要同时追踪 Hermes 和 OpenClaw 共 4 个来源的 Skill。

#### 配置模型

```yaml
# config.yaml v1.0.1 更新

sources:
  hermes:
    label: "Hermes Agent"
    skills_root: "~/.hermes/skills"
    category_provider: filesystem   # 从 cat/ 目录结构推断
    manifest: .bundled_manifest     # 中心化 MD5 清单
    platform: hermes
    compact: false                  # 有分类层级
    watch_enabled: true

  openclaw-builtin:
    label: "OpenClaw Built-in"
    skills_root: "~/.npm-global/lib/node_modules/openclaw/skills"
    category_provider: fixed        # 统一归类为 "openclaw"
    manifest: null                  # 无中心化 manifest
    platform: openclaw
    compact: true                   # 扁平结构
    watch_enabled: false            # 内置技能只读，不监听
    readonly: true                  # 标记为只读，snapshot 跳过变更检测

  openclaw-installed:
    label: "OpenClaw Installed"
    skills_root: "~/.openclaw/skills"
    category_provider: fixed
    manifest: _meta.json            # ClawHub 元数据
    platform: openclaw
    compact: true
    watch_enabled: true

  openclaw-workspace:
    label: "OpenClaw Workspace"
    skills_root: "~/.openclaw/workspace/skills"
    category_provider: fixed
    manifest: null
    platform: openclaw
    compact: true
    resolve_symlinks: true          # 处理 gstack 的 symlink
    watch_enabled: true
```

**向后兼容**：如果 `sources` 未配置，回退到原有的单 `skills_root` 行为，platform 默认为 `"legacy"`。

**字段说明**：

| 字段 | 类型 | 说明 |
|------|------|------|
| `label` | string | 展示名称（Dashboard/CLI 显示） |
| `skills_root` | string | 源目录路径 |
| `category_provider` | `filesystem`/`fixed` | 分类提供方式 |
| `manifest` | string/null | Manifest 文件路径（相对 skills_root） |
| `platform` | string | 平台标签（`hermes`/`openclaw`） |
| `compact` | bool | 是否扁平结构（无 cat/ 层级） |
| `watch_enabled` | bool | 是否启用 inotify 监听 |
| `readonly` | bool | 是否只读（跳过 snapshot 变更检测） |
| `resolve_symlinks` | bool | 是否解析 symlink 到真实路径 |

#### 数据隔离

每个源独立维护自己的镜像目录：

```
data/skills/
├── hermes/                   # ~/.hermes/skills/ 的镜像
├── openclaw-builtin/         # npm-global/openclaw/skills/ 镜像
├── openclaw-installed/       # ~/.openclaw/skills/ 镜像
└── openclaw-workspace/       # ~/.openclaw/workspace/skills/ 镜像
```

每个源独立 git 提交，commit message 含源标签。

**验收标准**：
- [ ] `sources` 配置项支持多源
- [ ] 未配置 `sources` 时回退到单 `skills_root`
- [ ] 每个源独立 snapshot/watch/track-use
- [ ] 每个源独立 git 镜像目录
- [ ] symlink 解析正确（resolve_symlinks=true 时）

---

### F19：OpenClaw 平台适配（v1.0.1 新增）

#### 差异处理

| 差异点 | Hermes 做法 | OpenClaw 做法 |
|--------|-------------|---------------|
| 目录结构 | `cat/skill/` 层级 | 扁平（无 cat 目录） |
| manifest | `.bundled_manifest`（中心化） | `_meta.json`（每 skill 独立） |
| frontmatter | `metadata.hermes.tags` | `metadata.openclaw.emoji` |
| DESCRIPTION.md | 每分类一个 | 无 |
| symlink | 无 | 有（gstack 子 skill） |

#### OpenClaw 独有的字段解析

从 `_meta.json` 提取：`ownerId`, `slug`, `version`, `publishedAt`
从 `.clawhub/origin.json` 提取：来源追溯
从 `metadata.openclaw` 提取：`emoji`, `requires`, `install`

#### 分类映射

所有 OpenClaw skill 统一归类为 `"openclaw"` 大类，通过 source 进一步区分：

| source 字段 | 含义 |
|-------------|------|
| `builtin` | OpenClaw 内置技能 |
| `installed` | 从 ClawHub 安装 |
| `workspace` | 用户工作区开发 |

**验收标准**：
- [ ] OpenClaw 内置 skill 正确识别
- [ ] OpenClaw 已安装 skill 正确识别（含 _meta.json 元数据）
- [ ] OpenClaw workspace skill 正确识别（含 symlink 解析）
- [ ] 分类统一显示为 `"openclaw"` | `"openclaw/builtin"` 格式
- [ ] 重复 skill 去重（同名跨源仅统计一次）

---

### F20：OpenClaw Hook 使用追踪（v1.0.1 新增）

**核心问题**：inotify IN_ACCESS 无法可靠检测 OpenClaw Skill 的使用，因为：
1. OpenClaw 运行在 Node.js 进程中，大量使用文件缓存，不触发 SKILL.md 读取
2. 内置 skill 位于 npm-global 目录，Agent 通过打包后的 JS 加载，不走文件系统

**解决方案**：利用 OpenClaw 插件 Hook 系统中的 `after_tool_call` 实现精确使用追踪。

#### 原理

```
OpenClaw Agent 调用 Skill 注册的工具
       │
       ▼
after_tool_call 插件 Hook 触发
       │
       ├── toolName → 映射到所属 Skill
       ├── 记录调用时间、toolName、runId
       │
       ▼
  写入 skill_ops.log (op="use", platform="openclaw", use_source="plugin")
       │
       ▼
  hss db-sync → SQLite 更新 use_count + 1
```

#### OpenClaw Plugin 实现

```typescript
// hss-skill-tracker — OpenClaw 插件
import { definePluginEntry } from "openclaw/plugin-sdk/plugin-entry";
import { appendFile, mkdir } from "node:fs/promises";
import { join } from "node:path";

// 工具名 → Skill 名称映射表
// OpenClaw 的工具注册命名规范：通常 skillname_toolname
const TOOL_TO_SKILL_CACHE = new Map<string, string>();

function resolveToolToSkill(toolName: string): string | null {
  if (TOOL_TO_SKILL_CACHE.has(toolName)) {
    return TOOL_TO_SKILL_CACHE.get(toolName)!;
  }
  // 尝试从 toolName 推断：defuddle_parse → defuddle
  const parts = toolName.split("_");
  if (parts.length >= 2) {
    TOOL_TO_SKILL_CACHE.set(toolName, parts[0]);
    return parts[0];
  }
  return null;
}

export default definePluginEntry({
  id: "hss-skill-tracker",
  name: "HSS Skill Usage Tracker",
  description: "Records skill usage events to hss operations log",
  register(api) {
    const logPath = join(
      process.env.HOME || "/home/hw",
      ".hermes/logs/skill_ops.log"
    );

    api.on("after_tool_call", async (event) => {
      const skillName = resolveToolToSkill(event.toolName);
      if (!skillName) return;

      const entry = JSON.stringify({
        ts: new Date().toISOString(),
        op: "use",
        skill: skillName,
        category: "openclaw",
        platform: "openclaw",
        use_source: "plugin",
        tool_name: event.toolName,
      }) + "\n";

      await mkdir(join(logPath, ".."), { recursive: true });
      await appendFile(logPath, entry);
    });
  },
});
```

#### 局限性

| 场景 | Hook 检测 | 说明 |
|------|-----------|------|
| Skill 注册了工具并被调用 | ✅ 精确 | `after_tool_call` 直接捕获 |
| 纯知识型 Skill（无工具） | ❌ 无法检测 | 仅在 prompt 中贡献上下文 |
| Agent 决策阶段引用了 Skill | ❌ 无法判定 | 没有工具调用不会触发 |

**混合策略**：

```
OpenClaw use 追踪:
  ├── 有工具的技能 → after_tool_call 插件 Hook（精确，首选）
  └── 无工具/知识型 → inotify IN_ACCESS 兜底（近似，与 Hermes 同级）

Hermes use 追踪:
  └── inotify IN_ACCESS（保持 v1.0.0 行为不变）
```

#### 验收标准

- [ ] OpenClaw 插件注册成功，`openclaw hooks list` 可见
- [ ] 工具调用时正确写入 `skill_ops.log`（op="use", platform="openclaw"）
- [ ] `platform` 字段正确区分 Hermes 和 OpenClaw 的来源
- [ ] 工具名 → Skill 映射正确率 > 90%
- [ ] inotify 兜底路径同时生效

---

### F21：跨平台 Dashboard 与 CLI 筛选（v1.0.1 新增）

#### CLI 新增参数

```bash
hss stats --platform openclaw      # 只看 OpenClaw 平台
hss stats --platform hermes        # 只看 Hermes 平台（等效于 v1.0.0）
hss stats                          # 全局统计（合并双平台）

hss list --platform openclaw --source builtin
hss info defuddle --platform openclaw
hss track-use defuddle --platform openclaw
```

#### Dashboard 新增组件

| 组件 | 位置 | 内容 |
|------|------|------|
| 🎯 Platform 切换器 | 导航栏右侧 | `Hermes` / `OpenClaw` / `All` 下拉切换 |
| 📦 Skills 卡片 | 对应平台统计 | 各平台 Skill 总数 |
| 🔄 平台标记 | Skill 列表/详情 | 每个 Skill 前显示平台小标签（`H` / `O`） |
| 趋势图 | 所有趋势图 | 按选定平台过滤数据 |

#### API 新增参数

```
GET /api/stats?platform=openclaw
GET /api/skills?platform=openclaw&sort_by=use_count
GET /api/trends?platform=openclaw&days=30
GET /api/usage?platform=openclaw&days=7
GET /api/top-uses?platform=openclaw&n=10
```

`platform` 缺失时返回全局聚合（all 平台合并）。

#### 前端实现

```javascript
// 平台切换器
const platformSelector = document.getElementById('platform-selector');
platformSelector.addEventListener('change', async () => {
    const platform = platformSelector.value;  // "" | "hermes" | "openclaw"
    await refreshDashboard(platform);
});

async function refreshDashboard(platform) {
    const params = platform ? `?platform=${platform}` : '';
    const resp = await fetch(`/api/stats${params}`);
    // ...更新卡片、图表、事件列表
}
```

图表曲线在切换平台时使用 `Chart.js update()` 无缝切换，不重建画布。

#### 验收标准

- [ ] CLI `--platform` 参数正确过滤
- [ ] Dashboard 平台切换器工作正常
- [ ] 各平台统计数字与独立 SQL 查询一致
- [ ] platform=all 时总数为各平台之和
- [ ] 前端平滑切换，无闪烁

---

### 版本里程碑更新（v1.0.1）

| 阶段 | 内容 | 任务数 | 关键产出 |
|------|------|--------|----------|
| M1 | 项目骨架 + 三份设计文档 | — | ✅ v1.0.0 已完成 |
| M2–M7 | v1.0.0 全部实现 | 40 | ✅ 92 测试通过 |
| **M8** | **多源配置体系** | **5** | **config.py 支持 sources, 回退兼容** |
| **M9** | **OpenClaw 平台适配** | **4** | **snapshot/diff/watcher 多源循环** |
| **M10** | **OpenClaw Hook 插件** | **3** | **hss-skill-tracker TypeScript 插件** |
| **M11** | **CLI + Dashboard 平台筛选** | **4** | **--platform 参数 + 前端切换器** |
| **M12** | **集成测试 + v1.0.1 发布** | **3** | **跨平台 E2E 测试** |

**v1.0.1 总计**：~19 个新任务，预计 ~325 行核心变更

---

## 非功能需求

### N1：性能

| 操作 | 目标 |
|------|------|
| 初始快照（88 Skill, ~800 文件） | < 2s |
| 增量快照（无变更） | < 0.5s |
| 日志写入（单条） | < 1ms |
| SQLite 增量同步（100 条事件） | < 100ms |
| Dashboard 页面加载 | < 2s |
| Skill 详情页加载（含 MD 渲染） | < 1s |
| API 单次查询 | < 50ms |
| 日志 tail（最近 20 条） | < 10ms |

### N2：可靠性

- 日志写入使用 `fcntl.flock` 防止并发交错
- SQLite WAL 模式，支持读并发
- `hss snapshot` 和 `hss watch` 共享同一把文件锁
- 日志轮转与写入互斥

### N3：兼容性

- Python 3.10+
- Linux (WSL2) / macOS
- 浏览器：Chrome / Firefox / Edge 最新版
- 不依赖 Hermes Agent 运行状态

### N4：可维护性

| 模块 | 估算行数 |
|------|----------|
| CLI 入口 + 路由 | ~100 |
| 日志系统 | ~120 |
| SQLite 存储 | ~150 |
| 快照引擎 | ~180 |
| 统计引擎 | ~80 |
| Web API 路由 | ~150 |
| 前端 HTML/CSS/JS | ~1000 |

### N5：安全性

- 默认绑定 `127.0.0.1`
- `--host 0.0.0.0` 时控制台打印安全警告
- 不执行用户提交的代码

### N6：依赖策略

```
核心（必须）:
  Python 标准库
  - sqlite3 (内置)              SQLite 操作
  - json, hashlib, pathlib      日志/哈希/路径
  - fcntl                       文件锁
  - argparse, http.server        CLI/Web 基础

Web 后端（pip install）:
  - fastapi + uvicorn            Web 框架
  - python-markdown             SKILL.md → HTML
  - Pygments                    代码语法高亮
  - PyYAML                      配置文件解析

前端（CDN 引入，无需安装）:
  - Chart.js v4.x               ~80KB gzipped
  - highlight.js                ~25KB gzipped
  - Google Fonts (Inter, JetBrains Mono)
```

---

## 使用场景

### CLI

| 场景 | 命令 |
|------|------|
| 首次安装 | `hss snapshot --init` |
| 手动记录变更 | `hss snapshot` |
| 开启实时监听 | `hss watch` |
| 手动记录 Skill 使用 | `hss track-use <name>` |
| 手动同步数据库 | `hss db-sync` |
| 查看变更统计 | `hss stats --top 10` |
| 查看使用排名 | `hss stats --top-uses 10` |
| 查看日志 | `hss log --tail 20` |
| 清理旧日志 | `hss log --cleanup` |

### Web Dashboard

| 场景 | 操作 |
|------|------|
| 启动 Dashboard | `hss serve` |
| 查看仪表板 | 浏览器打开 `http://127.0.0.1:8742` |
| 阅读 Skill 完整文档 | Skills → 点击名称 → 📖 文档内容 |
| 了解 Skill 是什么、怎么用 | 详情页上半部，SKILL.md 完整渲染 |
| 查看变更趋势 | Dashboard 变更趋势图 |
| 查看使用趋势 | Dashboard 使用趋势图 |
| 查看 Top 活跃 Skill | Dashboard 🏆 变更排名 |
| 查看常用 Skills | Dashboard 🔥 使用排名 |

---

## 里程碑

| 阶段 | 内容 | 关键产出 |
|------|------|----------|
| M1 | 项目骨架 + 三份设计文档 | ✅ 已完成 |
| M2 | 日志系统 + 配置系统 + SQLite Schema | `src/log.py`, `src/config.py`, `src/db.py` |
| M3 | 快照引擎（集成日志写入 + SQLite 同步） | `src/snapshot.py`, `src/diff.py` |
| M4 | CLI 命令（stats/info/list/log/track-use） | `src/cli.py`, `src/stats.py`, `src/info.py` |
| M5 | Web 后端（FastAPI + API 路由 + Markdown 渲染 + 使用数据接口） | `src/server.py`, `src/api.py` |
| M6 | Web 前端（Dashboard 含 Uses 卡片+使用趋势+常用排名 + 列表 + 详情） | `templates/`, `static/` |
| M7 | 实时监听（IN_ACCESS 使用检测 + IN_MODIFY 变更检测）+ 集成测试 | `src/watcher.py`, v1.0.0 |

### 关键设计原则（已确定）

| 决策项 | 选择 | 理由 |
|--------|------|------|
| Web 框架 | **FastAPI + uvicorn** | 异步、自动 API 文档、类型安全 |
| Markdown 渲染 | **python-markdown + Pygments** | 生态成熟 |
| 图表库 | **Chart.js v4** | 轻量、API 简洁 |
| 前端架构 | **多页 SSR (Jinja2)** | 简单、无构建工具 |
| 数据存储 | **SQLite (WAL)** | 零配置、读并发 |
| 事件日志 | **JSONL + fcntl 文件锁** | 人类可读、易处理、并发安全 |
| CSS | **纯 CSS3 + 变量** | 零构建、高可维护 |
| 实时方案 | **轮询 (setInterval)** | 简单可靠 |
| 使用检测 | **inotify IN_ACCESS + 1秒防抖** | 无侵入、文件读取级，尽量多计 |

# Hermes Skill Stats — 任务分解

> 基于 REQUIREMENTS.md §里程碑 和 DESIGN.md §模块设计  
> 每个任务 = 单一的、可独立验证的工作单元

## ⚠️ 工作流程

```
执行当前阶段所有任务 → 到达检查点 → 停止编码 → 向石通汇报 → 石通确认 → 继续下一阶段
```

**每到一个里程碑，我会**：
1. 运行所有测试，确认通过
2. 整理本阶段成果（文件、测试结果、Git log）
3. 汇报给石通
4. **等待石通说「继续」才进入下一阶段**

**石通在每个检查点可以**：
- ✅ 确认通过 → 继续
- 🔧 要求调整 → 修改后重新汇报
- ❌ 推翻重来 → 回退代码

---

## 里程碑总览

| 里程碑 | 任务数 | 检查点 | 产出 |
|--------|--------|--------|------|
| **M2** 基础设施 | 11 (T2.1–T2.11) | 🏁 检查点 M2 | log.py + config.py + db.py（日志/SQLite就绪） |
| **M3** 快照引擎 | 4 (T3.1–T3.4) | 🏁 检查点 M3 | diff.py + snapshot.py（init/increment/git就绪） |
| **M4** CLI 命令 | 10 (T4.1–T4.10) | 🏁 检查点 M4 | cli.py + stats.py + info.py（11个CLI命令可用） |
| **M5** Web 后端 | 6 (T5.1–T5.6) | 🏁 检查点 M5 | server.py + api.py（10个API端点+MD渲染） |
| **M6** Web 前端 | 6 (T6.1–T6.6) | 🏁 检查点 M6 | 3个页面 + 实时刷新（Dashboard可用） |
| **M7** 监听+集成 | 3 (T7.1–T7.3) | 🏁 检查点 M7 | watcher.py + 集成测试（v1.0.0发布） |

---

## 阶段 M2：基础设施层（日志 + 配置 + SQLite Schema）

### T2.1 — 项目依赖安装与骨架

| 项 | 内容 |
|------|------|
| **范围** | 创建 `config.yaml`、`hss_config.example.yaml`，在 `pyproject.toml` 中声明依赖，安装到开发环境 |
| **产出文件** | `config.yaml`, `hss_config.example.yaml`, `pyproject.toml`（更新） |
| **完成标准** | 1. `pip install -e .` 成功<br>2. `python -c "from src import __init__"` 无报错<br>3. `config.yaml` 包含 log / polling / server / skills_root / data_dir 全部字段 |
| **测试方法** | 执行 `pip install -e .[dev]` 然后 `python -c "import fastapi, uvicorn, markdown, pygments, yaml; print('OK')"` |
| **通过标准** | 所有 import 成功，无 ModuleNotFoundError |

---

### T2.2 — 配置系统 `src/config.py`

| 项 | 内容 |
|------|------|
| **范围** | 实现 4 个 dataclass（`LogConfig`, `PollingConfig`, `ServerConfig`, `AppConfig`）+ `load_config()` 函数，支持 YAML 深度合并 |
| **产出文件** | `src/config.py` |
| **完成标准** | 1. 只传默认值 → 返回 `AppConfig` 默认实例<br>2. 提供 `config.yaml` → 字段被覆盖<br>3. 同时提供 `~/.hermes/hss_config.yaml` → 用户文件优先级 > 项目文件<br>4. 用户文件缺失的字段保持默认值<br>5. 路径中的 `~` 被展开 |
| **测试方法** | 在 `tests/test_config.py` 中 4 个场景：全默认、项目覆盖、用户覆盖、`~` 展开。用 `tmp_path` 创建临时 YAML |
| **通过标准** | 4 个场景全部通过，`load_config()` 无异常 |

---

### T2.3 — 日志系统 `src/log.py` — LogEntry 与 OpType

| 项 | 内容 |
|------|------|
| **范围** | 实现 `OpType` 枚举（6 种 op）+ `LogEntry` dataclass + `to_json()` 序列化 |
| **产出文件** | `src/log.py`（部分） |
| **完成标准** | 1. 创建各类型 `LogEntry` 能正确序列化为单行 JSON<br>2. `None` 字段不出现在 JSON 中<br>3. `op` 字段值使用小写字符串（`"create"` 而非 `"CREATE"`）<br>4. 6 种 op 全部可用 |
| **测试方法** | `python -c "from src.log import LogEntry, OpType; e=LogEntry(ts='2026-01-01T00:00:00.000Z', op=OpType.USE, skill='test', category='test', use_source='watch'); print(e.to_json())"` |
| **通过标准** | 输出为合法单行 JSON，无 None 字段，op 值为 `"use"` |

---

### T2.4 — 日志系统 `src/log.py` — OpsLog 写入 + 锁

| 项 | 内容 |
|------|------|
| **范围** | 实现 `OpsLog.write()` 和 `write_batch()`，`fcntl.flock` 排他锁，`fsync` 落盘 |
| **产出文件** | `src/log.py`（部分） |
| **完成标准** | 1. 单条 write → 日志文件新增一行合法 JSON<br>2. write_batch(88 条) → 文件新增 88 行<br>3. 并发安全：两个进程同时写不会交错<br>4. 父目录不存在时自动创建<br>5. 每次写入后 `os.fsync` 被调用 |
| **测试方法** | `tests/test_log.py`：<br>1. 单条写入后 `cat` 检查<br>2. 批量写入后 `wc -l` 验证行数<br>3. 用 `subprocess` 启动两个并发进程写同一文件，验证无交错行<br>4. 删除日志目录后写入，验证自动创建 |
| **通过标准** | 4 个测试全部通过 |

---

### T2.5 — 日志系统 `src/log.py` — 轮转（rotation）

| 项 | 内容 |
|------|------|
| **范围** | 实现 `_rotate_if_needed()` + `_rotate()`，按 `max_size_mb` 触发轮转 |
| **产出文件** | `src/log.py`（部分） |
| **完成标准** | 1. 文件达到 `max_size_mb` 时触发轮转<br>2. 轮转后 `skill_ops.log` 为空<br>3. `skill_ops.log.1` 是旧的当前文件<br>4. 旧轮转文件依次重命名（.N → .N+1）<br>5. 超出 `max_files` 的最旧文件被删除<br>6. 轮转过程中写入不中断（锁保护） |
| **测试方法** | `tests/test_log.py`：创建小 `max_size_mb=0.001`（1KB）配置，连续写入直到触发轮转 |
| **通过标准** | 轮转后文件列表正确（`.log` 空 + `.log.1` ~ `.log.N` 存在），无旧残留 |

---

### T2.6 — 日志系统 `src/log.py` — 读取 API

| 项 | 内容 |
|------|------|
| **范围** | 实现 `OpsLog.tail()` 和 `read_from()`，含日志 + 轮转文件的跨文件读取 |
| **产出文件** | `src/log.py`（部分） |
| **完成标准** | 1. `tail(20)` 返回最近 20 条<br>2. `tail(20, since="2026-05-01T00:00:00Z")` 只返回此后的记录<br>3. `read_from(offset=100)` 从字节偏移 100 开始读<br>4. 跨轮转文件正确拼接（从当前文件读到末尾后继续读 .1, .2...） |
| **测试方法** | `tests/test_log.py`：写入 50 条 → tail(10) → 验证 10 条 | tail 后写入 5 条再 read_from 验证增量 |
| **通过标准** | tail 正确数，read_from 正确增量 |

---

### T2.7 — 日志系统 `src/log.py` — 保留清理

| 项 | 内容 |
|------|------|
| **范围** | 实现 `cleanup()`，按 `retention_days` 删除过期记录 |
| **产出文件** | `src/log.py`（部分） |
| **完成标准** | 1. `retention_days=90` → 删除 >90 天的记录<br>2. `retention_days=0` → 不删除<br>3. 清理后日志文件仍为合法 JSONL<br>4. 跨越轮转文件的清理正确 |
| **测试方法** | `tests/test_log.py`：写入含不同 `ts` 的混合记录，设 `retention_days=30`，验证旧记录消失 |
| **通过标准** | 清理后文件行数正确，无格式损坏 |

---

### T2.8 — SQLite 存储 `src/db.py` — Schema 与连接

| 项 | 内容 |
|------|------|
| **范围** | 实现 `StatsDB.__init__()` + `connect()` + `init_schema()`，创建 4 张表 + 6 个索引 |
| **产出文件** | `src/db.py`（部分） |
| **完成标准** | 1. 首次调用 → 自动创建 `data/stats.db`<br>2. 重复调用 `init_schema()` 幂等（不报错）<br>3. WAL 模式开启（`PRAGMA journal_mode` 输出 `wal`）<br>4. 6 个索引全部存在 |
| **测试方法** | `tests/test_db.py`：新建数据库 → 验证 4 表 + 6 索引 | 再调 init_schema → 验证不报错 | `PRAGMA journal_mode` 验证 |
| **通过标准** | schema 完全匹配 DESIGN.md §2.4.1 |

---

### T2.9 — SQLite 存储 `src/db.py` — 事件应用（`_apply_entry`）

| 项 | 内容 |
|------|------|
| **范围** | 实现 `_apply_entry()` 对 6 种 op 的分支处理，幂等 |
| **产出文件** | `src/db.py`（部分） |
| **完成标准** | 1. `create` → `skills` 表 INSERT + `daily_stats.create` +1<br>2. `update` → `skills.update_count` +1 + `daily_stats.update` +1 + `last_seen` 更新<br>3. `delete` → `is_active=0` + `daily_stats.delete` +1<br>4. `rename` → `skills.name` 更新<br>5. `init` → 同 `create`<br>6. `use` → `skills.use_count` +1 + `last_used` + `daily_usage.uses` +1<br>7. 重复应用同一条日志不产生副作用（幂等） |
| **测试方法** | `tests/test_db.py`：逐 op 测试，每个 op 用真实 JSON 输入，验证 SQL 结果；重复应用 2 次验证幂等 |
| **通过标准** | 6 种 op 全部正确，幂等验证通过 |

---

### T2.10 — SQLite 存储 `src/db.py` — 增量同步 + 全量重建

| 项 | 内容 |
|------|------|
| **范围** | 实现 `sync_from_log()` + `rebuild_from_log()` + `_sync_cursor` 管理 |
| **产出文件** | `src/db.py`（部分） |
| **完成标准** | 1. 首次 `sync_from_log()` → 从日志第 0 行消费全部<br>2. 新增日志后再调 → 只消费新增部分<br>3. `rebuild_from_log()` → 清空全部表，从第 0 行重放，结果与增量同步一致<br>4. 100 条事件同步 < 100ms |
| **测试方法** | `tests/test_db.py`：写入 20 条日志 → sync → 验证 DB | 再写 5 条 → sync → 验证增量 | rebuild → 验证与增量结果一致 |
| **通过标准** | 增量/全量结果完全一致，重复 sync 不产生重复数据 |

---

### T2.11 — SQLite 存储 `src/db.py` — 查询 API

| 项 | 内容 |
|------|------|
| **范围** | 实现 `global_stats()`, `top_skills()`, `top_used_skills()`, `category_distribution()`, `trends()`, `usage_trends()`, `skill_detail()`, `skill_list()` |
| **产出文件** | `src/db.py`（部分） |
| **完成标准** | 1. `global_stats()` 返回 `{total_skills, total_creates, total_updates, total_deletes, total_uses}`<br>2. `top_skills(n)` 按 `update_count DESC` 返回<br>3. `top_used_skills(n)` 按 `use_count DESC` 返回<br>4. `trends(days)` 返回每日 `[date, creates, updates, deletes]`<br>5. `usage_trends(days)` 返回每日 `[date, uses]`<br>6. `skill_detail(name)` 返回单 Skill 完整统计<br>7. `skill_list(category, source, sort_by)` 支持过滤+排序 |
| **测试方法** | `tests/test_db.py`：先写入已知数据集，逐方法验证返回值。用 `--category`, `--sort_by` 等参数验证过滤逻辑 |
| **通过标准** | 7 个方法全部返回预期数据，过滤排序正确 |

---

### 🏁 检查点 M2：向石通汇报

> ⚠️ **到达里程碑 M2。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 11 个任务 (T2.1–T2.11) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git

**汇报内容**：
1. 本阶段完成了哪些模块/文件（log.py / config.py / db.py）
2. 运行了哪些测试，结果如何（pytest 输出摘要）
3. 当前 Git log（最近 3 条 commit）
4. 遇到了什么问题（如有）
5. 下一阶段 M3（快照引擎 4 个任务）准备做什么

**汇报后等待石通确认是否继续。**

---

## 阶段 M3：快照引擎

### T3.1 — 树级哈希 Diff `src/diff.py`

| 项 | 内容 |
|------|------|
| **范围** | 实现 `tree_hash(root) → dict[str, str]` + `diff_trees(source, baseline) → (added, modified, deleted)` + `group_by_skill(added, modified, deleted) → dict` |
| **产出文件** | `src/diff.py` |
| **完成标准** | 1. 相同目录两次 hash 完全一致<br>2. 修改文件内容 → hash 变化<br>3. 新增/修改/删除各一个文件 → diff_trees 正确分类<br>4. group_by_skill 正确聚合成 Skill 级变更 |
| **测试方法** | `tests/test_diff.py`：用 `fixtures/` 中的 mock skill 目录：<br>1. 空目录 hash = {}<br>2. 单文件 hash 正确<br>3. 修改 1 个 SKILL.md → modified set 包含该文件<br>4. 新增/删除 Skill 目录 → group_by_skill 返回正确 action |
| **通过标准** | 4 个场景全部通过 |

---

### T3.2 — 快照引擎 `src/snapshot.py` — 初始基线

| 项 | 内容 |
|------|------|
| **范围** | 实现 `snapshot(init=True)` 流程：扫描 → 日志 → SQLite → 拷贝文件 → Git commit |
| **产出文件** | `src/snapshot.py`（部分） |
| **完成标准** | 1. 扫描 `~/.hermes/skills/` 所有 SKILL.md<br>2. 为每个 Skill 生成 `LogEntry(op=INIT)` 并批量写入日志<br>3. `stats_db.sync_from_log()` 同步全部<br>4. 拷贝全部文件到 `data/skills/`<br>5. Git commit 生成，message 含 bundled/user-created 分类 |
| **测试方法** | `tests/test_snapshot.py`：用 `fixtures/source/`（含 3 bundled + 2 user-created mock skill）运行 `snapshot(init=True)`，验证：<br>- 5 条日志写入<br>- SQLite 含 5 条<br>- `data/skills/` 含 5 个目录<br>- Git commit 生成 |
| **通过标准** | 日志行数 = SQLite 记录数 = 文件目录数 = 5 |

---

### T3.3 — 快照引擎 `src/snapshot.py` — 增量快照

| 项 | 内容 |
|------|------|
| **范围** | 实现 `snapshot(init=False)` 流程：diff → 日志 → SQLite → 拷贝 → Git |
| **产出文件** | `src/snapshot.py`（部分） |
| **完成标准** | 1. 检测新增/修改/删除 Skill<br>2. 写入对应 `create`/`update`/`delete` 日志<br>3. SQLite 增量同步<br>4. 无变更时零输出零副作用<br>5. 重命名启发式检测（相似度 > 80%） |
| **测试方法** | `tests/test_snapshot.py`：在初始基线后：<br>1. 新增 1 个 Skill → 验证 create 日志 + SQLite<br>2. 修改 1 个 SKILL.md → 验证 update 日志<br>3. 删除 1 个 Skill → 验证 delete 日志<br>4. 无变更运行 → 验证 0 事件<br>5. 模拟 rename（内容相似 > 80%）→ 验证 rename 事件 |
| **通过标准** | 5 个场景全部正确 |

---

### T3.4 — 快照引擎 `src/snapshot.py` — Git 操作

| 项 | 内容 |
|------|------|
| **范围** | 实现 `git add data/skills/ && git commit`，处理 Git 不可用的情况 |
| **产出文件** | `src/snapshot.py`（部分） |
| **完成标准** | 1. 正常 Commit：正确的 diff 和 message<br>2. Git 不可用：打印警告，不中断 snapshot |
| **测试方法** | `tests/test_snapshot.py`：<br>1. 正常环境 → 验证 commit 存在 + message 正确<br>2. 暂时 PATH 中去掉 git → 验证警告输出 + 不崩溃 |
| **通过标准** | commit 正确 / 降级优雅 |

---

### 🏁 检查点 M3：向石通汇报

> ⚠️ **到达里程碑 M3。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 4 个任务 (T3.1–T3.4) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git

**汇报内容**：
1. 本阶段完成了 diff.py + snapshot.py（init / increment / git）
2. 用 fixture 数据验证：init → modify → snapshot 完整流程
3. 当前 Git log
4. 遇到的问题（如有）
5. 下一阶段 M4（CLI 命令 10 个任务）准备做什么

**汇报后等待石通确认是否继续。**

---

## 阶段 M4：CLI 命令

### T4.1 — CLI 入口 `src/cli.py` — 命令路由

| 项 | 内容 |
|------|------|
| **范围** | 实现 argparse 命令路由，所有子命令框架 |
| **产出文件** | `src/cli.py` |
| **完成标准** | 1. `hss --help` 输出所有子命令<br>2. `hss snapshot --help` 输出 snapshot 帮助<br>3. `hss serve --help` 含 `--port` `--host`<br>4. 不存在的子命令输出错误提示 |
| **测试方法** | `python -m src.cli --help` | `python -m src.cli snapshot --help` | `python -m src.cli nonexistent` |
| **通过标准** | help 输出完整，错误处理正确 |

---

### T4.2 — CLI 命令 `hss snapshot --init`

| 项 | 内容 |
|------|------|
| **范围** | 连接 `snapshot(init=True)` 到 CLI |
| **产出文件** | `src/cli.py`（部分） |
| **完成标准** | 执行 `hss snapshot --init` 完整输出如 REQ §F1 |
| **测试方法** | 在 fixtures 环境运行，验证终端输出含 "📸 Initial baseline" + "88 log entries" + "SQLite initialized" + commit hash |
| **通过标准** | 输出格式匹配 REQ F1 |

---

### T4.3 — CLI 命令 `hss snapshot`（增量）

| 项 | 内容 |
|------|------|
| **范围** | 连接 `snapshot(init=False)` 到 CLI |
| **产出文件** | `src/cli.py`（部分） |
| **完成标准** | 执行后输出如 REQ §F2 |
| **测试方法** | 模拟变更后运行，验证 "✨ Created" / "🔄 Updated" / "🗑️ Deleted" |
| **通过标准** | 输出格式匹配 |

---

### T4.4 — CLI 命令 `hss stats`

| 项 | 内容 |
|------|------|
| **范围** | 实现 `hss stats [--skill X] [--category X] [--since X] [--top N] [--top-uses N]` |
| **产出文件** | `src/stats.py` |
| **完成标准** | 1. `hss stats` → 表格化全局统计<br>2. `hss stats --top 10` → 修改次数 Top 10<br>3. `hss stats --top-uses 10` → 使用次数 Top 10<br>4. CJK 字符宽度正确处理<br>5. 数据来自 SQLite |
| **测试方法** | `tests/test_stats.py`：用 fixture DB 验证输出数字与 SQL 直接查询一致 |
| **通过标准** | 数字精确，表格对齐 |

---

### T4.5 — CLI 命令 `hss info <name>`

| 项 | 内容 |
|------|------|
| **范围** | 实时读取 SKILL.md + SQLite 统计，格式化输出 |
| **产出文件** | `src/info.py` |
| **完成标准** | 1. 显示 metadata（name/desc/version/author/category/tags/related）<br>2. 显示统计（create/update/delete/use 次数）<br>3. 显示文件清单 + 大小<br>4. 缺失字段用 `-` 占位<br>5. 不存在的 Skill 友好提示 |
| **测试方法** | `tests/test_info.py`：已知 fixture Skill 验证输出内容 |
| **通过标准** | 所有字段完整，容错不崩溃 |

---

### T4.6 — CLI 命令 `hss list`

| 项 | 内容 |
|------|------|
| **范围** | `hss list [--category X] [--source X] [--modified] [--sort-by X]` |
| **产出文件** | `src/stats.py`（部分） |
| **完成标准** | 1. 正确过滤 + 排序<br>2. `bundled(M)` 标记只对 hash 变化的 bundled skill 显示 |
| **测试方法** | `tests/test_stats.py`：验证每种过滤组合 |
| **通过标准** | 过滤排序正确，标记正确 |

---

### T4.7 — CLI 命令 `hss log` 与 `hss log --cleanup`

| 项 | 内容 |
|------|------|
| **范围** | `hss log [--tail N] [--since X]` + `hss log --cleanup` |
| **产出文件** | `src/cli.py`（部分） |
| **完成标准** | 1. `hss log --tail 20` 显示最近 20 条<br>2. `hss log --since 2026-05-01` 过滤<br>3. `hss log --cleanup` 执行清理并报告删除行数 |
| **测试方法** | 终端手动验证 |
| **通过标准** | 输出正确 |

---

### T4.8 — CLI 命令 `hss track-use <name>`

| 项 | 内容 |
|------|------|
| **范围** | 手动写入 `use` 日志事件 |
| **产出文件** | `src/cli.py`（部分） |
| **完成标准** | 1. `hss track-use humanizer` → skill_ops.log 新增一条 `op=use, source=manual`<br>2. 不存在的 Skill 友好提示<br>3. 写完后自动 `db-sync` 更新 SQLite |
| **测试方法** | `tests/test_snapshot.py`：track-use → 验证日志行 → 验证 SQLite use_count +1 |
| **通过标准** | 日志 + SQLite 双验证通过 |

---

### T4.9 — CLI 命令 `hss db-sync` 与 `hss db-rebuild`

| 项 | 内容 |
|------|------|
| **范围** | `hss db-sync` 手动增量同步 + `hss db-rebuild` 全量重建 |
| **产出文件** | `src/cli.py`（部分） |
| **完成标准** | 1. `db-sync` → 输出处理条数<br>2. `db-rebuild` → 清空 + 全量重放，结果与增量一致 |
| **测试方法** | 终端 + 验证 SQLite |
| **通过标准** | rebuild 后数据与 sync 完全一致 |

---

### T4.10 — CLI 命令 `hss config`

| 项 | 内容 |
|------|------|
| **范围** | `hss config` 显示当前生效配置，`hss config --path` 显示文件路径 |
| **产出文件** | `src/cli.py`（部分） |
| **完成标准** | 输出为 YAML 格式的当前生效配置 |
| **测试方法** | 终端验证 |
| **通过标准** | 显示内容与 `config.yaml` + 用户覆盖 合并结果一致 |

---

### 🏁 检查点 M4：向石通汇报

> ⚠️ **到达里程碑 M4。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 10 个任务 (T4.1–T4.10) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git

**汇报内容**：
1. 完整的 `hss --help` 输出截图/文字
2. 关键命令演示：`hss snapshot --init` / `hss stats --top-uses 10` / `hss info <name>` / `hss track-use <name>`
3. 当前 Git log
4. 遇到的问题（如有）
5. 下一阶段 M5（Web 后端 6 个任务）准备做什么

**汇报后等待石通确认是否继续。**

---

## 阶段 M5：Web 后端

### T5.1 — FastAPI 应用骨架 `src/server.py`

| 项 | 内容 |
|------|------|
| **范围** | FastAPI 应用创建、Jinja2 模板引擎、静态文件挂载、中间件注入 config/db/ops_log |
| **产出文件** | `src/server.py` |
| **完成标准** | 1. `hss serve` 启动成功<br>2. `http://127.0.0.1:8742/` 返回 200<br>3. 模板能 `{{ config.polling.interval_seconds }}` 渲染<br>4. 端口占用时友好退出<br>5. `--host 0.0.0.0` 打印安全警告 |
| **测试方法** | `curl http://127.0.0.1:8742/` + 启动后 `Ctrl+C` |
| **通过标准** | 返回 200，Ctrl+C 退出无残留 |

---

### T5.2 — API 路由 — 统计 + 列表 `src/api.py`

| 项 | 内容 |
|------|------|
| **范围** | `GET /api/stats`, `GET /api/skills`, `GET /api/skills/<name>` |
| **产出文件** | `src/api.py`（部分） |
| **完成标准** | 1. `/api/stats` → `{ok: true, data: {total_skills, total_creates, ...}}`<br>2. `/api/skills` → Skill 列表，支持 `?category=X&sort_by=Y`<br>3. `/api/skills/<name>` → 统计 + 文件列表 |
| **测试方法** | `tests/test_api.py`：用 TestClient 发请求，验证 JSON 格式和字段 |
| **通过标准** | 3 个端点全部返回正确 JSON |

---

### T5.3 — API 路由 — 趋势 + 使用 `src/api.py`

| 项 | 内容 |
|------|------|
| **范围** | `GET /api/trends`, `GET /api/usage`, `GET /api/top-uses`, `GET /api/events`, `GET /api/config` |
| **产出文件** | `src/api.py`（部分） |
| **完成标准** | 1. `/api/trends?days=30` → 每日变更数据<br>2. `/api/usage?days=30` → 每日使用数据<br>3. `/api/top-uses?n=10` → Top N 常用 Skills<br>4. `/api/events?since=...` → 日志 tail<br>5. `/api/config` → 轮询间隔等 |
| **测试方法** | `tests/test_api.py`：逐端点验证 |
| **通过标准** | 5 个端点格式正确 |

---

### T5.4 — Markdown 渲染 `src/api.py`

| 项 | 内容 |
|------|------|
| **范围** | `GET /api/skills/<name>/content` — 读取真实 SKILL.md，Python-Markdown + Pygments 渲染 |
| **产出文件** | `src/api.py`（部分） |
| **完成标准** | 1. 正文 Markdown → 正确 HTML<br>2. 代码块有语法高亮 class<br>3. YAML frontmatter 被去掉<br>4. 不存在的 Skill → 404 |
| **测试方法** | 用 fixture SKILL.md（含代码块）请求，检查 HTML 含 `<pre><code class="language-python">` |
| **通过标准** | HTML 正确渲染，高亮语言标记存在 |

---

### T5.5 — 附属文件读取

| 项 | 内容 |
|------|------|
| **范围** | `GET /api/skills/<name>/file/<path>` — 读取 `references/`/`scripts/` 等 |
| **产出文件** | `src/api.py`（部分） |
| **完成标准** | 1. 存在的文件 → 返回内容 + Content-Type<br>2. 不存在的文件 → 404<br>3. 二进制文件 → `application/octet-stream` |
| **测试方法** | 请求 fixture 中的已知 references 文件 |
| **通过标准** | 内容正确，Content-Type 正确 |

---

### T5.6 — 错误处理 + 404 页面

| 项 | 内容 |
|------|------|
| **范围** | 全局异常处理、404 页面、API 错误响应 |
| **产出文件** | `src/server.py`（部分） |
| **完成标准** | 1. 不存在的路由 → 404 JSON/HTML<br>2. 不存在的 Skill → `{ok: false, error: "Skill 'X' not found"}` |
| **测试方法** | `curl http://127.0.0.1:8742/api/skills/nonexistent` |
| **通过标准** | HTTP 404 + 正确 JSON |

---

### 🏁 检查点 M5：向石通汇报

> ⚠️ **到达里程碑 M5。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 6 个任务 (T5.1–T5.6) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git

**汇报内容**：
1. `hss serve` 启动成功，浏览器可访问
2. 关键 API 端点 curl 验证：`/api/stats` `/api/skills` `/api/trends` `/api/usage` `/api/top-uses` `/api/events`
3. Markdown 渲染验证（`/api/skills/<name>/content` 返回正确 HTML）
4. 当前 Git log
5. 下一阶段 M6（Web 前端 6 个任务）准备做什么

**汇报后等待石通确认是否继续。**

---

## 阶段 M6：Web 前端

### T6.1 — 基础模板 `templates/base.html`

| 项 | 内容 |
|------|------|
| **范围** | 导航栏 + CSS 变量体系 + Google Fonts + Chart.js/highlight.js CDN + 全局 JS 工具 |
| **产出文件** | `templates/base.html`, `static/app.css` |
| **完成标准** | 1. 深色主题（背景 `#0a0e17`）<br>2. CSS 变量全部定义<br>3. 导航栏固定顶部 + 毛玻璃<br>4. 导航链接：Dashboard / Skills<br>5. Inter + JetBrains Mono 字体加载 |
| **测试方法** | 浏览器打开任意页面，DevTools 检查 CSS 变量、字体加载、无 console 错误 |
| **通过标准** | 色彩体系符合 REQ §F16，字体正确加载 |

---

### T6.2 — 导航栏组件 + 卡片/标签/时间线 CSS

| 项 | 内容 |
|------|------|
| **范围** | 完整样式：卡片（半透明边框+微光）、统计卡片（大数字）、标签（胶囊形）、时间线、代码块 |
| **产出文件** | `static/app.css`（更新） |
| **完成标准** | 1. `.card` 有 `rgba(6,182,212,0.08)` 边框 + `box-shadow`<br>2. `.stat-card .number` 36px 粗体等宽<br>3. `.tag` 胶囊形 `<12px`<br>4. `.timeline` 竖线 + 圆点<br>5. 代码块 `#0d1117` 背景 |
| **测试方法** | 浏览器审查元素，逐类验证 |
| **通过标准** | 所有类渲染正确 |

---

### T6.3 — Dashboard 页面 `templates/dashboard.html`

| 项 | 内容 |
|------|------|
| **范围** | 完整仪表板：5 张统计卡片 + 变更趋势图 + 使用趋势图 + 变更活跃 Top 10 + 常用 Skills + 分类分布 + 最近事件 |
| **产出文件** | `templates/dashboard.html` |
| **完成标准** | 1. 5 张卡片数字来自 `/api/stats`<br>2. 变更趋势图 Chart.js 折线图（3 条线）<br>3. 使用趋势图 Chart.js 折线图（1 条紫色线）<br>4. 排行榜点击跳转详情<br>5. 分类分布柱状图<br>6. 最近事件列表（含 use 事件）<br>7. 7/30/90 天切换按钮 |
| **测试方法** | 浏览器：验证数据加载、图表渲染、切换按钮功能、排行榜链接跳转 |
| **通过标准** | 所有组件加载无 console 错误，图表完整 |

---

### T6.4 — Dashboard 实时刷新

| 项 | 内容 |
|------|------|
| **范围** | `setInterval` 轮询 `/api/stats` + `/api/events`，Chart.js `update('none')` 平滑更新 |
| **产出文件** | `templates/dashboard.html`（内联 JS） |
| **完成标准** | 1. 按 `polling.interval_seconds` 自动刷新<br>2. 图表不重建（无闪烁）<br>3. 卡片数字动画过渡<br>4. 倒计时进度条<br>5. 手动刷新按钮即时触发<br>6. 连续 3 次失败显示警告横幅 |
| **测试方法** | 浏览器：修改 SQLite 数据 → 等待自动刷新 → 验证 UI 更新 | 断网 → 验证警告出现 |
| **通过标准** | 自动/手动刷新正常，失败警告出现 |

---

### T6.5 — Skill 列表页 `templates/skills.html`

| 项 | 内容 |
|------|------|
| **范围** | 分类标签栏 + 搜索框 + 来源过滤 + Skill 卡片列表 |
| **产出文件** | `templates/skills.html` |
| **完成标准** | 1. 分类标签点击即时过滤<br>2. 搜索匹配 name + description<br>3. 来源过滤 bundled / modified / user-created<br>4. 按名称/更新次数/使用次数排序<br>5. 卡片含 name + desc + source 标记 + stats + tags<br>6. 点击进入详情 |
| **测试方法** | 浏览器：切换分类 → 卡片变化 | 输入搜索 → 卡片过滤 | 点击卡片 → 跳转详情 |
| **通过标准** | 过滤 < 100ms，搜索正确，跳转正确 |

---

### T6.6 — Skill 详情页 `templates/skill_detail.html`

| 项 | 内容 |
|------|------|
| **范围** | 四栏布局：文档内容（60%）+ 统计/文件/时间线（40%） |
| **产出文件** | `templates/skill_detail.html` |
| **完成标准** | 1. 📖 SKILL.md 完整渲染（Markdown → HTML + 代码高亮）<br>2. 📊 变更统计卡片（create/update/delete/use）<br>3. 📁 文件清单（SKILL.md + references + 大小）<br>4. 📜 变更时间线（竖线 + 圆点）<br>5. 🔢 使用次数 + 最后使用时间<br>6. 不存在的 Skill → 404 页面 |
| **测试方法** | 浏览器：已知 fixture Skill → 验证四栏渲染 | 未知名称 → 404 |
| **通过标准** | 文档渲染完整，代码着色，时间线正确 |

---

### 🏁 检查点 M6：向石通汇报

> ⚠️ **到达里程碑 M6。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 6 个任务 (T6.1–T6.6) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git

**汇报内容**：
1. Dashboard 首页截图：5 张卡片 + 变更趋势 + 使用趋势 + 排行榜 + 事件列表
2. Skills 列表页：分类切换 + 搜索 + 排序 功能演示
3. Skill 详情页：文档渲染 + 代码高亮 + 时间线 效果
4. 实时刷新：修改数据后等待自动更新，验证倒计时
5. 当前 Git log
6. 下一阶段 M7（实时监听 + 集成测试 3 个任务）准备做什么

**汇报后等待石通确认是否继续。**

---

## 阶段 M7：实时监听 + 集成测试

### T7.1 — 文件监听 `src/watcher.py`

| 项 | 内容 |
|------|------|
| **范围** | 实现 `hss watch`：双通道 inotify（IN_ACCESS → use | IN_MODIFY → snapshot） |
| **产出文件** | `src/watcher.py` |
| **完成标准** | 1. 检测到 SKILL.md 修改 → 自动调用 snapshot<br>2. 500ms 防抖合并短时间内多次修改<br>3. 检测到 SKILL.md IN_ACCESS → 写入 use 日志<br>4. 1 秒防抖消除 I/O 噪音<br>5. `Ctrl+C` 优雅退出 |
| **测试方法** | 启动 watch → `echo "test" >> SKILL.md` → 验证 use 日志产生 | 修改 SKILL.md 内容 → 验证 update 日志产生 |
| **通过标准** | 修改检测 + 使用检测 均正确，防抖正确 |

---

### T7.2 — 端到端集成测试

| 项 | 内容 |
|------|------|
| **范围** | 完整流程：init → modify → snapshot → stats → serve → API |
| **产出文件** | `tests/test_integration.py` |
| **完成标准** | 1. snapshot --init 正确初始化<br>2. 修改 fixture Skill → snapshot → 日志 + SQLite + Git<br>3. serve 启动 → Dashboard API 返回正确数据<br>4. 停止后无残留进程 |
| **测试方法** | pytest 脚本：用 fixture 目录模拟完整生命周期 |
| **通过标准** | 全流程无异常，数据一致 |

---

### T7.3 — `pyproject.toml` console_scripts 入口

| 项 | 内容 |
|------|------|
| **范围** | `pip install -e .` 后 `hss` 命令可以从任意目录直接调用 |
| **产出文件** | `pyproject.toml`（更新） |
| **完成标准** | `which hss` 返回可执行路径 |
| **测试方法** | `pip install -e . && hss --help` |
| **通过标准** | help 输出正常 |

---

### 🏁 检查点 M7：向石通汇报（最终里程碑）

> ⚠️ **到达最终里程碑 M7。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 3 个任务 (T7.1–T7.3) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git
- [ ] `hss` 命令可在任意目录直接调用

**汇报内容**：
1. `hss watch` 运行效果：修改文件自动生成日志，IN_ACCESS 自动生成 use 事件
2. 端到端集成测试结果：init → modify → snapshot → serve → API 全流程通过
3. `hss --help` 最终输出
4. 完整的 Git log
5. 项目文件结构（`find . -not -path './.git/*' | sort`）
6. 准备发布 v1.0.0

**汇报后等待石通确认是否完成。**

---

## 任务依赖关系

```
M2:
T2.1 (依赖安装) ──┬── T2.2 (config)
                  ├── T2.3 (LogEntry) ── T2.4 (write+lock) ── T2.5 (rotation) ── T2.6 (tail) ── T2.7 (cleanup)
                  └── T2.8 (db schema) ── T2.9 (_apply_entry) ── T2.10 (sync) ── T2.11 (queries)

M3:
T2.5 + T2.11 ──┬── T3.1 (diff)
                ├── T3.2 (init snapshot) ── T3.3 (incre snapshot) ── T3.4 (git)

M4:
T3.3 + T2.11 ── T4.1 (cli route) ──┬── T4.2 (init cmd)
                                     ├── T4.3 (snapshot cmd)
                                     ├── T4.4 (stats cmd)
                                     ├── T4.5 (info cmd)
                                     ├── T4.6 (list cmd)
                                     ├── T4.7 (log cmd)
                                     ├── T4.8 (track-use cmd)
                                     ├── T4.9 (db-sync cmd)
                                     └── T4.10 (config cmd)

M5:
T2.11 ── T5.1 (server) ──┬── T5.2 (stats+list api)
                          ├── T5.3 (trends+events api)
                          ├── T5.4 (markdown)
                          ├── T5.5 (files)
                          └── T5.6 (errors)

M6:
T5.1 + T5.2 + T5.3 ── T6.1 (base template) ──┬── T6.2 (component CSS)
                                               ├── T6.3 (dashboard) ── T6.4 (real-time)
                                               ├── T6.5 (skills list)
                                               └── T6.6 (skill detail)

M7:
T3.3 + T7.2 ── T7.1 (watcher) ── T7.2 (integration) ── T7.3 (entry point)
```

---

## 总任务统计

| 阶段 | 任务数 | 预估代码量 |
|------|--------|-----------|
| M2 基础设施 | 11 | ~600 行 |
| M3 快照引擎 | 4 | ~350 行 |
| M4 CLI 命令 | 10 | ~400 行 |
| M5 Web 后端 | 6 | ~400 行 |
| M6 Web 前端 | 6 | ~800 行 |
| M7 监听+测试 | 3 | ~250 行 |
| **合计** | **40** | **~2800 行** |

---

## 审查说明

- 每个任务都有明确的「完成标准」和「测试方法」，可直接用于 code review
- 任务依赖关系见上文依赖图——标有依赖的任务必须按顺序执行
- 同一阶段内无依赖关系的任务可以并行
- M2 是最关键阶段（日志+DB），建议优先完成并通过全部测试再进入 M3

---

# v1.0.1 双平台支持

> 在 v1.0.0 已完成的基础上，扩展为双平台（Hermes + OpenClaw）支持的版本。

## 里程碑总览

| 里程碑 | 任务数 | 检查点 | 产出 |
|--------|--------|--------|------|
| **M8** 多源配置体系 | 5 (T8.1–T8.5) | 🏁 检查点 M8 | config.py 多源模式 + LogEntry platform + Schema v3 + DB 查询过滤 + 源路由 |
| **M9** OpenClaw 平台适配 | 4 (T9.1–T9.4) | 🏁 检查点 M9 | snapshot/watcher/diff 多源循环 + flat scanner + symlink 解析 |
| **M10** OpenClaw Hook 插件 | 3 (T10.1–T10.3) | 🏁 检查点 M10 | hss-skill-tracker 插件 + handler + 集成测试 |
| **M11** CLI + Dashboard 平台筛选 | 4 (T11.1–T11.4) | 🏁 检查点 M11 | --platform 参数 + API 过滤 + 前端切换器 |
| **M12** 集成测试 + v1.0.1 发布 | 3 (T12.1–T12.3) | 🏁 检查点 M12 | 跨平台 E2E 测试 + Schema 迁移 + v1.0.1 发布 |

---

## 阶段 M8：多源配置体系

### T8.1 — 配置系统 `src/config.py` 多源模式

| 项 | 内容 |
|------|------|
| **范围** | 新增 `SkillSourceConfig` dataclass + `AppConfig.sources` 字段 + `load_config()` 多源加载 + 向后兼容（单 `skills_root` 自动转为 legacy 源） |
| **产出文件** | `src/config.py` |
| **完成标准** | 1. `SkillSourceConfig` 包含 label/skills_root/category_provider/manifest/platform/compact/watch_enabled/readonly/resolve_symlinks 全部字段<br>2. 提供 `sources` 配置 → 加载为 `dict[str, SkillSourceConfig]`<br>3. 不提供 `sources` 但提供 `skills_root` → 自动构造单 legacy 源<br>4. 既不提供 `sources` 也不提供 `skills_root` → 使用默认值构造 legacy 源<br>5. `AppConfig.get_source_keys()` 返回所有源 key<br>6. `AppConfig.get_source(key)` 返回对应 `SkillSourceConfig`
7. `AppConfig.active_platforms` 返回去重后的平台列表 |
| **测试方法** | `tests/test_config.py`：<br>1. 用 `tmp_path` 创建含完整 `sources` 的 YAML → 验证 4 个源全部加载正确<br>2. 创建只有 `skills_root` 的 YAML → 验证自动构造 1 个 legacy 源<br>3. 不创建任何配置文件 → 验证默认构造 1 个 legacy 源<br>4. 验证 `get_source("hermes")` 返回的 `SkillSourceConfig` 中 platform="hermes"<br>5. 验证 `active_platforms` 返回 `["hermes", "openclaw"]` (去重后) |
| **通过标准** | 5 个场景全部通过，向后兼容测试通过 |

---

### T8.2 — 日志系统 `src/log.py` + platform 字段

| 项 | 内容 |
|------|------|
| **范围** | `LogEntry` 新增 `platform` 字段，`to_json()` 序列化包含该字段，`use_source` 新增 `"plugin"` 枚举值 |
| **产出文件** | `src/log.py`（部分） |
| **完成标准** | 1. `LogEntry(platform="hermes")` → JSON 包含 `"platform": "hermes"`<br>2. `LogEntry(platform=None)` → JSON 不含 platform 字段（向后兼容）<br>3. `LogEntry(use_source="plugin")` → JSON 包含 `"use_source": "plugin"`<br>4. 现有 `LogEntry(use_source="watch")` 仍然正确序列化为 `"use_source": "watch"`<br>5. 现有 test_log.py 全部通过（向后兼容） |
| **测试方法** | `tests/test_log.py` 新增：<br>1. `python -c "from src.log import LogEntry, OpType; e=LogEntry(ts='...', op=OpType.USE, skill='test', category='t', platform='openclaw', use_source='plugin'); print(e.to_json())"`<br>2. 验证 JSON 含 `"platform": "openclaw"` 和 `"use_source": "plugin"`<br>3. 创建无 platform 的 LogEntry → 验证 JSON 不含 platform<br>4. 运行完整 test_log.py → 确认 0 失败 |
| **通过标准** | JSON 序列化正确，新旧格式兼容，全部已有测试通过 |

---

### T8.3 — SQLite Schema v3 + platform 列

| 项 | 内容 |
|------|------|
| **范围** | `StatsDB.init_schema()` 升级为 Schema v3：`skills` 表新增 `platform` 和 `source_key` 列 + 复合主键 `(name, platform, source_key)`；`daily_stats` 和 `daily_usage` 表新增同名列 + 复合主键；新增 `idx_skills_platform` 和 `idx_skills_source_key` 索引 |
| **产出文件** | `src/db.py`（部分） |
| **完成标准** | 1. 全新 `init_schema()` → 5 表 8 索引全部创建完成<br>2. `skills` 表 DDL 包含 `platform TEXT NOT NULL` 和 `source_key TEXT NOT NULL`<br>3. `skills` 表主键为 `(name, platform, source_key)` 复合主键<br>4. `daily_stats` 和 `daily_usage` 表主键包含 platform 和 source_key<br>5. 同名的两个 skill（如 hermes 与 openclaw 各有 defuddle）可共存 |
| **测试方法** | `tests/test_db.py` 新增：<br>1. 初始化 Schema v3 → `.tables` 查询确认 5 表<br>2. `PRAGMA index_list` 确认 8 个索引<br>3. 插入两条同名不同 platform 的 skill 记录 → 两条都存在<br>4. `PRAGMA table_info(skills)` 确认 platform 和 source_key 列存在<br>5. 重复调用 `init_schema()` → 不报错（幂等） |
| **通过标准** | Schema v3 完全匹配 DESIGN.md §2.4.1，同名跨平台 skill 正常共存 |

---

### T8.4 — SQLite 查询 API + platform 过滤

| 项 | 内容 |
|------|------|
| **范围** | `StatsDB.global_stats()`, `top_skills()`, `top_used_skills()`, `skill_detail()`, `skill_list()`, `trends()`, `usage_trends()` 全部增加可选的 `platform` 参数。`platform=None` 返回全局聚合；`platform="hermes"` 只返回 hermes 数据。 |
| **产出文件** | `src/db.py`（部分） |
| **完成标准** | 1. `global_stats(platform="hermes")` → 只统计 platform=hermes 的记录<br>2. `global_stats(platform=None)` → 统计所有平台（与 v1.0.0 行为一致）<br>3. `skill_list(platform="openclaw", sort_by="use_count")` → 只返回 openclaw 的 skill<br>4. `skill_detail("defuddle", platform="openclaw")` → 返回 openclaw 的 defuddle<br>5. `trends(days=30, platform="hermes")` → 只返回 hermes 的 daily_stats<br>6. `usage_trends(days=7, platform="openclaw")` → 只返回 openclaw 的 daily_usage |
| **测试方法** | `tests/test_db.py` 新增：<br>1. 插入 hermes + openclaw 各 3 条 skill 数据<br>2. 逐个方法测试 platform 过滤精度<br>3. `platform=None` 验证返回总数为 6（两平台之和）<br>4. `platform="hermes"` 验证返回 3<br>5. 不传 platform 参数（默认值）验证与 `None` 相同 |
| **通过标准** | 每个查询 API 的 platform 过滤正确，默认行为与 v1.0.0 完全一致 |

---

### T8.5 — 多源文件系统路由

| 项 | 内容 |
|------|------|
| **范围** | 实现 `_find_skill_root(config, skill_name, platform)` 函数：根据 platform 查找指定 skill 所在的源目录。支持跨源同名 skill 的精确查找。 |
| **产出文件** | `src/api.py`（部分）或 `src/utils.py`（新增） |
| **完成标准** | 1. `_find_skill_root(config, "defuddle", platform="openclaw")` → 返回 openclaw 对应的根目录<br>2. `_find_skill_root(config, "defuddle", platform=None)` → 返回第一个找到的目录（优先级：hermes > openclaw-workspace > openclaw-installed > openclaw-builtin）<br>3. 不存在的 skill + 指定 platform → 返回 None<br>4. 不存在的 skill + 不指定 platform → 返回 None |
| **测试方法** | 用 fixtures 目录模拟多源结构：<br>1. 在 hermes 源和 openclaw 源各放一个同名 skill → 验证指定 platform 精确查找<br>2. 验证未指定 platform 时按优先级查找<br>3. 验证不存在的 skill 返回 None |
| **通过标准** | 4 个场景全部正确，精确查找优先、全局查找按优先级降级 |

---

### 🏁 检查点 M8：向石通汇报

> ⚠️ **到达里程碑 M8。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 5 个任务 (T8.1–T8.5) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git

**汇报内容**：
1. config.py 多源加载：展示 4 个源配置 + 向后兼容
2. LogEntry platform 字段序列化测试结果
3. Schema v3 建表结果：5 表 8 索引 + 同名跨平台 skill 共存
4. 查询 API platform 过滤测试结果
5. 多源路由测试结果
6. 下一阶段 M9（OpenClaw 平台适配 4 个任务）准备做什么

**汇报后等待石通确认是否继续。**

---

## 阶段 M9：OpenClaw 平台适配

### T9.1 — 多源快照引擎 `src/snapshot.py`

| 项 | 内容 |
|------|------|
| **范围** | 将 `snapshot(init=False)` 改为循环多源：支持 `source_key` 参数指定单个源，不指定时循环所有源。每个源独立 diff/日志/同步/镜像/Git。 |
| **产出文件** | `src/snapshot.py`（更新） |
| **完成标准** | 1. `snapshot(source_key="hermes", init=True)` → 只扫描 Hermes 源并建立基线<br>2. `snapshot()`（无参数）→ 循环所有 `watch_enabled=true` 的源<br>3. 每个源写入的日志条目含对应的 `platform` 和 `source_key` 字段<br>4. 每个源的文件镜像到 `data/skills/<source_key>/`<br>5. 每个源的 Git commit message 含源标签<br>6. `readonly=true` 的源被跳过（不扫描、不写入）<br>7. CLI `hss snapshot --source hermes` 触发指定源 |
| **测试方法** | `tests/test_snapshot.py` 新增：<br>1. 用 fixtures 模拟 2 个源（hermes-like + openclaw-like）<br>2. `snapshot(source_key="hermes", init=True)` → 验证 hermes 基线 data/skills/hermes/<br>3. `snapshot(source_key="openclaw-workspace", init=True)` → 验证 openclaw 基线 data/skills/openclaw-workspace/<br>4. `snapshot()`（无参）→ 验证循环两个源<br>5. 验证日志中的 platform 和 source_key 字段<br>6. readonly 源 → 验证跳过 |
| **通过标准** | 多源隔离正确，日志字段完整，readonly 正确处理 |

---

### T9.2 — OpenClaw Skill 扫描器

| 项 | 内容 |
|------|------|
| **范围** | 实现 OpenClaw 源的扫描逻辑：扁平结构（无 cat/ 层级）的 skill 检测；`_meta.json` 和 `.clawhub/origin.json` 元数据读取；symlink 解析（resolve_symlinks=true 时）；同名 skill 跨源去重。 |
| **产出文件** | `src/snapshot.py` + `src/info.py`（更新） |
| **完成标准** | 1. 扁平目录下每个含 SKILL.md 的子目录识别为一个 skill<br>2. `data/skills/openclaw-builtin/` 下读取 `_meta.json` 时提取 ownerId/slug/version<br>3. symlink 解析：`benchmark -> gstack/benchmark` 时，tree_hash 解析到实际路径，避免重复<br>4. 去重：同一源内同名 skill → 仅保留第一个<br>5. 分类统一为 `"openclaw"`，source 按源区分 `builtin`/`installed`/`workspace`<br>6. `hss info weather --platform openclaw` 能正确显示 OpenClaw 的 metadata |
| **测试方法** | `tests/test_snapshot.py` 新增：<br>1. 创建 openclaw 模拟目录（含 flat SKILL.md + _meta.json + symlink）<br>2. `snapshot(init=True)` → 验证每个 skill 的 category=`"openclaw"`<br>3. 验证 symlink 解析后哈希与真实文件一致<br>4. 验证 _meta.json 中 ownerId 出现在 SQLite records 中<br>5. `hss info` 验证 OpenClaw 特有字段正确显示 |
| **通过标准** | 扁平结构正确扫描，symlink 正确解析，_meta.json 元数据保留 |

---

### T9.3 — 多目录监听 `src/watcher.py`

| 项 | 内容 |
|------|------|
| **范围** | `watch()` 改为为每个 `watch_enabled=true` 的源启动独立的 `Observer`。每个 handler 收到变更/使用事件时携带 platform 标签。 |
| **产出文件** | `src/watcher.py`（更新） |
| **完成标准** | 1. `watch()` 循环所有 `watch_enabled=true` 的源，每个源启动一个 Observer<br>2. 每个 Observer 的 handler 的 `on_use` 回调写入的日志含对应 `platform` 字段<br>3. 每个 Observer 的 `on_change` 回调调用 `snapshot(source_key=...)` 只处理对应源<br>4. `watch_enabled=false` 的源不启动 Observer<br>5. `Ctrl+C` 优雅停止所有 Observer<br>6. 启动时打印每个源的观察状态 |
| **测试方法** | 终端手动验证：<br>1. `hss watch` → 输出 "👁️ Watching Hermes Agent: ~/.hermes/skills" "👁️ Watching OpenClaw Workspace: ~/.openclaw/workspace/skills"<br>2. 在 OpenClaw workspace 修改一个 SKILL.md → 验证触发 snapshot，日志含 `platform="openclaw"`<br>3. `Ctrl+C` → 优雅退出，无残留进程 |
| **通过标准** | 多目录监听正确，事件携带正确 platform，退出干净 |

---

### T9.4 — Diff 模块 symlink 解析

| 项 | 内容 |
|------|------|
| **范围** | `src/diff.py` 的 `tree_hash()` 在检测到 symlink 时，根据配置决定是否解析到真实路径。 |
| **产出文件** | `src/diff.py`（更新） |
| **完成标准** | 1. `tree_hash(root, resolve_symlinks=True)` → symlink 文件解析到真实路径后哈希（内容哈希）<br>2. `tree_hash(root, resolve_symlinks=False)` → symlink 文件按路径哈希（stub 哈希）<br>3. symlink 指向不存在文件时 → 记录警告，按 symlink 本身哈希处理<br>4. 非 symlink 文件不受影响 |
| **测试方法** | `tests/test_diff.py` 新增：<br>1. 创建目录含 `real_file.md` + `link -> real_file.md`<br>2. `tree_hash(root, resolve_symlinks=True)` → link 的 hash 等于 real_file 的 hash<br>3. `tree_hash(root, resolve_symlinks=False)` → link 的 hash 不等于 real_file 的 hash |
| **通过标准** | resolve_symlinks 两种模式行为正确 |

---

### 🏁 检查点 M9：向石通汇报

> ⚠️ **到达里程碑 M9。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 4 个任务 (T9.1–T9.4) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git

**汇报内容**：
1. `hss snapshot --source hermes --init` 结果
2. `hss snapshot --source openclaw-workspace --init` 结果
3. `hss snapshot`（循环多源）结果
4. `hss info weather --platform openclaw` 显示 OpenClaw 特有字段
5. symlink 解析测试结果
6. 下一阶段 M10（OpenClaw Hook 插件 3 个任务）准备做什么

**汇报后等待石通确认是否继续。**

---

## 阶段 M10：OpenClaw Hook 插件

### T10.1 — 插件骨架 `plugins/hss-skill-tracker/`

| 项 | 内容 |
|------|------|
| **范围** | 创建 OpenClaw 插件目录结构：`SKILL.md`（插件描述 + 元数据）、`package.json`（npm 包声明 + `openclaw.hooks` 字段）、`tsconfig.json`（TypeScript 配置）、`README.md`（安装说明） |
| **产出文件** | `plugins/hss-skill-tracker/SKILL.md`<br>`plugins/hss-skill-tracker/package.json`<br>`plugins/hss-skill-tracker/tsconfig.json`<br>`plugins/hss-skill-tracker/README.md` |
| **完成标准** | 1. `SKILL.md` 包含完整的 YAML frontmatter（name/description/metadata.openclaw.emoji/events）<br>2. `package.json` 的 `openclaw.hooks` 字段指向 handler 路径<br>3. `tsconfig.json` 继承 OpenClaw 插件 SDK 类型<br>4. `README.md` 包含安装命令和卸载方法<br>5. `openclaw hooks list` 能识别此插件（安装后） |
| **测试方法** | 1. `openclaw plugins list` 验证插件可见<br>2. `openclaw hooks list` 验证 `hss-skill-tracker` hook 出现在列表中 |
| **通过标准** | 插件可被 OpenClaw 识别，hook 列表中可见 |

---

### T10.2 — 插件 Handler `after_tool_call`

| 项 | 内容 |
|------|------|
| **范围** | 实现 `handler.ts`：在 `after_tool_call` 中提取 `toolName`，通过命名规范映射到 Skill 名称，追加 JSONL 到 `skill_ops.log`。 |
| **产出文件** | `plugins/hss-skill-tracker/handler.ts` |
| **完成标准** | 1. `after_tool_call` 触发时提取 `event.toolName`<br>2. `toolName` → Skill 名称映射：`"defuddle_parse"` → `"defuddle"`（前缀匹配）<br>3. 映射成功时写入一条 JSONL 到 `~/.hermes/logs/skill_ops.log`<br>4. JSONL 行格式：`{"ts":"...","op":"use","skill":"defuddle","category":"openclaw","platform":"openclaw","use_source":"plugin","tool_name":"defuddle_parse"}`<br>5. 映射失败时不写入（不产生噪音）<br>6. 日志文件不存在时自动创建父目录<br>7. 写入失败时不抛出异常（try/catch 保护）<br>8. 映射表支持动态更新（后续可通过配置添加新映射） |
| **测试方法** | 1. 安装插件到 OpenClaw → 启动 OpenClaw<br>2. 发起一个依赖 OpenClaw skill 的对话（如调用 weather skill）<br>3. 验证 `~/.hermes/logs/skill_ops.log` 新增一行 `op=use, platform=openclaw, use_source=plugin`<br>4. 解析该行 JSON → 验证 project 字段存在 |
| **通过标准** | 工具调用后正确写入 use 日志，格式符合 REQUIREMENTS.md F20 规范 |

---

### T10.3 — 插件安装脚本 + 集成验证

| 项 | 内容 |
|------|------|
| **范围** | 编写插件安装脚本 `scripts/install-hss-plugin.sh`，支持 `install`、`link`、`uninstall`、`status` 子命令。编写集成测试验证插件与 hss 的端到端联通。 |
| **产出文件** | `scripts/install-hss-plugin.sh`<br>`tests/test_plugin_integration.py` |
| **完成标准** | 1. `install-hss-plugin.sh install` → 将插件安装到 OpenClaw<br>2. `install-hss-plugin.sh link` → 链接本地开发目录<br>3. `install-hss-plugin.sh status` → 显示插件状态（已安装/未安装）<br>4. `install-hss-plugin.sh uninstall` → 移除插件<br>5. 集成测试验证：创建模拟 use 事件写入 → hss db-sync 后 SQLite 中 use_count 正确增加<br>6. 集成测试验证：平台过滤后数据正确 |
| **测试方法** | 1. `bash scripts/install-hss-plugin.sh install` → 无报错<br>2. `openclaw hooks list | grep hss-skill-tracker` → 可见<br>3. 手动写入 use 日志行 → `hss db-sync` → `hss info defuddle --platform openclaw` → 验证 use_count 增加<br>4. `bash scripts/install-hss-plugin.sh uninstall` → 无报错 |
| **通过标准** | 安装/卸载/状态检查全部通过，集成端到端验证通过 |

---

### 🏁 检查点 M10：向石通汇报

> ⚠️ **到达里程碑 M10。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 3 个任务 (T10.1–T10.3) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git

**汇报内容**：
1. `openclaw hooks list` 输出含 `hss-skill-tracker`
2. 模拟工具调用后 skill_ops.log 新增行展示
3. `hss stats --platform openclaw --top-uses` 结果
4. 安装/卸载脚本演示
5. 下一阶段 M11（CLI + Dashboard 平台筛选 4 个任务）准备做什么

**汇报后等待石通确认是否继续。**

---

## 阶段 M11：CLI + Dashboard 平台筛选

### T11.1 — CLI `--platform` 参数

| 项 | 内容 |
|------|------|
| **范围** | `cli.py` 中 `stats`（含 `--top-uses`）、`info`、`list`、`log`、`track-use` 子命令全部增加 `--platform` 可选参数。`hss snapshot` 增加 `--source` 参数指定单源。 |
| **产出文件** | `src/cli.py`（更新）<br>`src/stats.py`（更新）<br>`src/info.py`（更新） |
| **完成标准** | 1. `hss stats --platform openclaw` → 只显示 openclaw 平台的统计<br>2. `hss stats --platform hermes` → 只显示 hermes 平台<br>3. `hss stats`（无 platform）→ 显示所有平台的汇总<br>4. `hss info defuddle --platform openclaw` → 显示 openclaw 的 defuddle<br>5. `hss info defuddle`（无 platform）→ 按优先级自动查找<br>6. `hss list --platform openclaw` → 只列出 openclaw 的 skill<br>7. `hss log --platform openclaw` → 只显示 openclaw 的事件<br>8. `hss track-use defuddle --platform openclaw` → 写入 platform=openclaw 的 use 日志<br>9. `hss snapshot --source hermes` → 只对 hermes 源执行快照<br>10. 无效的 platform 值 → 友好错误提示 + 列出可用平台 |
| **测试方法** | 终端手动验证 + pytest：<br>1. 用 fixture 数据库（含两平台数据）运行各命令<br>2. 验证 `--platform` 过滤后的输出行数/数字<br>3. 验证无 `--platform` 时的输出包含所有平台<br>4. 验证无效 platform 的错误提示 |
| **通过标准** | 全部 10 个 CLI 场景正确执行 |

---

### T11.2 — API `?platform=` 参数

| 项 | 内容 |
|------|------|
| **范围** | `/api/stats`, `/api/skills`, `/api/skills/<name>`, `/api/trends`, `/api/usage`, `/api/top-uses`, `/api/events` 全部增加 `?platform=` 查询参数。新增 `/api/platforms` 端点。 |
| **产出文件** | `src/api.py`（更新） |
| **完成标准** | 1. `GET /api/stats?platform=openclaw` → data 中只含 openclaw 的统计<br>2. `GET /api/stats`（无 platform） → 包含所有平台的统计<br>3. `GET /api/skills?platform=hermes` → 只返回 hermes 的 skill<br>4. `GET /api/skills/defuddle?platform=openclaw` → 只返回 openclaw 的 defuddle<br>5. `GET /api/skills/defuddle`（无 platform）→ 按优先级返回（hermes 优先）<br>6. `GET /api/trends?platform=openclaw&days=30` → 过滤正确<br>7. `GET /api/usage?platform=hermes&days=7` → 过滤正确<br>8. `GET /api/top-uses?platform=openclaw&n=5` → 正确<br>9. `GET /api/events?platform=openclaw&limit=10` → 只返回 platform=openclaw 的事件<br>10. `GET /api/platforms` → 返回 `[{key:"", label:"All Platforms"}, {key:"hermes",...}, {key:"openclaw",...}]` |
| **测试方法** | `tests/test_api.py` 新增：<br>1. 用 TestClient 逐个端点测试 + platform 参数<br>2. 验证每个端点返回的 JSON data 中内容已过滤<br>3. 验证 `platform` 缺失时返回全量数据<br>4. `/api/platforms` 验证 |
| **通过标准** | 全部 10 个 API 场景正确，与 v1.0.0 兼容（不传 platform 时行为一致） |

---

### T11.3 — Dashboard 平台切换器

| 项 | 内容 |
|------|------|
| **范围** | `templates/base.html` 导航栏新增平台切换器（`All | 🅷 Hermes | 🅾 OpenClaw` 下拉选择器）。切换后：统计卡片、趋势图、排行榜、分类分布、事件列表全部按选定平台刷新。 |
| **产出文件** | `templates/base.html`（更新）<br>`templates/dashboard.html`（更新）<br>`templates/skills.html`（更新）<br>`templates/skill_detail.html`（更新）<br>`static/app.css`（更新，+ 平台标签样式） |
| **完成标准** | 1. 导航栏右侧有平台切换器，默认 `All Platforms`<br>2. 切换为 `Hermes` → 所有统计/图表/列表只显示 hermes 数据<br>3. 切换为 `OpenClaw` → 只显示 openclaw 数据<br>4. 切换回 `All Platforms` → 显示全局聚合数据<br>5. 切换时图表平滑过渡（Chart.js update 而非重建）<br>6. 切换后 API 调用携带 `?platform=` 参数<br>7. Skill 列表页中每个 skill 前有平台小标签（`H` / `O`）<br>8. Skill 详情页顶部显示平台标签<br>9. 切换器状态保存在 `sessionStorage`，刷新页面保持选择<br>10. 平台切换器首次渲染时从 `/api/platforms` 获取平台列表 |
| **测试方法** | 浏览器手动验证：<br>1. 加载 Dashboard → 默认 All Platforms<br>2. 切换到 Hermes → 卡片数字变化，图表缩小<br>3. 切换到 OpenClaw → 卡片数字变化<br>4. 切换回 All → 数字恢复汇总<br>5. 查看 Skills 列表 → 检查平台标签呈现<br>6. 刷新页面 → 平台选择保持<br>7. 查看 Network 请求 → API 参数正确带 `?platform=` |
| **通过标准** | 平台切换器工作正常，数据过滤正确，UI 过渡流畅 |

---

### T11.4 — Skill 详情页多源路由

| 项 | 内容 |
|------|------|
| **范围** | Skill 详情页根据前端传入的 platform 参数，在对应源的文件系统中查找 SKILL.md 并渲染。文件清单也读取对应源的目录。 |
| **产出文件** | `templates/skill_detail.html`（更新）<br>`src/api.py`（更新） |
| **完成标准** | 1. `GET /skills/defuddle?platform=openclaw` → 渲染 openclaw 的 defuddle 的 SKILL.md<br>2. `GET /skills/defuddle?platform=hermes` → 渲染 hermes 的 defuddle 的 SKILL.md（如果存在）<br>3. `GET /skills/defuddle`（无 platform）→ 按优先级渲染第一个找到的<br>4. 不存在的 skill → 404 页面<br>5. 文件清单路径正确指向对应源的目录<br>6. 变更时间线使用 skill_ops.log grep 该 skill+platform |
| **测试方法** | 浏览器手动验证：<br>1. 打开 `http://127.0.0.1:8742/skills/defuddle?platform=openclaw`<br>2. 查看文档内容与对应源一致<br>3. 查看文件清单路径正确（指向 openclaw 源）<br>4. 查看变更时间线只有该平台的事件 |
| **通过标准** | 多源路由正确，文档、文件、时间线全部对应正确源 |

---

### 🏁 检查点 M11：向石通汇报

> ⚠️ **到达里程碑 M11。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 4 个任务 (T11.1–T11.4) 已全部完成
- [ ] 所有测试通过（pytest 零失败）
- [ ] 新增文件已提交到 Git

**汇报内容**：
1. 完整 CLI 平台命令演示：`--platform` 参数的 stats/info/list/log/track-use<br>2. API `?platform=` 参数演示（curl 请求+响应）<br>3. Dashboard 平台切换器演示（All → Hermes → OpenClaw 切换）<br>4. Skill 详情页跨平台渲染（同名 skill 不同内容）<br>5. 当前 Git log<br>6. 下一阶段 M12（集成测试 + v1.0.1 发布 3 个任务）准备做什么

**汇报后等待石通确认是否继续。**

---

## 阶段 M12：集成测试 + v1.0.1 发布

### T12.1 — 跨平台端到端集成测试

| 项 | 内容 |
|------|------|
| **范围** | 新增 `tests/test_multi_source.py`，模拟双平台 fixture 目录，覆盖：多源 init → 增量 snapshot → 平台过滤查询 → serve API → 全流程一致性。 |
| **产出文件** | `tests/test_multi_source.py`<br>`tests/fixtures/openclaw_source/`（新增 OpenClaw 模拟 Skill 目录） |
| **完成标准** | 1. 多源 init：两个源各 3 个 skill → 6 条日志 + 6 条 SQLite 记录<br>2. 跨源同名 skill（两个平台各有 defuddle）→ SQLite 中 2 条记录，platform 不同<br>3. `global_stats(platform="hermes")` 返回 3<br>4. `global_stats(platform="openclaw")` 返回 3<br>5. `global_stats()` 返回 6<br>6. 增量 snapshot：在 openclaw 源新增 1 个 skill → 只有 openclaw 产生 1 条 create 日志<br>7. serve API 平台过滤响应正确 |
| **测试方法** | `pytest tests/test_multi_source.py -v` |
| **通过标准** | ≥11 个测试全部通过（每个验收标准对应 1 个测试） |

---

### T12.2 — Schema v2 → v3 迁移测试

| 项 | 内容 |
|------|------|
| **范围** | 实现 `StatsDB.migrate_v2_to_v3()` 方法：检测当前 schema 版本，如果是 v2 则执行 `ALTER TABLE` 添加 platform 和 source_key 列，设置默认值。编写迁移测试。 |
| **产出文件** | `src/db.py`（更新）<br>`tests/test_db_migration.py` |
| **完成标准** | 1. 检测到 Schema v2 → 打印 "Performing Schema v2 → v3 migration..."<br>2. `ALTER TABLE skills ADD COLUMN platform TEXT` → 成功<br>3. 已有记录的 platform 默认值为 `"legacy"`<br>4. 已有记录的 source_key 默认值为 `"default"`<br>5. 迁移后新创建的记录使用 Schema v3<br>6. 已经是 Schema v3 时跳过迁移<br>7. 迁移后所有已有测试通过 |
| **测试方法** | `tests/test_db_migration.py`：<br>1. 创建 Schema v2 的数据库并插入数据<br>2. 执行 `migrate_v2_to_v3()` → 验证 platform 列存在<br>3. 已有记录的 platform = "legacy"<br>4. 再次执行 → 不报错（幂等）<br>5. 运行完整 test_db.py → 全部通过 |
| **通过标准** | Schema v2 → v3 迁移正确，数据不丢失，幂等，已有测试全部通过 |

---

### T12.3 — v1.0.1 发布准备

| 项 | 内容 |
|------|------|
| **范围** | 更新 `pyproject.toml` 版本号 → 1.0.1；更新 `config.yaml` 默认配置包含 sources 多源配置；更新 README.md 版本标签；更新 `scripts/deploy.py` 支持多源模式下初始化的源选择；运行全量测试确认无回归；生成发布标签。 |
| **产出文件** | `pyproject.toml`（版本更新）<br>`config.yaml`（多源配置）<br>`scripts/deploy.py`（更新）<br>`README.md`（版本标签） |
| **完成标准** | 1. `pyproject.toml` 中 version = "1.0.1"<br>2. `config.yaml` 包含所有 4 个 source 的完整配置<br>3. `config.yaml` 中仍保留 `skills_root` 字段向后兼容<br>4. `deploy.py` 在初始化时展示源选择提示（默认全部初始化）<br>5. `pytest -v` → 全部测试通过（92 + ~30 个新测试 = ~122）<br>6. `git tag v1.0.1` 生成<br>7. `hss --version` 或 `hss config` 显示版本 1.0.1 |
| **测试方法** | 1. `pytest -v` 运行全量测试<br>2. `hss config` 验证版本<br>3. `git tag -l` 验证 tag 存在 |
| **通过标准** | 全部 ~122 个测试通过，版本号正确，配置完整，tag 存在 |

---

### 🏁 检查点 M12：向石通汇报（最终里程碑）

> ⚠️ **到达最终里程碑 M12。停止编码，执行以下检查，然后汇报。**

**自检清单**：
- [ ] 本阶段 3 个任务 (T12.1–T12.3) 已全部完成<br>
- [ ] v1.0.1 全部 19 个任务完成<br>
- [ ] 所有测试通过（pytest 零失败，~122 个用例）<br>
- [ ] 新增文件已提交到 Git<br>
- [ ] Git tag v1.0.1 已生成

**汇报内容**：
1. 全量测试结果（pytest -v 输出）<br>
2. 跨平台 E2E 演示：<br>
   - `hss snapshot --source hermes --init`<br>
   - `hss snapshot --source openclaw-workspace --init`<br>
   - `hss stats --platform hermes --top-uses 10`<br>
   - `hss stats --platform openclaw --top-uses 10`<br>
   - `hss stats`（双平台合并）<br>
3. Schema v2 → v3 迁移验证<br>
4. Dashboard 平台切换器演示<br>
5. `openclaw plugins list | grep hss-skill-tracker` 插件状态<br>
6. Git log + v1.0.1 tag<br>
7. 项目文件结构（`find . -not -path './.git/*' -not -path './.venv/*' -not -path './__pycache__/*' | sort`）<br>
8. 准备合并到 main 分支并发布 v1.0.1

**汇报后等待石通确认是否完成。**

---

## v1.0.1 任务依赖关系

```
M8: (基础层: 配置+日志+DB)
T8.1 (config 多源) ──┬── T8.2 (LogEntry platform)
                      ├── T8.3 (Schema v3)
                      ├── T8.4 (DB 查询 platform 过滤) ── T11.1 (CLI --platform)
                      └── T8.5 (文件路由) ── T11.2 (API --platform) ── T11.3 (Dashboard 切换器)
                                                                    └── T11.4 (详情页路由)

M9: (适配层: snapshot+watcher+diff)
T8.1 ── T9.1 (多源 snapshot) ──┬── T9.2 (OpenClaw scanner)
                                ├── T9.3 (多目录 watcher)
                                └── T9.4 (symlink diff)

M10: (插件层: OpenClaw Hook)
T9.1 ── T10.1 (插件骨架) ── T10.2 (handler) ── T10.3 (安装脚本+集成测试)

M11: (交互层: CLI+API+前端)
T8.4 ── T11.1 (CLI --platform)
T8.5 ── T11.2 (API ?platform=) ── T11.3 (Dashboard 切换器)
                              └── T11.4 (详情页路由)

M12: (发布层)
T8.3 ── T12.1 (跨平台 E2E) ── T12.2 (Schema 迁移测试) ── T12.3 (发布)
```

## v1.0.1 总任务统计

| 阶段 | 任务数 | 预估代码量 | 涉及文件 |
|------|--------|-----------|----------|
| M8 多源配置 | 5 | ~150 行 Python | config.py, log.py, db.py, api.py, utils.py |
| M9 平台适配 | 4 | ~200 行 Python | snapshot.py, watcher.py, diff.py, info.py |
| M10 Hook 插件 | 3 | ~100 行 TypeScript + ~50 行 Shell | plugins/hss-skill-tracker/*, scripts/install-hss-plugin.sh |
| M11 交互层 | 4 | ~120 行 Python + ~100 行 JS/HTML | cli.py, stats.py, info.py, api.py, 4 个模板, app.css |
| M12 测试+发布 | 3 | ~200 行 Python + ~50 行配置 | test_multi_source.py, test_db_migration.py, pyproject.toml, config.yaml |
| **合计** | **19** | **~970 行** | **~25 个文件** |

---

## 审查说明（v1.0.1）

- 每个任务都有明确的「完成标准」「测试方法」和「验证标准」，可直接用于 code review<br>
- 任务依赖关系见上方依赖图——标有依赖的任务必须按顺序执行<br>
- M8 是最关键阶段（配置+日志+DB），必须先完成再进入 M9-M11<br>
- M10（Hook 插件）和 M11（Dashboard 平台切换器）无依赖关系，可并行<br>
- 最终里程碑 M12 必须等 M8-M11 全部完成、测试全部通过后才能开始<br>
- 向后兼容保证：任何变更必须通过原有 92 个测试

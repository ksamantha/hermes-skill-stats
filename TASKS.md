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

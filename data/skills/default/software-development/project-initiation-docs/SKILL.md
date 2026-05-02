---
name: project-initiation-docs
description: "Use when starting a new project from scratch — write FEASIBILITY.md, REQUIREMENTS.md, DESIGN.md, scaffold structure, and git init. Use before writing-plans or any implementation."
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [project-initiation, documentation, design, scaffolding, git, planning]
    related_skills: [writing-plans, plan, hermes-agent-skill-authoring]
---

# Project Initiation Documentation

## Overview

Before writing a single line of implementation code, produce a structured documentation suite that proves the idea is sound, defines what to build, and designs how to build it. Then scaffold the project and initialize git.

This skill covers the **pre-implementation phase**: analysis → requirements → design → scaffold. After this, use `writing-plans` for bite-sized implementation task breakdown.

## When to Use

- User proposes a new CLI tool, library, service, or any standalone project
- User says "analyze feasibility", "write requirements", "design the architecture"
- User asks for a project to be created "from scratch" with documentation
- Before delegating to `writing-plans` or `subagent-driven-development`

**Don't use for:**
- Small scripts (< 100 lines, single file) — just write the code
- Modifying an existing project — skip feasibility, go to `writing-plans`
- Pure research/exploration tasks without a deliverable

## Document Suite

### 1. FEASIBILITY.md — "Can we do it? How?"

**Purpose**: Prove the idea is viable before committing resources.

**Structure**:
```markdown
# <Project Name> — 可行性分析

## 1. 现状分析
- Current state / existing systems / constraints
- Data inventory (what do we have to work with?)

## 2. 方案对比
- Scheme A: description, pros/cons, complexity
- Scheme B: description, pros/cons, complexity
- Scheme C: (optional)
- **Recommendation**: <chosen scheme> with justification

## 3. 推荐方案详细设计
- Key algorithms / approaches
- Dependencies / prerequisites
- Integration points

## 4. 风险与限制
| Risk | Impact | Mitigation |
|------|--------|------------|

## 5. 结论
- One-paragraph summary of the decision
```

**Key rules**:
- Always compare at least 2 approaches, with clear pros/cons
- The recommendation must be unambiguous — pick one
- Risks table must be concrete, not generic

### 2. REQUIREMENTS.md — "What are we building?"

**Purpose**: Define functional and non-functional requirements in concrete, verifiable terms.

**Structure**:
```markdown
# <Project Name> — 项目需求说明

## 项目概述
- One-line description
- Core value proposition

## 功能需求

### F1: <Feature Name> (command/endpoint name)
**触发条件**: ...
**行为**: step-by-step
**输出示例**: ...
**验收标准**:
- [ ] checklist items

### F2: ...

## 非功能需求

### N1: Performance
- Specific targets (e.g., "< 2 seconds for 1000 items")

### N2: Reliability
- Error handling expectations

### N3: Compatibility
- OS, Python version, dependencies

### N4: Maintainability
- Expected code size, test coverage targets

## 使用场景
| Scenario | Command / Action |
|----------|------------------|

## 里程碑
| Phase | Content | Deliverable |
|-------|---------|-------------|
```

**Key rules**:
- Every functional requirement has acceptance criteria as checkboxes
- Performance targets must be specific numbers, not "fast" or "efficient"
- Milestones map to measurable deliverables, not vague phases

### 3. DESIGN.md — "How will we build it?"

**Purpose**: Define architecture, modules, data flow, and key algorithms before coding.

**Structure**:
```markdown
# <Project Name> — 架构设计

## 1. 总体架构
- ASCII architecture diagram showing data flow
- Core design principles (3-5 bullet points)

## 2. 模块设计
- For each module: responsibility, dependencies, estimated LOC, key interface

## 3. 数据流
- Step-by-step flow for each main operation
- ASCII flow diagrams

## 4. 项目文件结构
```
project/
├── src/
│   ├── __init__.py
│   ├── module1.py    # (~N lines)
│   └── module2.py    # (~N lines)
├── tests/
├── data/             # ⚠️ tracked by git / ⚠️ gitignored
└── pyproject.toml
```

## 5. 关键设计决策
- Decision: what and why (with alternatives considered)

## 6. 错误处理策略
| Error | Handling |
|-------|----------|

## 7. 测试策略
- Coverage targets per module

## 8. 版本规划
| Version | Content | LOC estimate |
```

**Key rules**:
- Architecture diagram must show modules and data flow direction
- Every module gets a responsibility statement, not just a name
- Design decisions must explain the WHY, not just the WHAT
- File structure includes estimated LOC per module

### 4. TASKS.md — Task Decomposition with Milestone Gates

**When to add**: Project has 6+ planned source files, multi-phase milestones, or will be delegated to subagents.

**Purpose**: Break DESIGN into 最小可验证任务 (minimal verifiable tasks). Each task = one independently verifiable unit of work.

**Task format**:
```
### T2.4 — <Module> <Feature>

| Field | Content |
|-------|---------|
| Scope | What this task builds (one paragraph) |
| Output file | Exact file path |
| Success criteria | 1-6 specific, verifiable conditions |
| Test method | Exact commands + expected behavior |
| Pass standard | Unambiguous threshold |
```

Every task has: exact output file, 4-6 completion criteria, concrete test method, and a pass/fail threshold. Each task typically maps to 50-80 LOC.

**Milestone checkpoints** 🏁: For multi-phase projects, embed review gate blocks between phases:
```
### 🏁 Checkpoint M2: Report to user

> ⚠️ Milestone reached. Stop coding. Self-check, then report.

Self-check: [ ] All N tasks done [ ] Tests pass [ ] Committed
Report: 1. Completed files 2. Test results 3. Git log 4. Issues 5. Next plan
Wait for user approval before continuing.
```

Each checkpoint enforces: stop → self-verify → report → wait → user says "continue" → proceed. This prevents momentum-driven coding that outruns user oversight.

**Dependency graph**: Include a task dependency diagram at the end showing which tasks can run in parallel and which are sequential.

### 5. Project Scaffolding

**Create the directory structure exactly as designed:**
```bash
mkdir -p src tests/fixtures data scripts
```

**Create boilerplate files:**
- `pyproject.toml` — with zero/minimal dependencies, project.scripts entry point
- `.gitignore` — Python defaults + project-specific exclusions
- `README.md` — quick start, project description, link to docs
- `src/__init__.py` — empty or one-line docstring
- `tests/__init__.py` — empty
- `data/.gitkeep` — if data/ is tracked by git

### 6. Git Init & Initial Commit

```bash
cd <project-dir>
git init
git branch -m main
git config user.name "..."   # repo-local config
git config user.email "..."
git add -A
git commit -m "📦 Initial commit: project scaffold + design docs

- FEASIBILITY.md: <one-line summary>
- REQUIREMENTS.md: <one-line summary>
- DESIGN.md: <one-line summary>
- README.md: project overview"
```

**Commit message format**: Use emoji prefix (📦), list each doc with one-line summary.

## Workflow

1. **Analyze**: Explore the problem space — existing systems, constraints, data sources
2. **Write FEASIBILITY.md**: Compare approaches, recommend one, call out risks
3. **Write REQUIREMENTS.md**: Define F1..Fn with acceptance criteria, NFRs, milestones
4. **Write DESIGN.md**: Modules, data flow, file structure, key algorithms, test strategy
5. **Write TASKS.md** (if 6+ files or multi-phase): Decompose into 30-50 minimal verifiable tasks with acceptance criteria, test methods, and milestone checkpoints 🏁 between phases
6. **Scaffold**: Create directory structure, boilerplate files (pyproject.toml, .gitignore, README.md)
7. **Git init**: Initialize repo, configure user (repo-local), make initial commit with descriptive body
8. **🛑 STOP and present**: Show a summary table of all docs produced. Explicitly ask: "文档已完成，请审阅。是否需要调整需求，还是可以开始实现？"
9. **Iterate if needed**: If the user requests changes, update the relevant doc(s), commit with descriptive message, re-present. Repeat until user says "proceed" or "开始实现".
10. **Handoff to coding**: Only after explicit user approval, proceed to implementation. If TASKS.md exists, implement milestone by milestone, stopping at each 🏁 checkpoint for user review. See "Milestone Execution Workflow" below.

## Milestone Execution Workflow

When TASKS.md exists with 🏁 checkpoints, execute one milestone at a time with the following disciplined loop:

### Loop

```
Implement all tasks in current milestone
       │
       ▼
Run full test suite (pytest tests/ -q)
       │
       ▼
Commit with descriptive message listing resolved tasks
       │
       ▼
🛑 STOP at checkpoint — do NOT proceed to next milestone
       │
       ▼
Report to user with 5-part template:
  1. Self-check: [x] all N tasks done [x] all tests pass [x] committed
  2. Completed files/modules (table: file → content → test count)
  3. Key verification results (table: scenario → result)
  4. Git log (last 3-5 commits)
  5. Issues encountered + next milestone plan
       │
       ▼
Wait for user to say "继续" / "调整" / "重来"
       │
       ▼ (if "继续")
  Move to next milestone
```

### Checkpoint Report Template

```markdown
## 🏁 检查点 M{N}：向{user}汇报

### 自检清单
- [x] 本阶段 {N} 个任务全部完成
- [x] 所有测试通过（pytest: **{X} passed, 0 failed**）
- [x] 新增文件已提交到 Git

### 1. 完成的模块/文件
| 文件 | 内容 | 测试数 |
|------|------|--------|

### 2. 关键验证
| 场景 | 结果 |
|------|------|

### 3. Git log
### 4. 问题
### 5. 下一阶段计划

等待{user}确认是否继续。
```

### Implementation Pattern Per Milestone

**Batch small related tasks**: When multiple tasks touch the same file (e.g., T2.3-T2.7 all extend `src/log.py`), implement them in one pass, then commit separately with descriptive messages for each T-number.

**Test alongside code**: Never write all source files first then all tests. Each module gets its tests in the same commit or the immediate next commit.

**Full regression every task**: After ANY code change, run `pytest tests/ -q`. Don't wait for the checkpoint — catch regressions immediately.

**Commit granularity**: One commit per T-task or small batch. Commit messages cite T-numbers. Example: `T2.4: OpsLog write/write_batch with fcntl.flock + fsync (7 tests pass)`.

### Common Per-Milestone Situations

**PEP 668 in T2.1**: On Ubuntu/WSL, `pip install -e .` fails. Fix: `python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"`. Verify with `.venv/bin/python -c "import <deps>; print('OK')"`.

**SQLite thread error in web backends**: FastAPI runs sync endpoints in a thread pool. SQLite connections created in the main thread fail with `ProgrammingError: SQLite objects created in a thread can only be used in that same thread`. Fix: `sqlite3.connect(db_path, check_same_thread=False)`.

**f-string escaping in subprocess tests**: When generating Python code as f-strings inside test functions, `{{` → `{` escaping interacts with the inner code's own f-strings. Fix: write the generated code to a temp `.py` file and `subprocess.run([python, script_path])` instead of `-c`.

**Test fixture dependency chains**: pytest fixtures that depend on each other must have unique names. A fixture `ops_log(log_path)` requires `log_path` to be a fixture too. Avoid chains; inline creation: `def ops_log(tmp_path): log_path = tmp_path / "x.log"; return OpsLog(str(log_path))`.

**Binary files in git**: SQLite `.db`, `.db-shm`, `.db-wal` files accidentally committed during implementation. Fix: add to `.gitignore` + `git rm --cached` + commit the fix. Always check `git status` before committing in early milestones.

**Path traversal in file-serving endpoints**: `Path.resolve().relative_to()` raises `FileNotFoundError` (not just `ValueError`) when the target doesn't exist. Catch both: `except (ValueError, FileNotFoundError)`.

**Starlette 1.0.0 + Jinja2 3.1.x incompatibility**: `Jinja2Templates.TemplateResponse()` crashes with `TypeError: unhashable type: 'dict'` in Starlette 1.0.0 with Jinja2 3.1.6. The root cause is in how `_load_template` computes the cache key. Fix: bypass `Jinja2Templates` entirely — create a raw `jinja2.Environment(loader=FileSystemLoader(...))` and render manually via `HTMLResponse(tmpl.render(context))`. This is simpler and avoids the Starlette wrapper entirely.

**Jinja2 nested dict context**: Passing nested dicts (e.g., `{"config": {"polling": {"interval": 30}}}`) in template context can cause unpredictable Jinja2 cache behavior. Fix: flatten to top-level variables (`{"poll_interval": 30, "auto_refresh": "true"}`) and reference directly in templates as `{{ poll_interval }}`.

**`_TemplateResponse` import is internal**: Starlette marks `_TemplateResponse` as private. Don't import it — use the public `TemplateResponse` class or render+HTMLResponse.

**Nested `<script>` tags in Jinja2 templates with `{% block %}`**: Placing `{% block scripts %}` INSIDE a parent template's `<script>` tag causes child templates that inject their own `<script>...</script>` blocks to produce nested `<script>` tags in the rendered HTML. The browser HTML parser silently treats the inner `<script>` as text and the inner `</script>` as closing the outer script, discarding all child JavaScript. The symptom: page loads visually, but no interactive features work — `initCharts is not defined`, `refreshDashboard is not defined`, stat cards show `-` instead of numbers. Fix: keep `{% block scripts %}` OUTSIDE the `<script>` tag in the base template. Child templates should wrap their JavaScript in their own `<script>` block. Use two blocks: one inline `{% block scripts %}` for global helpers that need the parent `<script>` context, and `{% block extra_scripts %}{% endblock %}` placed after `</script>` for page-specific scripts that need their own `<script>` wrapper. Diagnosis method: call `document.querySelectorAll('script')` in browser console — if the count is unexpectedly low (e.g., 3 instead of 4 for dashboard.html), a nested-script-tag issue is likely.

**Web backend (M5) execution order**: Implement server.py + api.py together since api routes are registered on the app defined in server.py. Stub the templates (minimal HTML) so the server can start and API endpoints can be curl-tested before building out the full frontend (M6).

---

## Common Pitfalls

1. **Skipping feasibility for "obvious" projects** — even small projects benefit from 5 minutes of "what are our options?" thinking captured in text.

2. **Vague requirements** — "The tool should be fast" becomes "Snapshot of 1000 files completes in < 2s". Without numbers, you can't verify.

3. **Design without data flow** — a diagram of boxes with no arrows is just a directory listing. Show how data moves through the system.

4. **Over-engineering the initial scaffold** — don't add logging frameworks, config parsers, or CI pipelines at scaffold time. `pyproject.toml` + `.gitignore` + `src/` + `tests/` is enough.

5. **Committing without repo-local git config** — the first commit should set `git config user.name` and `user.email` locally, because the global config may not exist (as in container/WSL environments).

6. **Writing implementation code during the docs phase** — stop at scaffold. Let the user review docs before any `src/*.py` beyond `__init__.py`. This is the #1 failure mode: the agent gets momentum from writing docs and continues straight into coding. The user may not be done refining requirements — they must explicitly approve before implementation begins. After git init, explicitly ask: "文档已完成，请审阅。是否需要调整需求，还是可以开始实现？"

7. **Thin commit messages** — the initial commit and any doc-update commits should have descriptive bodies explaining WHAT changed and WHY, not just a one-line subject. A good commit body for this phase includes:

   - **Mapping table**: Which user requirements → which feature IDs (e.g., "需求1 → F8 Dashboard + F9 List + F10 Detail")
   - **Scope of change**: List every section touched across all docs (e.g., "Updated F6 watch, F8 Dashboard, F10 Detail, F11 API, F12 Log, F14 SQLite, Dashboard layout, CLI scenes, milestones, decisions table")
   - **For corrections**: Show before/after contrast (e.g., "旧: 5分钟去重 → 每个会话最多1次 / 新: 1秒防抖 → 尽量多计")
   - Use conventional commit prefix (📦 for scaffold, 🏗️ for architecture pivot, 📝 for requirements update, 🔧 for design correction, 🔥 for feature addition)

8. **PEP 668 \"externally-managed-environment\" on Ubuntu/WSL** — `pip install -e .` fails with this error on modern Python installations. The fix is to create a venv first: `python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"`. The `.venv/` directory must already be in `.gitignore`. Always verify with `.venv/bin/python -c "import <deps>; print('OK')"`. This is the first thing to do in T2.1 (dependency setup), before writing any code.

9. **Assuming requirements are final on first pass** — the user will often review the docs and come back with additional requirements. This is normal and expected. Iteration workflow:

   **Minor requirement additions** (new feature in same architecture, e.g. "I forgot usage tracking"):
     → Patch REQUIREMENTS.md (add F17 section, update affected F8/F10/F11/F14)
     → Patch DESIGN.md (align schemas, watcher, API routes)
     → Commit with a descriptive body mapping user requirements → feature IDs
     → Re-present for review

   **Major architecture pivots** (new data layer, e.g. "add SQLite + operation log"):
     → Rewrite REQUIREMENTS.md and DESIGN.md with full architectural redesign
     → Commit with 🏗️ prefix and detailed body enumerating every module change
     → Re-present for review

   **Design corrections** (user points out wrong approach, e.g. "5分钟去重不对，应该尽量多计"):
     → Targeted patches across both docs (REQUIREMENTS: F6, F12, F14, F17, decisions table; DESIGN: DebouncedHandler, SQLite schema, watcher comments)
     → Commit with 🔧 prefix, showing before/after contrast
     → Re-present for review

   **Atomic doc fixes** (typo, clarification):
     → `git commit --amend` on the last doc commit

   **Cross-document consistency**: When adding a single feature, it typically touches 5-10 sections across REQUIREMENTS.md (F6, F8, F10, F11, F12, F14, F17, Dashboard layout, CLI scenes, milestones, decisions table) and 4-6 sections across DESIGN.md (log schema, SQLite schema, watcher, DB queries, API routes). Use small targeted `patch` calls rather than full rewrites — each patch is one atomic change in one section, making it easy to review and hard to miss a spot.

   After ANY iteration, explicitly ask: "文档已更新，请审阅。是否需要调整，还是可以开始实现？"
   Don't push forward to implementation until the user explicitly says "proceed" or "开始实现".

## Verification Checklist

- [ ] FEASIBILITY.md compares 2+ approaches with clear recommendation
- [ ] REQUIREMENTS.md has numbered functional requirements with [ ] acceptance criteria
- [ ] DESIGN.md has architecture diagram, module list with LOC estimates, data flow
- [ ] Directory structure matches DESIGN.md file tree exactly
- [ ] `pyproject.toml` has `[project.scripts]` entry point
- [ ] `.gitignore` covers Python + OS + IDE files
- [ ] `README.md` has quick start section
- [ ] Git initialized on `main` branch with descriptive initial commit
- [ ] No implementation code beyond `__init__.py` boilerplate

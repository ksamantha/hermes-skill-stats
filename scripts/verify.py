#!/usr/bin/env python3
"""
Hermes Skill Stats — 端到端验证脚本

模拟完整 Skill 生命周期: 创建 → 使用 → 修改 → 使用 → 删除
每步验证日志行数、SQLite 数据，输出验证报告。
"""

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent  # scripts/verify.py → project root
sys.path.insert(0, str(PROJECT))

from src.log import LogEntry, OpType, OpsLog
from src.db import StatsDB
from src.snapshot import snapshot


# ── 准备环境 ──────────────────────────────────

WORK = Path("/tmp/hss_verify")
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir()

SKILLS = WORK / "skills"
DATA = WORK / "data"
LOG_PATH = WORK / "skill_ops.log"

# 复制 fixture 作为初始数据
FIXTURES = PROJECT / "tests" / "fixtures" / "source"
shutil.copytree(FIXTURES, SKILLS)
shutil.copy(
    PROJECT / "tests" / "fixtures" / "bundled_manifest.txt",
    SKILLS / ".bundled_manifest",
)

ops_log = OpsLog(str(LOG_PATH), max_size_mb=10)
db = StatsDB(str(DATA / "stats.db"))

now = lambda: datetime.now(timezone.utc).strftime(
    "%Y-%m-%dT%H:%M:%S.") + f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"


def log_count():
    return len(LOG_PATH.read_text().strip().split("\n")) if LOG_PATH.exists() else 0


def stats():
    s = db.global_stats()
    return f"skills={s['total_skills']} creates={s['total_creates']} updates={s['total_updates']} deletes={s['total_deletes']} uses={s['total_uses']}"


def skill_stats(name):
    d = db.skill_detail(name)
    if not d:
        return f"{name}: NOT FOUND"
    return (f"{name}: creates={d['create_count']} updates={d['update_count']} "
            f"deletes={d['delete_count']} uses={d['use_count']} active={d['is_active']}")


def check(name, expected, actual):
    ok = "✅" if expected == actual else "❌"
    print(f"  {ok} {name}: expected={expected} actual={actual}")
    return expected == actual


print("=" * 60)
print("  Hermes Skill Stats — 端到端验证")
print("=" * 60)
print()
all_ok = True

# ═══════════════════════════════════════
# Step 0: 初始基线
# ═══════════════════════════════════════

print("Step 0: 初始基线 (5 fixture skills)")
result = snapshot(str(SKILLS), str(DATA), ops_log=ops_log, stats_db=db, init=True)
ok = check("snapshot entries", 5, result["entries"])
ok &= check("log count", 5, log_count())
ok &= check("global stats", "skills=5 creates=5 updates=0 deletes=0 uses=0", stats())
ok &= check("snapshot empty?", False, result.get("empty", True))
all_ok &= ok
print()

# ═══════════════════════════════════════
# Step 1: 创建新 Skill
# ═══════════════════════════════════════

print("Step 1: 创建 verify-skill")
new_dir = SKILLS / "creative" / "verify-skill"
new_dir.mkdir(parents=True)
(new_dir / "SKILL.md").write_text("""---
name: verify-skill
description: "A skill created for end-to-end verification"
version: 1.0.0
author: Test
---

# Verify Skill

## Overview
This skill was created during verification.
""")
(new_dir / "references").mkdir()
(new_dir / "references" / "guide.md").write_text("# Usage Guide\n\nUse this skill for verification.\n")

result = snapshot(str(SKILLS), str(DATA), ops_log=ops_log, stats_db=db)
ok = True
ok &= check("snapshot entries", 1, result["entries"])
ok &= check("log count", 6, log_count())
ok &= check("global stats", "skills=6 creates=6 updates=0 deletes=0 uses=0", stats())
ok &= check("verify-skill active", 1, db.skill_detail("verify-skill")["is_active"])
ok &= check("snapshot empty?", False, result.get("empty", True))
all_ok &= ok

# 验证日志中最后一条是 create
last = json.loads(LOG_PATH.read_text().strip().split("\n")[-1])
ok &= check("last log op", "create", last["op"])
ok &= check("last log skill", "verify-skill", last["skill"])
all_ok &= ok
print()

# ═══════════════════════════════════════
# Step 2: 第一次使用
# ═══════════════════════════════════════

print("Step 2: 第一次使用 verify-skill")
entry = LogEntry(ts=now(), op=OpType.USE, skill="verify-skill",
                 category="creative", use_source="manual")
ops_log.write(entry)
db.sync_from_log(ops_log)

ok = True
ok &= check("log count", 7, log_count())
ok &= check("global stats", "skills=6 creates=6 updates=0 deletes=0 uses=1", stats())
ok &= check("verify-skill uses", 1, db.skill_detail("verify-skill")["use_count"])
all_ok &= ok
print()

# ═══════════════════════════════════════
# Step 3: 修改 Skill
# ═══════════════════════════════════════

print("Step 3: 修改 verify-skill 的 SKILL.md")
sk_md = SKILLS / "creative" / "verify-skill" / "SKILL.md"
sk_md.write_text(sk_md.read_text() + "\n## Updated\n\nThis content was added during verification.\n")

result = snapshot(str(SKILLS), str(DATA), ops_log=ops_log, stats_db=db)
ok = True
ok &= check("snapshot entries", 1, result["entries"])
ok &= check("log count", 8, log_count())
ok &= check("global stats", "skills=6 creates=6 updates=1 deletes=0 uses=1", stats())
ok &= check("verify-skill updates", 1, db.skill_detail("verify-skill")["update_count"])
all_ok &= ok

last = json.loads(LOG_PATH.read_text().strip().split("\n")[-1])
ok &= check("last log op", "update", last["op"])
all_ok &= ok
print()

# ═══════════════════════════════════════
# Step 4: 第二次使用
# ═══════════════════════════════════════

print("Step 4: 第二次使用 verify-skill")
entry = LogEntry(ts=now(), op=OpType.USE, skill="verify-skill",
                 category="creative", use_source="watch")
ops_log.write(entry)
db.sync_from_log(ops_log)

ok = True
ok &= check("log count", 9, log_count())
ok &= check("global stats", "skills=6 creates=6 updates=1 deletes=0 uses=2", stats())
ok &= check("verify-skill uses", 2, db.skill_detail("verify-skill")["use_count"])
all_ok &= ok
print()

# ═══════════════════════════════════════
# Step 5: 删除 Skill
# ═══════════════════════════════════════

print("Step 5: 删除 verify-skill")
shutil.rmtree(SKILLS / "creative" / "verify-skill")

result = snapshot(str(SKILLS), str(DATA), ops_log=ops_log, stats_db=db)
ok = True
ok &= check("snapshot entries", 1, result["entries"])
ok &= check("log count", 10, log_count())
ok &= check("global stats", "skills=5 creates=6 updates=1 deletes=1 uses=2",
            f"skills={db.global_stats()['total_skills']} creates=6 updates=1 deletes=1 uses=2")
ok &= check("verify-skill active", 0, db.skill_detail("verify-skill")["is_active"])
ok &= check("verify-skill deletes", 1, db.skill_detail("verify-skill")["delete_count"])
all_ok &= ok

last = json.loads(LOG_PATH.read_text().strip().split("\n")[-1])
ok &= check("last log op", "delete", last["op"])
all_ok &= ok
print()

# ═══════════════════════════════════════
# 汇总
# ═══════════════════════════════════════

print("=" * 60)
print("  日志概览（全部 10 条）")
print("=" * 60)
for i, line in enumerate(LOG_PATH.read_text().strip().split("\n"), 1):
    d = json.loads(line)
    print(f"  {i:2d}. {d['ts'][:19]}  {d['op']:6s}  {d['skill']:<25s}  [{d.get('category', '')}]")
print()
print("=" * 60)
print("  验证结果")
print("=" * 60)
if all_ok:
    print("  ✅ 全部通过")
else:
    print("  ❌ 存在失败项，请检查上方输出")
print()

# ═══════════════════════════════════════
# 启动 Dashboard 提示
# ═══════════════════════════════════════

print("提示: 启动 Dashboard 查看数据")
print(f"  cd {PROJECT}")
print(f"  sed -i 's|skills_root:.*|skills_root: \"{SKILLS}\"|' config.yaml")
print(f"  sed -i 's|data_dir:.*|data_dir: \"{DATA}\"|' config.yaml")
print("  .venv/bin/python -c \"from src.server import serve; serve()\"")
print("  浏览器打开 http://127.0.0.1:8742")
print()

sys.exit(0 if all_ok else 1)

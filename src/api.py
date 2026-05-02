"""API 路由 — 所有 /api/* 端点和辅助函数。"""

from __future__ import annotations
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from src.db import StatsDB
from src.log import OpsLog


router = APIRouter()


# ── 辅助 ──────────────────────────────────────

def _get_db(request: Request) -> StatsDB:
    return request.state.db


def _get_log(request: Request) -> OpsLog:
    return request.state.ops_log


def _get_config(request: Request):
    return request.state.config


def _find_skill_dir(skills_root: str, name: str) -> Path | None:
    root = Path(skills_root)
    for cat_dir in sorted(root.iterdir()):
        if cat_dir.is_dir() and not cat_dir.name.startswith("."):
            sd = cat_dir / name
            if sd.exists():
                return sd
    return None


# ═══════════════════════════════════════════
#  T5.2: stats + skills 列表 + 详情
# ═══════════════════════════════════════════

@router.get("/stats")
def api_stats(request: Request):
    """全局统计摘要。"""
    db = _get_db(request)
    return {"ok": True, "data": db.global_stats()}


@router.get("/skills")
def api_skills(
    request: Request,
    category: str | None = None,
    source: str | None = None,
    sort_by: str = "name",
    search: str | None = None,
):
    """Skill 列表，支持过滤和排序。"""
    db = _get_db(request)
    skills = db.skill_list(category=category, source=source, sort_by=sort_by)
    if search:
        q = search.lower()
        skills = [s for s in skills
                  if q in s.get("name", "").lower()
                  or q in s.get("description", "").lower()]
    return {"ok": True, "data": skills}


@router.get("/skills/{name}")
def api_skill_detail(request: Request, name: str):
    """Skill 详情（统计 + 文件列表 + frontmatter）。"""
    db = _get_db(request)
    cfg = _get_config(request)
    stat = db.skill_detail(name)
    if stat is None:
        raise HTTPException(404, f"Skill '{name}' not found")

    skill_dir = _find_skill_dir(cfg.skills_root, name)

    # 解析 frontmatter
    import yaml
    fm: dict = {}
    if skill_dir:
        sk_md = skill_dir / "SKILL.md"
        if sk_md.exists():
            content = sk_md.read_text()
            if content.startswith("---"):
                parts = content.split("---", 2)
                if len(parts) >= 3:
                    try:
                        fm = yaml.safe_load(parts[1]) or {}
                    except yaml.YAMLError:
                        fm = {"_parse_error": True}

    # 文件清单
    files = []
    if skill_dir and skill_dir.exists():
        for f in sorted(skill_dir.rglob("*")):
            if f.is_file():
                rel = str(f.relative_to(skill_dir))
                files.append({"path": rel, "size": f.stat().st_size})

    return {
        "ok": True,
        "data": {
            "stat": {k: v for k, v in stat.items()},
            "frontmatter": fm,
            "files": files,
            "category": skill_dir.parent.name if skill_dir else None,
        },
    }


# ═══════════════════════════════════════════
#  T5.3: trends + usage + events + config
# ═══════════════════════════════════════════

@router.get("/trends")
def api_trends(request: Request, days: int = 30, interval: int = 0):
    """变更趋势。interval=0 按天聚合；>0 按指定分钟数分桶（从日志直接读）。"""
    db = _get_db(request)
    if interval > 0 and interval < 1440:
        ops_log = _get_log(request)
        return {"ok": True, "data": _bucket_from_log(ops_log, days, interval)}
    return {"ok": True, "data": db.trends(days)}


@router.get("/usage")
def api_usage(request: Request, days: int = 30, interval: int = 0):
    """使用趋势。interval=0 按天聚合；>0 按指定分钟数分桶。"""
    db = _get_db(request)
    if interval > 0 and interval < 1440:
        ops_log = _get_log(request)
        return {"ok": True, "data": _bucket_from_log(ops_log, days, interval, use_only=True)}
    return {"ok": True, "data": db.usage_trends(days)}


@router.get("/top-uses")
def api_top_uses(request: Request, n: int = 10):
    """常用 Skills Top N。"""
    db = _get_db(request)
    return {"ok": True, "data": db.top_used_skills(n)}


@router.get("/events")
def api_events(request: Request, since: str | None = None, limit: int = 20):
    """最近操作事件（含 use 事件）。"""
    ops_log = _get_log(request)
    return {"ok": True, "data": ops_log.tail(limit, since)}


@router.get("/config")
def api_config(request: Request):
    """当前前端相关配置。"""
    cfg = _get_config(request)
    return {
        "ok": True,
        "data": {
            "polling_interval": cfg.polling.interval_seconds,
            "auto_refresh": cfg.polling.dashboard_auto_refresh,
        },
    }


# ═══════════════════════════════════════════
#  T5.4: Markdown 渲染
# ═══════════════════════════════════════════

@router.get("/skills/{name}/content")
def api_skill_content(request: Request, name: str):
    """SKILL.md 正文渲染为 HTML。"""
    cfg = _get_config(request)
    skill_dir = _find_skill_dir(cfg.skills_root, name)
    if not skill_dir:
        raise HTTPException(404, f"Skill '{name}' not found")

    sk_md = skill_dir / "SKILL.md"
    if not sk_md.exists():
        raise HTTPException(404, f"SKILL.md not found for '{name}'")

    content = sk_md.read_text()
    # 去掉 frontmatter
    body = content
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            body = parts[2]

    # Markdown → HTML
    import markdown
    from pygments.formatters import HtmlFormatter

    html = markdown.markdown(
        body,
        extensions=["fenced_code", "codehilite", "tables", "toc"],
        extension_configs={
            "codehilite": {
                "css_class": "highlight",
                "guess_lang": True,
            },
        },
    )
    return {
        "ok": True,
        "data": {
            "html": html,
            "highlight_css": HtmlFormatter(style="monokai").get_style_defs(".highlight"),
        },
    }


# ═══════════════════════════════════════════
#  T5.5: 附属文件读取
# ═══════════════════════════════════════════

@router.get("/skills/{name}/file/{file_path:path}")
def api_skill_file(request: Request, name: str, file_path: str):
    """读取 skill 的附属文件内容。"""
    cfg = _get_config(request)
    skill_dir = _find_skill_dir(cfg.skills_root, name)
    if not skill_dir:
        raise HTTPException(404, f"Skill '{name}' not found")

    target = skill_dir / file_path
    # 安全检查：不允许 ../ 越狱
    try:
        target.resolve().relative_to(skill_dir.resolve())
    except (ValueError, FileNotFoundError):
        raise HTTPException(403, "Path traversal denied")

    if not target.exists() or not target.is_file():
        raise HTTPException(404, f"File '{file_path}' not found")

    # 判断是否为文本文件
    text_extensions = {".md", ".py", ".txt", ".yaml", ".yml", ".json",
                       ".html", ".css", ".js", ".sh", ".toml", ".cfg",
                       ".xml", ".tex", ".bib", ".sty", ".cls", ".csv", ".ini"}
    if target.suffix.lower() in text_extensions:
        return PlainTextResponse(target.read_text())
    else:
        raise HTTPException(415, "Binary file — view not supported")


# ═══════════════════════════════════════════
#  辅助: 日志分桶
# ═══════════════════════════════════════════

def _bucket_from_log(ops_log, days: int, interval_min: int,
                     use_only: bool = False) -> list[dict]:
    """从日志读取指定时间范围内的条目，按 interval_min 分桶聚合。

    返回: [{"label": "15:00", "creates": 1, "updates": 0, "deletes": 0, "uses": 0}, ...]
    """
    import json
    from datetime import datetime, timezone, timedelta
    from collections import defaultdict

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    cutoff_ts = cutoff.strftime("%Y-%m-%dT%H:%M")
    interval_s = interval_min * 60

    buckets: dict[int, dict] = defaultdict(
        lambda: {"creates": 0, "updates": 0, "deletes": 0, "uses": 0})

    # 遍历所有日志文件
    for f in ops_log._all_log_files():
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ts = e.get("ts", "")
                if ts < cutoff_ts:
                    continue
                op = e.get("op", "")
                # 解析时间戳到 epoch
                try:
                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    epoch = int(dt.timestamp())
                except (ValueError, TypeError):
                    continue
                bucket_key = (epoch // interval_s) * interval_s
                if op in ("create", "init"):
                    buckets[bucket_key]["creates"] += 1
                elif op == "update":
                    buckets[bucket_key]["updates"] += 1
                elif op == "delete":
                    buckets[bucket_key]["deletes"] += 1
                elif op == "use":
                    buckets[bucket_key]["uses"] += 1

    if not buckets:
        return []

    # 排序并格式化 label
    result = []
    for key in sorted(buckets):
        dt = datetime.fromtimestamp(key, tz=timezone.utc)
        if interval_min < 60:
            label = dt.strftime("%H:%M")
        elif interval_min < 1440:
            # Show date for day boundaries
            if dt.hour == 0 and dt.minute == 0:
                label = dt.strftime("%m-%d")
            else:
                label = dt.strftime("%H:%M")
        else:
            label = dt.strftime("%m-%d")
        item = {"label": label, **buckets[key]}
        result.append(item)

    return result


# ═══════════════════════════════════════════
#  T5.6: 全局异常处理
# ═══════════════════════════════════════════

@router.get("/health")
def api_health():
    """健康检查。"""
    return {"ok": True, "status": "running"}

"""CLI 统计输出 — 从 SQLite 查询并格式化表格/列表。"""

from __future__ import annotations
import unicodedata
from src.db import StatsDB


def _dwidth(s: str) -> int:
    """CJK 感知的终端显示宽度。"""
    w = 0
    for ch in s:
        w += 2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1
    return w


def _pad(s: str, width: int) -> str:
    return s + " " * max(0, width - _dwidth(s))


def _hline(widths: list[int], l: str, m: str, r: str) -> str:
    return l + m.join("─" * w for w in widths) + r


def _row(cells: list[str], widths: list[int]) -> str:
    return "│ " + " │ ".join(_pad(c, w) for c, w in zip(cells, widths)) + " │"


# ── hss stats ──────────────────────────────────

def stats_global(db: StatsDB) -> str:
    headers = ["Category", "Skills", "Creates", "Updates", "Deletes", "Uses"]
    dist = db.category_distribution()
    rows_data = []
    for d in dist:
        cat = d["category"]
        cat_skills = db.skill_list(category=cat)
        creates = sum(r["create_count"] for r in cat_skills)
        updates = sum(r["update_count"] for r in cat_skills)
        deletes = sum(r["delete_count"] for r in cat_skills)
        uses = sum(r["use_count"] for r in cat_skills)
        rows_data.append([cat, str(d["count"]), str(creates),
                          str(updates), str(deletes), str(uses)])

    s = db.global_stats()
    total = ["TOTAL", str(s["total_skills"]), str(s["total_creates"]),
             str(s["total_updates"]), str(s["total_deletes"]),
             str(s["total_uses"])]

    widths = [max(_dwidth(h), _dwidth(t), 8) for h, t in zip(headers, total)]

    out = [
        _hline(widths, "┌", "┬", "┐"),
        _row(headers, widths),
        _hline(widths, "├", "┼", "┤"),
    ]
    for row in rows_data:
        out.append(_row(row, widths))
    out.append(_hline(widths, "├", "┼", "┤"))
    out.append(_row(total, widths))
    out.append(_hline(widths, "└", "┴", "┘"))
    return "\n".join(out)


def stats_top(db: StatsDB, n: int = 10) -> str:
    top = db.top_skills(n)
    lines = [f"🏆 Top {n} Most Updated Skills", ""]
    for i, r in enumerate(top, 1):
        lines.append(f"  {i:2d}. {r['name']:<35s} {r['update_count']:3d} updates  ({r['category']})")
    return "\n".join(lines)


def stats_top_uses(db: StatsDB, n: int = 10) -> str:
    top = db.top_used_skills(n)
    if not top:
        return "🔥 No usage data yet. Start 'hss watch' to track usage."
    lines = [f"🔥 Most Used Skills", ""]
    for i, r in enumerate(top, 1):
        last = r.get("last_used", "")[:16] if r.get("last_used") else "-"
        lines.append(f"  {i:2d}. {r['name']:<35s} {r['use_count']:3d} uses  (last: {last})")
    return "\n".join(lines)

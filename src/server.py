"""FastAPI 应用入口 — Web Dashboard 服务。

hss serve → uvicorn.run(app, ...)
启动时自动初始化 SQLite，注入 config / db / ops_log 到 request.state。
"""

from __future__ import annotations
import os
import subprocess
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse

from src.config import load_config, AppConfig
from src.log import OpsLog
from src.db import StatsDB


PROJECT_DIR = Path(__file__).resolve().parent.parent

app = FastAPI(title="Hermes Skill Stats", version="1.0.0")

# 静态文件 (挂载时目录不一定存在，在 serve 里确保)
app.mount("/static", StaticFiles(directory=str(PROJECT_DIR / "static")),
          name="static")

templates_dir = PROJECT_DIR / "templates"
templates = Jinja2Templates(directory=str(templates_dir)
                            if templates_dir.exists() else str(PROJECT_DIR))


@app.middleware("http")
async def inject_state(request: Request, call_next):
    """注入 config / db / ops_log 到每个 request.state。"""
    request.state.config = app.state.config
    request.state.db = app.state.db
    request.state.ops_log = app.state.ops_log
    response = await call_next(request)
    return response


# ── 页面路由 ──────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def dashboard_page(request: Request):
    return templates.TemplateResponse("dashboard.html", {"request": request})


@app.get("/skills", response_class=HTMLResponse)
async def skills_page(request: Request):
    return templates.TemplateResponse("skills.html", {"request": request})


@app.get("/skills/{name}", response_class=HTMLResponse)
async def skill_detail_page(request: Request, name: str):
    return templates.TemplateResponse("skill_detail.html",
                                      {"request": request, "skill_name": name})


# ── API 路由（从 api.py 注册）──────────────────

from src.api import router as api_router
app.include_router(api_router, prefix="/api")


# ── 启动入口 ──────────────────────────────────

def serve(host: str = "127.0.0.1", port: int = 8742) -> None:
    """hss serve 命令入口。"""

    # 确保模板目录存在
    for d in [PROJECT_DIR / "templates", PROJECT_DIR / "static"]:
        d.mkdir(parents=True, exist_ok=True)

    # 加载配置
    config = load_config()
    if host and host != "127.0.0.1":
        config.server.host = host
    if port and port != 8742:
        config.server.port = port

    # 初始化日志
    ops_log = OpsLog(
        config.log.path, config.log.max_size_mb,
        config.log.max_files, config.log.retention_days,
    )

    # 初始化 SQLite
    data_dir = Path(config.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    stats_db = StatsDB(str(data_dir / "stats.db"))
    stats_db.init_schema()

    # 启动时同步一次
    result = stats_db.sync_from_log(ops_log)
    if result["processed"] > 0:
        print(f"  ↳ Synced {result['processed']} new event(s) to SQLite")

    # 注入到 app state
    app.state.config = config
    app.state.db = stats_db
    app.state.ops_log = ops_log

    if config.server.host == "0.0.0.0":
        print("⚠️  Binding to 0.0.0.0 — accessible from network!")

    print(f"🚀 hss dashboard started at http://{config.server.host}:{config.server.port}")
    print(f"   Dashboard:  http://{config.server.host}:{config.server.port}/")
    print(f"   Skills:     http://{config.server.host}:{config.server.port}/skills")
    print(f"   API:        http://{config.server.host}:{config.server.port}/api/")
    print(f"\n   Press Ctrl+C to stop")

    import uvicorn
    uvicorn.run(app, host=config.server.host, port=config.server.port,
                log_level="warning")

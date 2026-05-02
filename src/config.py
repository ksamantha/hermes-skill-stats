"""配置加载与验证。支持 YAML 深度合并，三级优先级：默认值 < config.yaml < ~/.hermes/hss_config.yaml。"""

from __future__ import annotations
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml


@dataclass
class LogConfig:
    path: str = "~/.hermes/logs/skill_ops.log"
    max_size_mb: int = 10
    max_files: int = 5
    retention_days: int = 90


@dataclass
class PollingConfig:
    interval_seconds: int = 30
    dashboard_auto_refresh: bool = True


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8742


@dataclass
class AppConfig:
    log: LogConfig = field(default_factory=LogConfig)
    polling: PollingConfig = field(default_factory=PollingConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    skills_root: str = "~/.hermes/skills"
    data_dir: str = "data"


def _merge_dataclass(target: Any, source: dict[str, Any]) -> None:
    """深度合并 dict → dataclass，只覆盖 source 中明确存在的字段。"""
    target_fields = {f.name for f in fields(target)}
    for key, value in source.items():
        if key not in target_fields:
            continue
        if isinstance(value, dict) and hasattr(getattr(target, key), "__dataclass_fields__"):
            _merge_dataclass(getattr(target, key), value)
        else:
            setattr(target, key, value)


def load_config(path: str = "config.yaml") -> AppConfig:
    """加载配置。

    优先级（高 → 低）：
      1. ~/.hermes/hss_config.yaml（用户覆盖）
      2. 项目 config.yaml
      3. 代码默认值
    """
    cfg = AppConfig()

    # 1. 项目默认配置
    project_path = Path(path)
    if project_path.exists():
        with open(project_path) as f:
            data = yaml.safe_load(f) or {}
        _merge_dataclass(cfg, data)

    # 2. 用户覆盖配置
    user_path = Path("~/.hermes/hss_config.yaml").expanduser()
    if user_path.exists():
        with open(user_path) as f:
            data = yaml.safe_load(f) or {}
        _merge_dataclass(cfg, data)

    # 3. 展开路径中的 ~
    if cfg.skills_root.startswith("~"):
        cfg.skills_root = str(Path(cfg.skills_root).expanduser())
    if cfg.log.path.startswith("~"):
        cfg.log.path = str(Path(cfg.log.path).expanduser())

    return cfg

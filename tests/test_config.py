"""Tests for src/config.py — configuration loading and deep merge."""

import tempfile
from pathlib import Path
import os
import yaml

import pytest
from src.config import load_config, AppConfig


def test_default_config():
    """场景 1: 无配置文件 → 全部默认值"""
    cfg = load_config(path="/nonexistent/path/config.yaml")
    assert cfg.log.max_size_mb == 10
    assert cfg.log.max_files == 5
    assert cfg.log.retention_days == 90
    assert cfg.polling.interval_seconds == 30
    assert cfg.polling.dashboard_auto_refresh is True
    assert cfg.server.host == "127.0.0.1"
    assert cfg.server.port == 8742
    assert "hermes/skills" in cfg.skills_root  # ~ expanded
    assert cfg.data_dir == "data"


def test_project_config_overrides(tmp_path):
    """场景 2: 项目 config.yaml 覆盖默认值"""
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.dump({
        "log": {"max_size_mb": 20},
        "server": {"port": 9999},
    }))

    cfg = load_config(path=str(config_path))
    assert cfg.log.max_size_mb == 20       # 覆盖
    assert cfg.log.max_files == 5          # 保持默认
    assert cfg.server.port == 9999         # 覆盖
    assert cfg.server.host == "127.0.0.1"  # 保持默认
    assert cfg.polling.interval_seconds == 30  # 保持默认


def test_user_config_overrides(tmp_path, monkeypatch):
    """场景 3: 用户配置优先级 > 项目配置"""
    project_cfg = tmp_path / "config.yaml"
    project_cfg.write_text(yaml.dump({
        "log": {"max_size_mb": 20},
        "server": {"port": 9999},
    }))

    user_home = tmp_path / "fake_home"
    user_home.mkdir()
    hermes_dir = user_home / ".hermes"
    hermes_dir.mkdir()
    user_cfg = hermes_dir / "hss_config.yaml"
    user_cfg.write_text(yaml.dump({
        "log": {"max_size_mb": 5},
    }))

    # Patch expanduser to point to our fake home
    monkeypatch.setattr(Path, "expanduser", lambda self: user_home / str(self).lstrip("~").lstrip("/"))

    cfg = load_config(path=str(project_cfg))
    assert cfg.log.max_size_mb == 5        # 用户覆盖优先
    assert cfg.server.port == 9999         # 项目覆盖保留（用户未覆盖）


def test_tilde_expansion():
    """场景 4: 路径中的 ~ 被展开"""
    cfg = load_config(path="/nonexistent/path/config.yaml")
    assert not cfg.skills_root.startswith("~")
    assert "/" in cfg.skills_root
    assert not cfg.log.path.startswith("~")

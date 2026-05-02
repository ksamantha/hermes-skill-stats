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


def test_multi_source_full(tmp_path):
    """场景 5: 完整多源配置"""
    config = tmp_path / "config.yaml"
    config.write_text(yaml.dump({
        "sources": {
            "hermes": {
                "label": "Hermes Agent",
                "skills_root": "~/.hermes/skills",
                "platform": "hermes",
                "compact": False,
                "watch_enabled": True,
            },
            "openclaw-builtin": {
                "label": "OpenClaw Built-in",
                "skills_root": "~/.npm-global/lib/node_modules/openclaw/skills",
                "category_provider": "fixed",
                "platform": "openclaw",
                "compact": True,
                "watch_enabled": False,
                "readonly": True,
            },
            "openclaw-installed": {
                "label": "OpenClaw Installed",
                "skills_root": "~/.openclaw/skills",
                "category_provider": "fixed",
                "platform": "openclaw",
                "compact": True,
            },
        }
    }))
    cfg = load_config(path=str(config))

    assert cfg.get_source_keys() == ["hermes", "openclaw-builtin", "openclaw-installed"]
    assert cfg.active_platforms == ["hermes", "openclaw"]  # deduplicated

    h = cfg.get_source("hermes")
    assert h is not None
    assert h.label == "Hermes Agent"
    assert h.platform == "hermes"
    assert h.compact is False
    assert h.watch_enabled is True
    assert h.readonly is False
    assert h.category_provider == "filesystem"

    o = cfg.get_source("openclaw-builtin")
    assert o is not None
    assert o.label == "OpenClaw Built-in"
    assert o.platform == "openclaw"
    assert o.compact is True
    assert o.watch_enabled is False
    assert o.readonly is True
    assert o.category_provider == "fixed"

    i = cfg.get_source("openclaw-installed")
    assert i is not None
    assert i.platform == "openclaw"
    assert i.watch_enabled is True  # default

    # 不存在的 key
    assert cfg.get_source("nonexistent") is None


def test_backward_compat_skills_root_only(tmp_path):
    """场景 6: 只有 skills_root，没有 sources → 自动构造 legacy 源"""
    config = tmp_path / "config.yaml"
    config.write_text(yaml.dump({
        "skills_root": "~/.hermes/skills",
    }))
    cfg = load_config(path=str(config))

    assert cfg.get_source_keys() == ["default"]
    assert cfg.active_platforms == ["legacy"]
    d = cfg.get_source("default")
    assert d is not None
    assert d.label == "Legacy"
    assert d.platform == "legacy"
    assert "hermes/skills" in d.skills_root


def test_multi_source_active_platforms_dedup(tmp_path):
    """场景 7: 同一平台多个源时 active_platforms 去重"""
    config = tmp_path / "config.yaml"
    config.write_text(yaml.dump({
        "sources": {
            "a": {"label": "A", "skills_root": "/a", "platform": "openclaw"},
            "b": {"label": "B", "skills_root": "/b", "platform": "openclaw"},
            "c": {"label": "C", "skills_root": "/c", "platform": "hermes"},
        }
    }))
    cfg = load_config(path=str(config))
    # dedup: 保持首次出现顺序
    assert cfg.active_platforms == ["openclaw", "hermes"]
    assert len(cfg.active_platforms) == 2


def test_no_skills_root_and_no_sources(tmp_path):
    """场景 8: 既无 sources 也无 skills_root → 仍有 default 源"""
    config = tmp_path / "config.yaml"
    config.write_text(yaml.dump({
        "log": {"max_size_mb": 5},
    }))
    # pyproject.toml 默认有 skills_root，要模拟无 skills_root 需要手动传
    cfg = load_config(path=str(config))
    # 因为 YAML 中没有 skills_root，所以 AppConfig 的默认值保留了 skills_root
    # 测试：存在 default 源
    assert "default" in cfg.get_source_keys()
    d = cfg.get_source("default")
    assert d is not None
    assert d.platform == "legacy"

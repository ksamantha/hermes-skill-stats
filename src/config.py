"""配置加载与验证。支持 YAML 深度合并，三级优先级：默认值 < config.yaml < ~/.hermes/hss_config.yaml。

v1.0.1: 新增多源配置模式（SkillSourceConfig + sources 字典）。
向后兼容：未配置 sources 时，自动从 skills_root 构造单 legacy 源。
"""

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
class SkillSourceConfig:
    """单个 Skill 来源的配置。"""

    label: str = ""
    skills_root: str = ""
    category_provider: str = "filesystem"  # "filesystem" | "fixed"
    manifest: str | None = None
    platform: str = "legacy"
    compact: bool = False             # 是否扁平结构（无 cat/ 层级）
    watch_enabled: bool = True
    readonly: bool = False
    resolve_symlinks: bool = False


@dataclass
class AppConfig:
    log: LogConfig = field(default_factory=LogConfig)
    polling: PollingConfig = field(default_factory=PollingConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    skills_root: str | None = "~/.hermes/skills"
    data_dir: str = "data"
    sources: dict[str, SkillSourceConfig] | None = None

    @property
    def active_platforms(self) -> list[str]:
        """返回所有启用的平台列表（去重，保持首次出现顺序）。"""
        if self.sources:
            seen: list[str] = []
            for s in self.sources.values():
                if s.platform not in seen:
                    seen.append(s.platform)
            return seen
        return ["legacy"]

    def get_source_keys(self) -> list[str]:
        """返回所有源的 key 列表。"""
        if self.sources:
            return list(self.sources.keys())
        return ["default"]

    def get_source(self, key: str) -> SkillSourceConfig | None:
        """获取指定 key 对应的源配置。"""
        if self.sources and key in self.sources:
            return self.sources[key]
        if key == "default" and self.skills_root:
            return SkillSourceConfig(
                label="Default",
                skills_root=self.skills_root,
                platform="legacy",
            )
        return None


def _merge_dataclass(target: Any, source: dict[str, Any]) -> None:
    """深度合并 dict → dataclass，只覆盖 source 中明确存在的字段。"""
    target_fields = {f.name for f in fields(target)}
    for key, value in source.items():
        if key not in target_fields:
            continue
        attr = getattr(target, key)
        if isinstance(value, dict) and hasattr(attr, "__dataclass_fields__"):
            _merge_dataclass(attr, value)
        else:
            setattr(target, key, value)


def _convert_sources(raw: dict[str, Any]) -> dict[str, SkillSourceConfig]:
    """将 YAML 中的 sources 原始 dict 转换为 SkillSourceConfig 字典。"""
    result: dict[str, SkillSourceConfig] = {}
    for key, val in raw.items():
        if isinstance(val, dict):
            result[key] = SkillSourceConfig(**val)
        else:
            result[key] = SkillSourceConfig()
    return result


def _expand_paths(cfg: AppConfig) -> None:
    """展开所有配置中的 ~ 路径。"""
    # skills_root
    if cfg.skills_root and cfg.skills_root.startswith("~"):
        cfg.skills_root = str(Path(cfg.skills_root).expanduser())
    # log.path
    if cfg.log.path.startswith("~"):
        cfg.log.path = str(Path(cfg.log.path).expanduser())
    # 每个 source 的 skills_root
    if cfg.sources:
        for sk, sc in cfg.sources.items():
            if sc.skills_root.startswith("~"):
                sc.skills_root = str(Path(sc.skills_root).expanduser())


def load_config(path: str = "config.yaml") -> AppConfig:
    """加载配置。

    优先级（高 → 低）：
      1. ~/.hermes/hss_config.yaml（用户覆盖）
      2. 项目 config.yaml
      3. 代码默认值

    多源模式：
      - config.yaml 中定义 sources 字典 → 多源模式
      - 只定义 skills_root → 向后兼容单源模式，自动构造一个 legacy 源
    """
    cfg = AppConfig()

    # 1. 项目默认配置
    project_path = Path(path)
    if project_path.exists():
        with open(project_path) as f:
            data = yaml.safe_load(f) or {}
        _merge_dataclass(cfg, data)
        # 处理 sources 转换（YAML dict → SkillSourceConfig 字典）
        if "sources" in data and isinstance(data["sources"], dict):
            cfg.sources = _convert_sources(data["sources"])

    # 2. 用户覆盖配置
    user_path = Path("~/.hermes/hss_config.yaml").expanduser()
    if user_path.exists():
        with open(user_path) as f:
            data = yaml.safe_load(f) or {}
        _merge_dataclass(cfg, data)
        if "sources" in data and isinstance(data["sources"], dict):
            raw_sources = data["sources"]
            if cfg.sources is None:
                cfg.sources = {}
            cfg.sources.update(_convert_sources(raw_sources))

    # 3. 展开路径中的 ~
    _expand_paths(cfg)

    # 4. 向后兼容：没 sources 但有 skills_root → 自动构造 legacy 源
    if cfg.sources is None and cfg.skills_root:
        cfg.sources = {
            "default": SkillSourceConfig(
                label="Legacy",
                skills_root=cfg.skills_root,
                platform="legacy",
            )
        }

    return cfg

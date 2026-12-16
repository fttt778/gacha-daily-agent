"""配置与路径发现。

优先级：环境变量 > config.json（项目根或当前目录） > 默认值（相对项目根 engines/）。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent

DEFAULT_OKWW_WORKING = (
    PROJECT_ROOT
    / "engines"
    / "ok-ww"
    / "ok-ww"
    / "data"
    / "apps"
    / "ok-ww"
    / "working"
)
DEFAULT_OKWW_PYTHON = (
    PROJECT_ROOT / "engines" / "ok-ww" / "ok-ww" / "data" / "apps" / "ok-ww" / "python" / "python.exe"
)
DEFAULT_ZZZ_ROOT = (
    PROJECT_ROOT / "engines" / "zzz-od" / "ZenlessZoneZero-OneDragon-v2.6.2-Full"
)
DEFAULT_ZZZ_URL = "http://127.0.0.1:23001/mcp"


@dataclass
class Config:
    project_root: Path = PROJECT_ROOT
    okww_working_dir: Path = DEFAULT_OKWW_WORKING
    okww_python: Path = DEFAULT_OKWW_PYTHON
    okww_url: str | None = None  # 为 None 时从 working/logs/mcp/connections 发现
    okww_token: str | None = None
    zzz_root: Path = DEFAULT_ZZZ_ROOT
    zzz_url: str = DEFAULT_ZZZ_URL
    state_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "state")
    timeout: float = 30.0
    okww_poll_interval: float = 2.0
    zzz_poll_interval: float = 2.0
    knowledge_dir: Path = field(default_factory=lambda: PACKAGE_DIR / "knowledge")

    @classmethod
    def load(cls, project_root: Path | str | None = None) -> "Config":
        root = Path(project_root).resolve() if project_root else PROJECT_ROOT
        cfg = cls(project_root=root)
        cfg.state_dir = root / "state"
        for candidate in (root / "config.json", Path.cwd() / "config.json"):
            if candidate.is_file():
                try:
                    data = json.loads(candidate.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    data = {}
                cfg._apply(data, root)
                break
        env = os.environ
        if env.get("GACHA_OKWW_WORKING"):
            cfg.okww_working_dir = Path(env["GACHA_OKWW_WORKING"])
        if env.get("GACHA_OKWW_URL"):
            cfg.okww_url = env["GACHA_OKWW_URL"]
        if env.get("GACHA_OKWW_TOKEN"):
            cfg.okww_token = env["GACHA_OKWW_TOKEN"]
        if env.get("GACHA_ZZZ_URL"):
            cfg.zzz_url = env["GACHA_ZZZ_URL"]
        if env.get("GACHA_STATE_DIR"):
            cfg.state_dir = Path(env["GACHA_STATE_DIR"])
        return cfg

    def _apply(self, data: dict, root: Path) -> None:
        def p(value: str | None) -> Path | None:
            if not value:
                return None
            path = Path(value)
            return path if path.is_absolute() else (root / path)

        if data.get("okww_working_dir"):
            self.okww_working_dir = p(data["okww_working_dir"])  # type: ignore[assignment]
        if data.get("okww_python"):
            self.okww_python = p(data["okww_python"])  # type: ignore[assignment]
        if data.get("okww_url"):
            self.okww_url = data["okww_url"]
        if data.get("okww_token"):
            self.okww_token = data["okww_token"]
        if data.get("zzz_root"):
            self.zzz_root = p(data["zzz_root"])  # type: ignore[assignment]
        if data.get("zzz_url"):
            self.zzz_url = data["zzz_url"]
        if data.get("state_dir"):
            self.state_dir = p(data["state_dir"])  # type: ignore[assignment]
        if data.get("timeout"):
            self.timeout = float(data["timeout"])

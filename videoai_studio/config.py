"""Configuration et chemins de l'application.

Sur Windows, le dossier par défaut est E:\\VideoAI_Studio (modifiable via
videoai.json). Tout est relatif à la racine de l'application sinon.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import APP_NAME, PROJECT_EXT, __version__

APP_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_ROOT = Path("E:/VideoAI_Studio")

_SUBDIRS = [
    "application", "core", "ai", "video_engine", "audio_engine", "timeline",
    "effects", "subtitles", "templates", "assets", "models", "plugins",
    "tests", "documentation", "logs", "exports", "projects", "cache",
    "assets/sfx", "cache/proxies",
]


class Config:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else self._detect_root()
        self.data_dir = self.root / "application" if (self.root / "application").exists() else self.root
        self.user_config_path = self.data_dir / "videoai.json"

    @staticmethod
    def _detect_root() -> Path:
        env = os.environ.get("VIDEOAI_HOME")
        if env:
            return Path(env)
        if os.name == "nt" and DEFAULT_ROOT.drive:
            try:
                if DEFAULT_ROOT.anchor and Path(DEFAULT_ROOT.anchor).exists():
                    return DEFAULT_ROOT
            except OSError:
                pass
        return APP_ROOT

    def ensure_dirs(self) -> None:
        for sub in _SUBDIRS:
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    # --- réglages utilisateur persistants ---------------------------------
    DEFAULTS = {
        "version": __version__,
        "app_name": APP_NAME,
        "project_ext": PROJECT_EXT,
        "hw_profile": "auto",              # auto | low | balanced | high
        "whisper_model": "auto",           # auto | tiny | base | small | medium
        "language": None,                  # None = détection auto
        "silence_thresh_db": -35.0,
        "silence_min_dur": 0.45,
        "fillers": ["euh", "euhh", "hmm", "hum", "ben", "bah", "uh", "um", "erm"],
        "proxy_enabled": "auto",
        "export_preset": "youtube_1080p",
        "autosave_sec": 45,
        "sfx_enabled": True,
        "zooms_enabled": True,
        "transitions_enabled": True,
    }

    def load(self) -> dict:
        cfg = dict(self.DEFAULTS)
        try:
            cfg.update(json.loads(self.user_config_path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        return cfg

    def save(self, cfg: dict) -> None:
        self.user_config_path.parent.mkdir(parents=True, exist_ok=True)
        self.user_config_path.write_text(
            json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def path(self, *parts: str) -> Path:
        p = self.root.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def logs_dir(self) -> Path:
        return self.path("logs")


def setup_logging(cfg: Config) -> Path:
    import logging
    from datetime import datetime

    logs = cfg.logs_dir()
    logs.mkdir(parents=True, exist_ok=True)
    log_file = logs / f"studio_{datetime.now():%Y%m%d}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(log_file, encoding="utf-8"),
                  logging.StreamHandler(sys.stderr)],
    )
    return log_file

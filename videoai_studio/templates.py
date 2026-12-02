"""Templates de montage : chaque template réunit styles de sous-titres,
effets, rythme, cadrage et réglages d'export. Tous sont modifiables (JSON)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_TEMPLATES: dict[str, dict[str, Any]] = {
    "youtube_dyn": {
        "label": "YouTube dynamique",
        "subtitle_style": "youtube_dyn",
        "pacing": {"strength": 0.8, "min_keep": 0.35},
        "zooms": {"enabled": True, "amount": 0.12, "min_energy_db": -28.0},
        "sfx": {"enabled": True, "on_cut": "whoosh", "every_n_cuts": 6},
        "transitions": {"enabled": True, "type": "fade", "dur": 0.2},
        "reframe": {"mode": "off", "aspect": "16:9"},
        "export": {"preset": "youtube_1080p"},
    },
    "documentaire": {
        "label": "YouTube documentaire",
        "subtitle_style": "documentaire",
        "pacing": {"strength": 0.35, "min_keep": 0.7},
        "zooms": {"enabled": True, "amount": 0.07, "min_energy_db": -25.0},
        "sfx": {"enabled": False},
        "transitions": {"enabled": True, "type": "fade", "dur": 0.5},
        "reframe": {"mode": "off", "aspect": "16:9"},
        "export": {"preset": "youtube_1080p"},
    },
    "storytelling": {
        "label": "Storytelling",
        "subtitle_style": "storytelling",
        "pacing": {"strength": 0.5, "min_keep": 0.5},
        "zooms": {"enabled": True, "amount": 0.09, "min_energy_db": -27.0},
        "sfx": {"enabled": True, "on_cut": "riser", "every_n_cuts": 10},
        "transitions": {"enabled": True, "type": "fade", "dur": 0.35},
        "reframe": {"mode": "off", "aspect": "16:9"},
        "export": {"preset": "youtube_1080p"},
    },
    "shorts_viral": {
        "label": "Shorts viral (9:16)",
        "subtitle_style": "mot_par_mot",
        "pacing": {"strength": 0.9, "min_keep": 0.25},
        "zooms": {"enabled": True, "amount": 0.15, "min_energy_db": -30.0},
        "sfx": {"enabled": True, "on_cut": "pop", "every_n_cuts": 3},
        "transitions": {"enabled": False},
        "reframe": {"mode": "intelligent", "aspect": "9:16"},
        "export": {"preset": "shorts_1080x1920"},
    },
    "gaming": {
        "label": "Gaming",
        "subtitle_style": "gaming",
        "pacing": {"strength": 0.85, "min_keep": 0.3},
        "zooms": {"enabled": True, "amount": 0.14, "min_energy_db": -26.0},
        "sfx": {"enabled": True, "on_cut": "impact", "every_n_cuts": 5},
        "transitions": {"enabled": True, "type": "flash", "dur": 0.12},
        "reframe": {"mode": "off", "aspect": "16:9"},
        "export": {"preset": "youtube_1080p60"},
    },
    "podcast": {
        "label": "Podcast",
        "subtitle_style": "deux_lignes",
        "pacing": {"strength": 0.25, "min_keep": 0.8},
        "zooms": {"enabled": False},
        "sfx": {"enabled": False},
        "transitions": {"enabled": True, "type": "fade", "dur": 0.4},
        "reframe": {"mode": "off", "aspect": "16:9"},
        "export": {"preset": "youtube_1080p"},
    },
    "scientifique": {
        "label": "Vulgarisation scientifique",
        "subtitle_style": "mots_cles",
        "pacing": {"strength": 0.45, "min_keep": 0.55},
        "zooms": {"enabled": True, "amount": 0.08, "min_energy_db": -27.0},
        "sfx": {"enabled": True, "on_cut": "whoosh", "every_n_cuts": 8},
        "transitions": {"enabled": True, "type": "fade", "dur": 0.3},
        "reframe": {"mode": "off", "aspect": "16:9"},
        "export": {"preset": "youtube_1080p"},
    },
    "educatif": {
        "label": "Vidéo éducative",
        "subtitle_style": "deux_lignes",
        "pacing": {"strength": 0.4, "min_keep": 0.6},
        "zooms": {"enabled": True, "amount": 0.08, "min_energy_db": -28.0},
        "sfx": {"enabled": False},
        "transitions": {"enabled": True, "type": "fade", "dur": 0.3},
        "reframe": {"mode": "off", "aspect": "16:9"},
        "export": {"preset": "youtube_1080p"},
    },
}


def templates_dir(cfg_root: Path) -> Path:
    d = cfg_root / "templates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ensure_defaults(cfg_root: Path) -> dict[str, dict]:
    d = templates_dir(cfg_root)
    for name, tpl in DEFAULT_TEMPLATES.items():
        p = d / f"{name}.json"
        if not p.exists():
            p.write_text(json.dumps(tpl, indent=2, ensure_ascii=False),
                         encoding="utf-8")
    return load_all(cfg_root)


def load_all(cfg_root: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for p in sorted(templates_dir(cfg_root).glob("*.json")):
        try:
            out[p.stem] = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
    return out or dict(DEFAULT_TEMPLATES)


def get(cfg_root: Path, name: str) -> dict:
    all_t = load_all(cfg_root)
    return all_t.get(name) or all_t.get("youtube_dyn") or DEFAULT_TEMPLATES["youtube_dyn"]


def save(cfg_root: Path, name: str, tpl: dict) -> Path:
    p = templates_dir(cfg_root) / f"{name}.json"
    p.write_text(json.dumps(tpl, indent=2, ensure_ascii=False), encoding="utf-8")
    return p

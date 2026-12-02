"""Détection matérielle et choix du profil de performance.

Règles du projet :
- ne JAMAIS supposer un GPU NVIDIA ;
- détecter ce qui existe réellement (AMD/AMF, NVIDIA/NVENC, Intel/QSV, VAAPI) ;
- fournir un mode CPU universel ;
- un mode « PC faible » privilégie la fluidité et la stabilité.
"""
from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass, field


def _ram_bytes() -> int:
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        st = MEMORYSTATUSEX(); st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        try:
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return int(st.ullTotalPhys)
        except Exception:
            return 8 * 1024**3
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 8 * 1024**3


def _gpu_names() -> list[str]:
    names: list[str] = []
    if os.name == "nt":
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "(Get-CimInstance Win32_VideoController).Name"],
                capture_output=True, text=True, timeout=15)
            names = [n.strip() for n in out.stdout.splitlines() if n.strip()]
        except Exception:
            pass
    else:
        for tool in ("nvidia-smi", "rocm-smi"):
            if shutil.which(tool):
                names.append(tool)
    if shutil.which("nvidia-smi"):
        names.append("NVIDIA (nvidia-smi détecté)")
    return sorted(set(names))


@dataclass
class Hardware:
    cpu: str = ""
    cores: int = os.cpu_count() or 2
    ram_gb: float = 8.0
    os_name: str = platform.system()
    gpus: list[str] = field(default_factory=list)
    profile: str = "balanced"          # low | balanced | high
    hw_encoders: list[str] = field(default_factory=list)

    @property
    def low_power(self) -> bool:
        return self.profile == "low"

    def summary(self) -> str:
        g = ", ".join(self.gpus) if self.gpus else "aucun GPU exploitable détecté"
        return (f"CPU: {self.cpu or '?'} ({self.cores} threads) | RAM: {self.ram_gb:.0f} Go | "
                f"OS: {self.os_name} | GPU: {g} | Profil: {self.profile} | "
                f"Encoders matériels: {', '.join(self.hw_encoders) or 'aucun (CPU)'}")


def detect(ffmpeg: str | None = None, encoders: list[str] | None = None) -> Hardware:
    hw = Hardware()
    hw.cpu = platform.processor() or platform.machine()
    hw.ram_gb = _ram_bytes() / 1024**3
    hw.gpus = _gpu_names()
    if encoders is not None:
        hw.hw_encoders = encoders
    else:
        hw.hw_encoders = _probe_hw_encoders(ffmpeg)

    score = (hw.cores >= 8) + (hw.ram_gb >= 24) + bool(hw.hw_encoders)
    if hw.cores < 4 or hw.ram_gb < 6:
        hw.profile = "low"
    elif score >= 2:
        hw.profile = "high"
    else:
        hw.profile = "balanced"
    return hw


def _probe_hw_encoders(ffmpeg: str | None) -> list[str]:
    """Interroge FFmpeg : les encoders listés dépendent du build, pas du GPU ;
    on teste ensuite réellement l'initialisation des plus prometteurs."""
    found: list[str] = []
    if not ffmpeg:
        return found
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", "-encoders"],
                             capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return found
    candidates = {
        "h264_amf": "AMD AMF (h264)", "hevc_amf": "AMD AMF (hevc)",
        "h264_nvenc": "NVIDIA NVENC", "h264_qsv": "Intel QSV",
        "h264_vaapi": "VAAPI",
    }
    for key, label in candidates.items():
        if key in out:
            found.append(label)
    return found


def can_use_encoder(ffmpeg: str, encoder: str) -> bool:
    """Test réel : on initialise l'encoder sur 1 frame. Évite les faux positifs."""
    try:
        r = subprocess.run(
            [ffmpeg, "-hide_banner", "-v", "error",
             "-f", "lavfi", "-i", "color=black:s=256x256:d=0.1",
             "-c:v", encoder, "-f", "null", "-"],
            capture_output=True, timeout=30)
        return r.returncode == 0
    except Exception:
        return False


def pick_video_encoder(ffmpeg: str, prefer_hw: bool = True) -> tuple[str, list[str]]:
    """Retourne (encoder, extra_args). AMD/AMF en priorité, sinon CPU x264."""
    if prefer_hw and os.name == "nt" and can_use_encoder(ffmpeg, "h264_amf"):
        return "h264_amf", ["-quality", "speed", "-rc", "vbr_peak"]
    if prefer_hw and can_use_encoder(ffmpeg, "h264_vaapi"):
        return "h264_vaapi", ["-vaapi_device", "/dev/dri/renderD128"]
    if prefer_hw and can_use_encoder(ffmpeg, "h264_nvenc"):
        return "h264_nvenc", ["-preset", "p2"]
    return "libx264", ["-preset", "veryfast"]

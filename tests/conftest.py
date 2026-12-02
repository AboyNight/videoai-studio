"""Fixtures : vidéo de test réelle générée par FFmpeg (30 s, tonalités + silences)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from videoai_studio.ffmpeg_tools import find_ffmpeg, run  # noqa: E402


@pytest.fixture(scope="session")
def fixture_video(tmp_path_factory) -> Path:
    ff = find_ffmpeg()
    out = tmp_path_factory.mktemp("media") / "fixture.mp4"
    r = run([ff, "-y", "-v", "error",
             "-f", "lavfi", "-i", "testsrc2=d=30:s=640x360:r=25",
             "-f", "lavfi", "-i",
             "aevalsrc=sin(2*PI*440*t)*lt(mod(t\\,5)\\,3):d=30:s=16000",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
             "-c:a", "aac", "-shortest", str(out)], timeout=300)
    assert r.returncode == 0, r.stderr
    return out


@pytest.fixture(scope="session")
def analysis(fixture_video):
    from videoai_studio.config import Config
    from videoai_studio.hw import Hardware
    from videoai_studio.pipeline import Studio
    st = Studio(Config(), Hardware())
    an = st.analyze(str(fixture_video), do_transcribe=False)
    return an

"""Tests réels de bout en bout (FFmpeg, audio, timeline, projet, sous-titres,
effets, shorts, export vidéo complète)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


# --- matériel / médias ----------------------------------------------------
def test_hw_detect_profile():
    from videoai_studio.hw import detect
    hw = detect()
    assert hw.cores >= 1 and hw.ram_gb > 0
    assert hw.profile in {"low", "balanced", "high"}


def test_probe_summary(fixture_video):
    from videoai_studio.ffmpeg_tools import probe_summary
    info = probe_summary(str(fixture_video))
    assert info["has_video"] and info["has_audio"]
    assert 29.0 < info["duration"] < 31.0
    assert info["width"] == 640 and info["height"] == 360


def test_import_media_and_space_check(fixture_video):
    from videoai_studio import media
    item = media.import_media(str(fixture_video))
    assert item.duration > 29
    assert media.check_space(Path(fixture_video).anchor or ".", 0.001)


# --- analyse audio ----------------------------------------------------------
def test_silences_detected(analysis):
    # motif 3s de ton / 2s de silence -> 6 silences attendus
    assert len(analysis.silences) >= 5


def test_energy_curve(analysis):
    times, db = analysis.energy
    assert len(times) > 100
    voiced = db > -40
    assert voiced.any() and (~voiced).any()


def test_scenes_detected(analysis):
    assert len(analysis.scenes) >= 1
    assert analysis.scenes[0]["end"] > analysis.scenes[0]["start"]


# --- timeline ---------------------------------------------------------------
def test_timeline_operations():
    from videoai_studio.timeline import Clip, Timeline
    tl = Timeline()
    c = tl.add(Clip(id="a", track_id="v1", src="x.mp4", start=0.0,
                    src_in=0.0, src_out=10.0))
    tl.split(5.0)
    assert len(tl.clips) == 2
    assert abs(tl.clips_on("v1")[0].duration - 5.0) < 1e-6
    assert tl.move("a", 2.0) and tl.get("a").start == 2.0
    assert tl.trim("b2-inexistant", "in", 1.0) is False
    c2 = tl.get([c.id for c in tl.clips if c.id != "a"][0])
    assert tl.trim(c2.id, "out", 2.0)
    assert abs(c2.duration - 7.0) < 1e-6
    d = tl.to_dict()
    tl2 = Timeline.from_dict(d)
    assert len(tl2.clips) == 2 and tl2.duration() == pytest.approx(tl.duration())


# --- montage auto -----------------------------------------------------------
def test_autoedit_removes_silences(analysis):
    from videoai_studio.config import Config
    from videoai_studio.hw import Hardware
    from videoai_studio.pipeline import Studio
    st = Studio(Config(), Hardware())
    tl, stats = st.auto_edit(analysis, "youtube_dyn")
    assert stats["kept"] >= 5
    assert stats["duration_out"] < analysis.info["duration"] * 0.85
    vclips = tl.clips_on("v1")
    # non-chevauchement et continuité
    for a, b in zip(vclips, vclips[1:]):
        assert abs(a.end - b.start) < 0.5


def test_autoedit_respects_template_pacing(analysis):
    from videoai_studio.config import Config
    from videoai_studio.hw import Hardware
    from videoai_studio.pipeline import Studio
    st = Studio(Config(), Hardware())
    _, s_dyn = st.auto_edit(analysis, "youtube_dyn")
    _, s_doc = st.auto_edit(analysis, "documentaire")
    assert s_doc["duration_out"] >= s_dyn["duration_out"] - 1.0


# --- projet -----------------------------------------------------------------
def test_project_roundtrip_and_autosave(tmp_path, fixture_video):
    from videoai_studio.project import MediaItem, Project
    from videoai_studio.timeline import Clip
    p = Project(name="Test")
    p.add_media(MediaItem(path=str(fixture_video), duration=30.0))
    p.save(tmp_path / "test.vproj")
    p2 = Project.load(tmp_path / "test.vproj")
    assert p2.name == "Test"
    assert p2.media[0].path == str(fixture_video)
    p2.timeline.clips.append(
        Clip(id="z", track_id="v1", src="x", start=0, src_in=0, src_out=1))
    p2.autosave()
    p3 = Project.load(tmp_path / "test.vproj")
    assert getattr(p3, "recovered_from_autosave", False) is True
    assert any(c.id == "z" for c in p3.timeline.clips)


# --- sous-titres --------------------------------------------------------------
def test_subtitle_exports(tmp_path):
    from videoai_studio.subtitles import export_files, to_ass, to_srt, to_vtt
    subs = [{"start": 0.0, "end": 1.4, "text": "Voici un secret incroyable.",
             "words": [{"start": 0.0 + i * 0.3, "end": 0.28 + i * 0.3, "word": w}
                       for i, w in enumerate("Voici un secret incroyable.".split())]}]
    assert "00:00:00,000 --> " in to_srt(subs)
    assert "WEBVTT" in to_vtt(subs)
    ass = to_ass(subs, "youtube_dyn")
    assert "[Script Info]" in ass and "Dialogue: 0" in ass
    paths = export_files(subs, tmp_path, "st", "gaming")
    for k in ("srt", "vtt", "ass"):
        assert Path(paths[k]).stat().st_size > 0


# --- effets -------------------------------------------------------------------
def test_sfx_generation(tmp_path):
    from videoai_studio.effects import ensure_sfx
    import wave
    bank = ensure_sfx(tmp_path)
    assert set(bank) == {"whoosh", "impact", "pop", "riser"}
    for p in bank.values():
        with wave.open(p, "rb") as w:
            assert w.getnframes() > 1000


# --- shorts ---------------------------------------------------------------------
def test_shorts_selection_and_export(analysis, fixture_video, tmp_path):
    from videoai_studio.pipeline import Studio
    from videoai_studio.config import Config
    from videoai_studio.hw import Hardware
    st = Studio(Config(), Hardware())
    sents = []
    t = 0.0
    texts = ["Voici un secret incroyable que personne ne connaît.",
             "Pourquoi cette méthode fonctionne-t-elle vraiment ?",
             "Le record a été battu en 3 secondes.",
             "C'est la meilleure solution que j'ai testée."]
    for txt in texts:
        words = [{"start": t + j * 0.3, "end": t + j * 0.3 + 0.28, "word": w}
                 for j, w in enumerate(txt.split())]
        sents.append({"start": t, "end": t + 0.3 * len(txt.split()) + 1.0,
                      "text": txt, "words": words})
        t += 0.3 * len(txt.split()) + 3.0
    from videoai_studio.shorts import find_shorts, short_plan
    found = find_shorts(sents, t, analysis.energy_fn(), targets=[10.0], count=2)
    assert found and found[0]["score"] >= found[-1]["score"]
    # pas de chevauchement
    assert found[0]["end"] <= found[-1]["start"] or found[-1]["end"] <= found[0]["start"]
    plan = short_plan(str(fixture_video), found[0])
    assert plan["aspect"] == "9:16" and plan["subtitles"]
    res = st.export_short(analysis, plan, str(tmp_path / "short.mp4"))
    assert res["ok"]


# --- recadrage -------------------------------------------------------------------
def test_reframe_analysis(fixture_video):
    from videoai_studio.reframe import analyze_subject, cropplan_to_segments
    plan = analyze_subject(str(fixture_video), sample_fps=2.0)
    assert plan, "trajectoire vide"
    assert all(0.0 <= p["cx"] <= 1.0 and 0.0 <= p["cy"] <= 1.0 for p in plan)
    segs = cropplan_to_segments(plan, 640, 360)
    assert segs and segs[0]["w"] == 202  # 360*9/16 arrondi pair


# --- transcription (réseau requis pour télécharger le modèle une fois) ------------
def test_transcription_pipeline(fixture_video):
    pytest.importorskip("faster_whisper")
    from videoai_studio.hw import Hardware
    from videoai_studio.transcription import WhisperEngine
    w = WhisperEngine()
    w.load("tiny", Hardware())
    try:
        r = w.transcribe(str(fixture_video))
        assert r["language"] in ("en", "fr")
        # la fixture est une tonalité : VAD -> 0 segment attendu
        assert isinstance(r["segments"], list)
    finally:
        w.unload()
    assert not w.is_loaded()


# --- export vidéo complet -----------------------------------------------------------
def test_full_export_autoedit(tmp_path, analysis):
    from videoai_studio.config import Config
    from videoai_studio.hw import Hardware
    from videoai_studio.pipeline import Studio
    from videoai_studio.ffmpeg_tools import probe_summary
    st = Studio(Config(), Hardware())
    tl, stats = st.auto_edit(analysis, "youtube_dyn")
    out = tmp_path / "out.mp4"
    res = st.export(analysis, tl, str(out), preset="youtube_720p")
    assert res["ok"], res.get("error", "")
    info = probe_summary(res["output"])
    assert abs(info["duration"] - stats["duration_out"]) < 1.0
    assert info["height"] in (720, 1280)  # pad/scale 720p


def test_export_skip_existing(tmp_path, analysis):
    from videoai_studio.config import Config
    from videoai_studio.hw import Hardware
    from videoai_studio.pipeline import Studio
    st = Studio(Config(), Hardware())
    tl, _ = st.auto_edit(analysis, "youtube_dyn")
    out = tmp_path / "out.mp4"
    out.write_bytes(b"x" * 2_000_000)
    res = st.export(analysis, tl, str(out), preset="youtube_720p")
    assert res.get("skipped") is True

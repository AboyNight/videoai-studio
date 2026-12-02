"""Moteur de rendu/export FFmpeg : assemble réellement la timeline.

- filtergraph construit depuis la timeline : trim, setpts, concat, punch-in
  (zoompan), transitions, textes animés (drawtext), incrustation ASS ;
- audio : trims concaténés + mixage des SFX (adelay + amix) ;
- presets adaptés au matériel (AMF/NVENC/QSV, sinon libx264) ;
- export par lots, reprise (fichier complet déjà présent = ignoré).
"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Any

from .ffmpeg_tools import find_ffmpeg, probe_summary
from .hw import pick_video_encoder
from .subtitles import to_ass

log = logging.getLogger(__name__)

PRESETS: dict[str, dict[str, Any]] = {
    "rapide_480p": dict(w=854, h=480, fps=30, crf=28, x264="veryfast"),
    "youtube_720p": dict(w=1280, h=720, fps=30, crf=23, x264="veryfast"),
    "youtube_1080p": dict(w=1920, h=1080, fps=30, crf=21, x264="medium"),
    "youtube_1080p60": dict(w=1920, h=1080, fps=60, crf=21, x264="medium"),
    "youtube_1440p": dict(w=2560, h=1440, fps=30, crf=20, x264="medium"),
    "youtube_4k": dict(w=3840, h=2160, fps=30, crf=19, x264="slow"),
    "shorts_1080x1920": dict(w=1080, h=1920, fps=30, crf=21, x264="medium"),
    "hq_archives": dict(w=1920, h=1080, fps=30, crf=16, x264="slow"),
}


def _dt_escape(text: str) -> str:
    return (text.replace("\\", "").replace(":", "\\:")
            .replace("'", "\u2019").replace("%", "\\%"))


def build_graph(src_info: dict, timeline_dict: dict, preset: str,
                ass_path: str | None = None,
                sfx_inputs: dict[str, str] | None = None,
                reframe: bool = False) -> tuple[list[str], list[str], str, str | None, dict]:
    """Construit les inputs et le filtergraph.

    Retourne (cmd_inputs, graph_parts, vlabel_final, alabel_final, meta).
    Entrée 0 = média source ; entrées suivantes = fichiers SFX distincts.
    """
    p = dict(PRESETS.get(preset, PRESETS["youtube_1080p"]))
    fps = float(timeline_dict.get("fps") or src_info.get("fps") or 30.0)
    src_w = int(src_info.get("width") or 1920)
    src_h = int(src_info.get("height") or 1080)

    clips = sorted((c for c in timeline_dict.get("clips", [])
                    if c.get("kind") == "video" and c.get("track_id") == "v1"),
                   key=lambda c: c["start"])
    if not clips:
        raise ValueError("Timeline vide : aucun clip vidéo sur la piste v1")

    sfx_inputs = sfx_inputs or {}
    cmd = [clips[0]["src"]]
    sfx_idx: dict[str, int] = {}
    for name, path in sfx_inputs.items():
        sfx_idx[name] = len(cmd)
        cmd += [path]

    fc: list[str] = []
    vlabels: list[str] = []
    a_trims: list[str] = []
    has_audio = bool(src_info.get("has_audio"))

    for i, c in enumerate(clips):
        dur = max(0.04, c["src_out"] - c["src_in"])
        vf: list[str] = []
        zoom = next((e for e in c.get("effects", []) if e.get("type") == "zoom"), None)
        fade = next((e for e in c.get("effects", [])
                     if e.get("type") in ("fade", "flash")), None)
        if zoom:
            amount = min(0.5, max(0.02, float(zoom["params"].get("amount", 0.12))))
            zframes = max(1, int(float(zoom["params"].get("dur", 1.0)) * fps))
            vf.append(
                f"zoompan=z='min(1+{amount:.3f}*on/{zframes},{1 + amount:.3f})'"
                f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d=1:s={src_w}x{src_h}:fps={fps:.0f}")
        if fade:
            fd = float(fade["params"].get("dur", 0.2))
            if fade["type"] == "fade":
                vf.append(f"fade=t=in:st=0:d={fd:.2f}")
        if reframe:
            vf.append(f"crop=w='min(iw,ih*{p['w']}/{p['h']})':h=ih:x='(iw-ow)/2':y=0")
        vf.append("format=yuv420p")
        fc.append(f"[0:v]trim=start={c['src_in']:.3f}:end={c['src_out']:.3f},"
                  f"setpts=PTS-STARTPTS,settb=AVTB," + ",".join(vf) + f"[v{i}]")
        vlabels.append(f"[v{i}]")
        if has_audio:
            fc.append(f"[0:a]atrim=start={c['src_in']:.3f}:end={c['src_out']:.3f},"
                      f"asetpts=PTS-STARTPTS,asettb=AVTB[na{i}]")
            a_trims.append(f"[na{i}]")

    n = len(vlabels)
    if n > 1:
        fc.append("".join(vlabels) + f"concat=n={n}:v=1:a=0[vcat]")
    else:
        fc.append(f"{vlabels[0]}null[vcat]")
    vlabel = "[vcat]"

    if ass_path and Path(ass_path).exists():
        from .subtitles import burn_filter
        fc.append(f"{vlabel}{burn_filter(ass_path)}[vsub]")
        vlabel = "[vsub]"

    text_clips = sorted((c for c in timeline_dict.get("clips", [])
                         if c.get("kind") == "text"), key=lambda c: c["start"])
    import os
    fontfile = os.environ.get("VIDEOAI_FONTFILE")
    for k, tc in enumerate(text_clips):
        txt = (tc.get("src") or "").split(":", 1)[-1]
        if not txt.strip():
            continue
        st = max(0.0, float(tc["start"]))
        en = st + max(0.3, float(tc["src_out"]) - float(tc["src_in"]))
        out_lbl = f"[vtx{k}]"
        bw = max(1, p["h"] // 360)
        font_opt = (f"fontfile='{fontfile}':" if fontfile and Path(fontfile).exists()
                    else "")
        fc.append(f"{vlabel}drawtext={font_opt}text='{_dt_escape(txt)}':"
                  f"fontsize={p['h'] // 17}:fontcolor=white:borderw={bw}:"
                  f"bordercolor=black:x=(w-text_w)/2:y=h*0.10:"
                  f"enable='between(t,{st:.2f},{en:.2f})'{out_lbl}")
        vlabel = out_lbl

    # sortie vidéo : échelle finale + pad (le fps est appliqué via -r en sortie)
    out_w, out_h = p["w"], p["h"]
    fc.append(f"{vlabel}scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,"
              f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2,format=yuv420p[vfinal]")

    # audio principal
    alabel = None
    if has_audio and a_trims:
        if n > 1:
            fc.append("".join(a_trims) + f"concat=n={n}:v=0:a=1[amain]")
        else:
            fc.append(f"{a_trims[0]}anull[amain]")
        alabel = "[amain]"
        # mixage SFX
        sfx_clips = [c for c in timeline_dict.get("clips", []) if c.get("kind") == "sfx"]
        mix = ["[amain]"]
        for j, s in enumerate(sfx_clips):
            name = (s.get("src") or "").split(":", 1)[-1]
            if name not in sfx_idx:
                continue
            fc.append(f"[{sfx_idx[name]}:a]atrim=0:0.5,asetpts=PTS-STARTPTS,"
                      f"volume=0.7,adelay={int(max(0.0, s['start']) * 1000)}:"
                      f"all=1[sxd{j}]")
            mix.append(f"[sxd{j}]")
        if len(mix) > 1:
            fc.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0,"
                      "dynaudnorm=f=200:g=15[aout]")
            alabel = "[aout]"

    meta = {"clips": n, "texts": len(text_clips)}
    return cmd, fc, "[vfinal]", alabel, meta


def render_timeline(src_info: dict, timeline_dict: dict, out_path: str,
                    preset: str = "youtube_1080p", container: str = "mp4",
                    prefer_hw: bool = True, subs: list[dict] | None = None,
                    subtitle_style: str = "youtube_dyn",
                    sfx_dir: str | None = None, reframe: bool = False,
                    skip_existing: bool = True) -> dict:
    """Rendu réel de la timeline. Retourne un rapport d'export."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if skip_existing and out.exists() and out.stat().st_size > 1_000_000:
        return {"ok": True, "skipped": True, "output": str(out)}

    p = dict(PRESETS.get(preset, PRESETS["youtube_1080p"]))
    ff = find_ffmpeg()

    ass_path = None
    if subs:
        ass_path = str(out.with_suffix(".subs.ass"))
        Path(ass_path).write_text(
            to_ass(subs, subtitle_style, p["w"], p["h"]), encoding="utf-8")

    sfx_inputs: dict[str, str] = {}
    if sfx_dir:
        from .effects import ensure_sfx
        names = {(c.get("src") or "").split(":", 1)[-1]
                 for c in timeline_dict.get("clips", []) if c.get("kind") == "sfx"}
        bank = ensure_sfx(sfx_dir)
        sfx_inputs = {n: bank[n] for n in names if n in bank}

    cmd_inputs, graph, vlabel, alabel, meta = build_graph(
        src_info, timeline_dict, preset, ass_path, sfx_inputs, reframe)

    if container == "webm":
        enc, enc_args = "libvpx-vp9", ["-b:v", "0", "-crf", str(p["crf"]), "-row-mt", "1"]
        acodec = "libopus"
    else:
        enc, enc_args = pick_video_encoder(ff, prefer_hw=prefer_hw)
        enc_args = list(enc_args)
        if enc.startswith("libx264"):
            enc_args = ["-preset", p["x264"], "-crf", str(p["crf"])]
        acodec = "aac"

    cmd = [ff, "-y", "-v", "error"]
    for inp in cmd_inputs:
        cmd += ["-i", inp]
    cmd += ["-filter_complex", ";".join(graph), "-map", vlabel]
    if alabel:
        cmd += ["-map", alabel]
    else:
        cmd += ["-an"]
    cmd += ["-c:v", enc] + enc_args + [
        "-r", str(p["fps"]), "-pix_fmt", "yuv420p", "-c:a", acodec, "-b:a", "160k"]
    if container == "mp4":
        cmd += ["-movflags", "+faststart"]
    cmd += [str(out)]

    log.info("Export %s -> %s (encoder=%s, %d clips)", preset, out.name, enc,
             meta["clips"])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=86400)
    if proc.returncode != 0:
        return {"ok": False, "error": proc.stderr[-1500:], "output": str(out)}
    info = probe_summary(out)
    return {"ok": True, "output": str(out), "size_mb": info.get("size_mb"),
            "duration": info.get("duration"), "encoder": enc, **meta}


def render_short(src: str, plan: dict, out_path: str,
                 preset: str = "shorts_1080x1920",
                 prefer_hw: bool = True) -> dict:
    """Exporte un Short 9:16 : recadrage + sous-titres mot-par-mot incrustés."""
    ff = find_ffmpeg()
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    p = dict(PRESETS.get(preset, PRESETS["shorts_1080x1920"]))
    enc, enc_args = pick_video_encoder(ff, prefer_hw=prefer_hw)
    if not enc.startswith("libx264"):
        enc_args = list(enc_args)
    else:
        enc_args = ["-preset", p["x264"], "-crf", str(p["crf"])]
    start, dur = float(plan["start"]), float(plan["duration"])
    subs = plan.get("subtitles", [])
    ass_path = out.with_suffix(".subs.ass")
    if subs:
        ass_path.write_text(to_ass(subs, "mot_par_mot", p["w"], p["h"]),
                            encoding="utf-8")
    vf = (f"crop=w='min(iw,ih*{p['w']}/{p['h']})':h=ih:x='(iw-ow)/2':y=0,"
          f"scale={p['w']}:{p['h']},format=yuv420p")
    if ass_path.exists():
        from .subtitles import burn_filter
        vf += "," + burn_filter(str(ass_path))
    cmd = ([ff, "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", src,
            "-t", f"{dur:.3f}", "-vf", vf, "-c:v", enc] + enc_args +
           ["-r", str(p["fps"]), "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", str(out)])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=86400)
    if proc.returncode != 0:
        return {"ok": False, "error": proc.stderr[-1500:], "output": str(out)}
    return {"ok": True, "output": str(out), "duration": dur}


def export_batch(jobs: list[dict], progress=None) -> list[dict]:
    results = []
    for i, job in enumerate(jobs):
        if progress:
            progress(i / max(1, len(jobs)), f"Export {i + 1}/{len(jobs)}")
        if job.get("type") == "short":
            results.append(render_short(job["src"], job["plan"], job["out"],
                                        prefer_hw=job.get("prefer_hw", True)))
        else:
            payload = {k: v for k, v in job.items() if k != "type"}
            results.append(render_timeline(**payload))
    return results

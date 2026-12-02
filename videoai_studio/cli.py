"""CLI VideoAI Studio — toutes les fonctions majeures en ligne de commande.

Exemples :
  python -m videoai_studio.cli probe video.mp4
  python -m videoai_studio.cli autoedit video.mp4 --template youtube_dyn --out projet.vproj
  python -m videoai_studio.cli shorts video.mp4 --count 5 --export out_dir
  python -m videoai_studio.cli subs video.mp4 --style gaming --srt
  python -m videoai_studio.cli export projet.vproj --preset youtube_1080p
  python -m videoai_studio.cli gui
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Config, setup_logging
from .ffmpeg_tools import probe_summary
from .hw import detect
from .pipeline import Studio


def _mk_studio(cfg: Config) -> Studio:
    hw = detect()
    return Studio(cfg, hw)


def cmd_probe(args) -> int:
    info = probe_summary(args.file)
    hw = detect()
    print(json.dumps(info, indent=2, ensure_ascii=False))
    print(hw.summary())
    return 0


def cmd_analyze(args) -> int:
    cfg = Config()
    setup_logging(cfg)
    st = _mk_studio(cfg)
    an = st.analyze(args.file, do_transcribe=not args.no_transcribe,
                    model=args.model)
    out = {"info": an.info, "language": an.language,
           "n_segments": len(an.transcription["segments"]) if an.transcription else 0,
           "silences": len(an.silences), "scenes": len(an.scenes)}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(an.to_dict(), ensure_ascii=False), encoding="utf-8")
    return 0


def cmd_autoedit(args) -> int:
    from .project import Project
    cfg = Config()
    setup_logging(cfg)
    st = _mk_studio(cfg)
    st.remove_fillers = not args.keep_fillers
    an = st.analyze(args.file, do_transcribe=not args.no_transcribe, model=args.model)
    tl, stats = st.auto_edit(an, args.template)
    proj = Project(name=Path(args.file).stem)
    item, _ = st.import_media(args.file)
    proj.add_media(item)
    proj.timeline = tl
    proj.template = args.template
    proj.subtitles = an.transcription["segments"] if an.transcription else []
    proj.subtitle_style = args.style or "youtube_dyn"
    if an.transcription:
        from .transcription import segments_to_sentences
        proj.subtitles = segments_to_sentences(an.transcription)
    out = Path(args.out) if args.out else Path(args.file).with_suffix(".vproj")
    proj.save(out)
    print(json.dumps({"projet": str(out), "stats": stats}, indent=2,
                     ensure_ascii=False))
    return 0


def cmd_shorts(args) -> int:
    from . import export as export_mod
    cfg = Config()
    setup_logging(cfg)
    st = _mk_studio(cfg)
    an = st.analyze(args.file, do_transcribe=not args.no_transcribe, model=args.model)
    targets = [float(x) for x in args.durations.split(",")] if args.durations else None
    plans = st.make_shorts(an, targets=targets, count=args.count)
    outdir = Path(args.out_dir) if args.out_dir else Path("shorts")
    outdir.mkdir(parents=True, exist_ok=True)
    report = []
    for i, plan in enumerate(plans, 1):
        entry = {"n": i, "start": plan["start"], "duration": plan["duration"],
                 "score": plan["score"], "title": plan["title"]}
        if args.export:
            res = st.export_short(an, plan, str(outdir / f"short_{i}.mp4"),
                                  reframe_mode=args.reframe)
            entry["export"] = res
        report.append(entry)
    (outdir / "shorts.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def cmd_subs(args) -> int:
    from . import subtitles as subs_mod
    from .transcription import segments_to_sentences
    cfg = Config()
    setup_logging(cfg)
    st = _mk_studio(cfg)
    an = st.analyze(args.file, do_transcribe=True, model=args.model)
    sentences = segments_to_sentences(an.transcription or {"segments": []})
    base = Path(args.file).stem
    paths = subs_mod.export_files(sentences, args.out_dir or ".", base,
                                  args.style, an.info.get("width", 1920),
                                  an.info.get("height", 1080))
    print(json.dumps(paths, indent=2, ensure_ascii=False))
    return 0


def cmd_export(args) -> int:
    from .project import Project
    cfg = Config()
    setup_logging(cfg)
    proj = Project.load(args.project)
    missing = proj.missing_media()
    if missing:
        print("Médias manquants :", missing, file=sys.stderr)
        return 2
    src = proj.media[0].path
    st = _mk_studio(cfg)
    an = st.analyze(src, do_transcribe=False)
    res = st.export(an, proj.timeline, args.out, args.preset,
                    container=args.container, prefer_hw=not args.cpu,
                    subs=proj.subtitles or None, subtitle_style=proj.subtitle_style)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


def cmd_gui(_args) -> int:
    from .gui.main_window import main
    return main()


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="videoai", description="VideoAI Studio")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("probe", help="Infos média + matériel")
    p.add_argument("file")
    p.set_defaults(fn=cmd_probe)

    p = sub.add_parser("analyze", help="Analyse complète (énergie, silences, scènes, transcription)")
    p.add_argument("file")
    p.add_argument("--no-transcribe", action="store_true")
    p.add_argument("--model", default="auto")
    p.add_argument("--json-out", default=None)
    p.set_defaults(fn=cmd_analyze)

    p = sub.add_parser("autoedit", help="Montage automatique -> projet .vproj")
    p.add_argument("file")
    p.add_argument("--template", default="youtube_dyn")
    p.add_argument("--style", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--no-transcribe", action="store_true")
    p.add_argument("--keep-fillers", action="store_true")
    p.add_argument("--model", default="auto")
    p.set_defaults(fn=cmd_autoedit)

    p = sub.add_parser("shorts", help="Générer des Shorts depuis une vidéo longue")
    p.add_argument("file")
    p.add_argument("--count", type=int, default=5)
    p.add_argument("--durations", default=None, help="ex: 15,30,60")
    p.add_argument("--reframe", default="center", choices=["center", "intelligent"])
    p.add_argument("--export", action="store_true", help="Exporte aussi les MP4 9:16")
    p.add_argument("--out-dir", default=None)
    p.add_argument("--no-transcribe", action="store_true")
    p.add_argument("--model", default="auto")
    p.set_defaults(fn=cmd_shorts)

    p = sub.add_parser("subs", help="Transcription + export SRT/VTT/ASS stylés")
    p.add_argument("file")
    p.add_argument("--style", default="youtube_dyn")
    p.add_argument("--out-dir", default=None)
    p.add_argument("--model", default="auto")
    p.set_defaults(fn=cmd_subs)

    p = sub.add_parser("export", help="Exporter un projet .vproj")
    p.add_argument("project")
    p.add_argument("--out", required=True)
    p.add_argument("--preset", default="youtube_1080p")
    p.add_argument("--container", default="mp4", choices=["mp4", "mkv", "mov", "webm"])
    p.add_argument("--cpu", action="store_true", help="Forcer l'encodage CPU")
    p.set_defaults(fn=cmd_export)

    p = sub.add_parser("gui", help="Lancer l'interface graphique")
    p.set_defaults(fn=cmd_gui)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())

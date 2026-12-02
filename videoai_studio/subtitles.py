"""Sous-titres : exports SRT/VTT et rendu ASS stylé (burn-in FFmpeg).

8 styles de base, tous personnalisables. Le style « mot par mot » et la mise
en évidence de mots-clés utilisent les tags ASS (\\k, \\c) et un zoom léger.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{font},{size},{primary},{secondary},{outline_c},{back},{bold},{italic},0,0,100,100,{spacing},0,{border_style},{outline},{shadow},{align},{margin_l},{margin_r},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

STYLES: dict[str, dict[str, Any]] = {
    "youtube_dyn": dict(font="Arial Black", size=64, primary="&H00FFFFFF",
                        secondary="&H0000D7FF", outline_c="&H00000000", back="&H80000000",
                        bold=-1, italic=0, spacing=1, outline=4, shadow=2, align=2,
                        margin_v=140, karaoke=True, max_words=4, uppercase=False),
    "documentaire": dict(font="Georgia", size=48, primary="&H00FFFFFF",
                         secondary="&H00FFFFFF", outline_c="&H00101010", back="&H60000000",
                         bold=0, italic=0, spacing=0, outline=2, shadow=1, align=2,
                         margin_v=90, karaoke=False, max_words=10, uppercase=False),
    "gaming": dict(font="Impact", size=68, primary="&H0000F7FF",
                   secondary="&H00FFFFFF", outline_c="&H00000000", back="&H00000000",
                   bold=-1, italic=0, spacing=2, outline=5, shadow=3, align=2,
                   margin_v=150, karaoke=True, max_words=3, uppercase=True),
    "storytelling": dict(font="Palatino Linotype", size=54, primary="&H00F5EDE6",
                         secondary="&H00F5EDE6", outline_c="&H00402010", back="&H90000000",
                         bold=0, italic=-1, spacing=0, outline=3, shadow=2, align=2,
                         margin_v=110, karaoke=False, max_words=7, uppercase=False),
    "minimaliste": dict(font="Segoe UI", size=44, primary="&H00FFFFFF",
                        secondary="&H00FFFFFF", outline_c="&H00000000", back="&H00000000",
                        bold=0, italic=0, spacing=0, outline=0, shadow=0, align=2,
                        border_style=3, margin_v=80, karaoke=False, max_words=8,
                        uppercase=False),
    "mots_cles": dict(font="Verdana", size=58, primary="&H00FFFFFF",
                      secondary="&H0000E6FF", outline_c="&H00000000", back="&H50000000",
                      bold=-1, italic=0, spacing=1, outline=3, shadow=1, align=2,
                      margin_v=130, karaoke=False, max_words=6, uppercase=False,
                      keywords=True, keyword_color="&H0000E6FF"),
    "mot_par_mot": dict(font="Arial", size=72, primary="&H00FFFFFF",
                        secondary="&H0000F7FF", outline_c="&H00000000", back="&H00000000",
                        bold=-1, italic=0, spacing=2, outline=4, shadow=2, align=5,
                        margin_v=0, karaoke=True, word_by_word=True, max_words=1,
                        uppercase=True),
    "deux_lignes": dict(font="Arial", size=50, primary="&H00FFFFFF",
                        secondary="&H00FFFFFF", outline_c="&H00000000", back="&H80000000",
                        bold=0, italic=0, spacing=0, outline=3, shadow=1, align=2,
                        margin_v=100, karaoke=False, max_words=12, uppercase=False),
}

_KEYWORDS = {"incroyable", "attention", "secret", "important", "jamais", "toujours",
             "révolution", "gratuit", "erreur", "mieux", "pire", "record", "premier",
             "amazing", "secret", "never", "always", "best", "worst", "free", "huge",
             "record", "warning", "important"}


def style_names() -> list[str]:
    return list(STYLES.keys())


def _ts_ass(t: float) -> str:
    h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h:d}:{m:02d}:{s:05.2f}"


def _ts_srt(t: float) -> str:
    h = int(t // 3600); m = int(t % 3600 // 60); s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ts_vtt(t: float) -> str:
    return _ts_srt(t).replace(",", ".")


def _group_words(subs: list[dict], max_words: int) -> list[dict]:
    out: list[dict] = []
    for seg in subs:
        words = seg.get("words") or [{"start": seg["start"], "end": seg["end"],
                                      "word": w} for w in seg.get("text", "").split()]
        buf: list[dict] = []
        for w in words:
            buf.append(w)
            t0 = buf[0]["start"]
            if len(buf) >= max_words or w["end"] - t0 > 3.0:
                out.append({"start": t0, "end": w["end"],
                            "text": " ".join(x["word"] for x in buf),
                            "words": list(buf)})
                buf = []
        if buf:
            out.append({"start": buf[0]["start"], "end": buf[-1]["end"],
                        "text": " ".join(x["word"] for x in buf), "words": list(buf)})
    return out


def to_srt(subs: list[dict]) -> str:
    blocks = []
    for i, g in enumerate(_group_words(subs, 10), 1):
        blocks.append(f"{i}\n{_ts_srt(g['start'])} --> {_ts_srt(g['end'])}\n{g['text']}\n")
    return "\n".join(blocks)


def to_vtt(subs: list[dict]) -> str:
    blocks = ["WEBVTT", ""]
    for i, g in enumerate(_group_words(subs, 10), 1):
        blocks.append(f"{i}\n{_ts_vtt(g['start'])} --> {_ts_vtt(g['end'])}\n{g['text']}\n")
    return "\n".join(blocks)


def _escape(text: str) -> str:
    return text.replace("{", "(").replace("}", ")").replace("\n", "\\N")


def to_ass(subs: list[dict], style: str = "youtube_dyn",
           width: int = 1920, height: int = 1080,
           overrides: dict | None = None) -> str:
    st = dict(STYLES.get(style, STYLES["youtube_dyn"]))
    st.update(overrides or {})
    header = ASS_HEADER.format(
        width=width, height=height, font=st["font"], size=st["size"],
        primary=st["primary"], secondary=st.get("secondary", "&H00FFFFFF"),
        outline_c=st["outline_c"], back=st["back"], bold=st.get("bold", 0),
        italic=st.get("italic", 0), spacing=st.get("spacing", 0),
        border_style=st.get("border_style", 1), outline=st["outline"],
        shadow=st.get("shadow", 0), align=st["align"], margin_l=40, margin_r=40,
        margin_v=st["margin_v"])
    lines = [header]

    if st.get("word_by_word"):
        for seg in subs:
            for w in seg.get("words", []):
                dur = max(0.15, w["end"] - w["start"])
                scale = int(100 * (1 + min(0.25, dur * 0.1)))
                text = w["word"].upper() if st.get("uppercase") else w["word"]
                lines.append(
                    f"Dialogue: 0,{_ts_ass(w['start'])},{_ts_ass(w['end'])},Sub,,0,0,0,,"
                    f"{{\\fscx{scale}\\fscy{scale}\\fad(60,40)}}{_escape(text)}")
        return "\n".join(lines) + "\n"

    for g in _group_words(subs, int(st.get("max_words", 6))):
        text = g["text"]
        if st.get("uppercase"):
            text = text.upper()
        if st.get("karaoke") and g.get("words"):
            parts = [f"{{\\k{max(5, int((w['end'] - w['start']) * 100))}}}{_escape(w['word'])}"
                     for w in g["words"]]
            text = " ".join(parts)
        elif st.get("keywords") and g.get("words"):
            parts = []
            for w in g["words"]:
                if w["word"].strip(" .,!?;:").lower() in _KEYWORDS:
                    parts.append(f"{{\\c{st.get('keyword_color', '&H0000E6FF')}}}"
                                 f"{_escape(w['word'])}{{\\c{st['primary']}}}")
                else:
                    parts.append(_escape(w["word"]))
            text = " ".join(parts)
        else:
            text = _escape(text)
        lines.append(f"Dialogue: 0,{_ts_ass(g['start'])},{_ts_ass(g['end'])},Sub,,0,0,0,,{text}")
    return "\n".join(lines) + "\n"


def burn_filter(ass_path: str) -> str:
    p = ass_path.replace("\\", "/").replace(":", "\\:")
    return f"subtitles='{p}'"


def export_files(subs: list[dict], out_dir: str | Path, base: str,
                 style: str = "youtube_dyn", width: int = 1920,
                 height: int = 1080, overrides: dict | None = None) -> dict[str, str]:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    paths = {"srt": str(d / f"{base}.srt"), "vtt": str(d / f"{base}.vtt"),
             "ass": str(d / f"{base}.ass")}
    Path(paths["srt"]).write_text(to_srt(subs), encoding="utf-8")
    Path(paths["vtt"]).write_text(to_vtt(subs), encoding="utf-8")
    Path(paths["ass"]).write_text(to_ass(subs, style, width, height, overrides),
                                  encoding="utf-8")
    return paths

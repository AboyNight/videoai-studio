"""Assistant de montage par instruction (100 % local, sans API payante).

On écrit une commande en français (ou anglais), l'assistant la traduit en
opérations concrètes sur la timeline : « rends cette vidéo plus dynamique »,
« supprime les silences et les euh », « ajoute des sous-titres style gaming »,
« mets ce passage en valeur », « raccourcis la vidéo à 60 secondes »,
« ajoute un zoom ici », « coupe », « supprime le clip », « exporte », etc.

Interpréteur local par règles (rapide, hors ligne, prévisible) : chaque
intention est liée à un vrai moteur du logiciel.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from . import templates
from .subtitles import style_names

DURATION_RE = re.compile(r"(\d{1,4})\s*(s|sec|secondes|seconds)", re.I)


@dataclass
class AssistantResult:
    message: str
    ops: list[str] = field(default_factory=list)
    needs_analysis: bool = False
    export_after: bool = False
    ok: bool = True


STYLE_HINTS = {
    "gaming": "gaming",
    "documentaire": "documentaire",
    "docu": "documentaire",
    "minimal": "minimaliste",
    "mots cles": "mots_cles",
    "mots-clés": "mots_cles",
    "keywords": "mots_cles",
    "mot par mot": "mot_par_mot",
    "karaoke": "mot_par_mot",
    "karaoké": "mot_par_mot",
    "deux lignes": "deux_lignes",
    "storytelling": "storytelling",
    "youtube": "youtube_dyn",
    "dynamique": "youtube_dyn",
}

TEMPLATE_HINTS = {
    "gaming": "gaming",
    "documentaire": "documentaire",
    "docu": "documentaire",
    "storytelling": "storytelling",
    "podcast": "podcast",
    "scientifique": "scientifique",
    "science": "scientifique",
    "educatif": "educatif",
    "éducatif": "educatif",
    "short": "shorts_viral",
    "shorts": "shorts_viral",
    "viral": "shorts_viral",
}


class Assistant:
    """Traduit une instruction texte en modifications réelles du projet."""

    def __init__(self, cfg_root, has_media: bool = False):
        self.cfg_root = cfg_root
        self.has_media = has_media

    @staticmethod
    def _style_in(text: str) -> str | None:
        low = text.lower()
        for hint, style in STYLE_HINTS.items():
            if hint in low and style in style_names():
                return style
        return None

    def _template_in(self, text: str) -> str | None:
        low = text.lower()
        for hint, name in TEMPLATE_HINTS.items():
            if hint in low and name in templates.load_all(self.cfg_root):
                return name
        return None

    @staticmethod
    def _duration_in(text: str) -> float | None:
        m = DURATION_RE.search(text)
        return float(m.group(1)) if m else None

    def execute(self, text: str, context: dict[str, Any]) -> AssistantResult:
        """context : {project, analysis, selected_clip, playhead}."""
        low = text.lower().strip()
        if not low:
            return AssistantResult(
                "Écris une instruction (ex. « rends cette vidéo plus dynamique »).",
                ok=False)
        if not self.has_media:
            return AssistantResult(
                "Importe d'abord une vidéo, puis redonne ton instruction.", ok=False)

        ops: list[str] = []
        needs_analysis = False
        export_after = False
        replies: list[str] = []

        analysis = context.get("analysis")

        wants_auto = re.search(r"(montage|monte|remonte|refais)", low)
        wants_dynamic = re.search(r"(dynamique|rythme|plus rapide|energie|énergie)", low)
        wants_calme = re.search(r"(calme|lent|documentaire|posé)", low)
        wants_silences = re.search(r"(silence|hésitation|hesitation|blanc|euh)", low)
        if wants_auto or wants_dynamic or wants_calme or wants_silences:
            if analysis is None:
                needs_analysis = True
                replies.append("Je vais analyser la vidéo (transcription IA + énergie + "
                               "scènes) puis remonter la timeline.")
            else:
                replies.append("Montage automatique appliqué (silences et hésitations "
                               "supprimés, rythme adapté).")
            tpl = "documentaire" if wants_calme else \
                (self._template_in(low) or "youtube_dyn")
            if wants_dynamic and tpl == "youtube_dyn":
                base = templates.get(self.cfg_root, tpl)
                tpl = dict(base)
                tpl["pacing"] = dict(tpl.get("pacing", {}), strength=0.95)
            ops.append(f"automontage:{tpl}")

        if ("sous" in low and "titr" in low) or "subtitle" in low or "captions" in low:
            style = self._style_in(low) or "youtube_dyn"
            ops.append(f"subtitles:{style}")
            if analysis is None:
                needs_analysis = True
            replies.append(f"Sous-titres IA avec le style « {style} ».")

        if re.search(r"(mets?|mettre).*(valeur|avant|évidence|evidence)", low):
            if context.get("selected_clip") is not None or \
                    context.get("playhead") is not None:
                ops.append("highlight")
                replies.append("Passage mis en valeur : zoom progressif + texte à l'écran.")
            else:
                replies.append("Sélectionne un clip sur la timeline (ou place le curseur) "
                               "puis redemande.")

        if "zoom" in low and "highlight" not in "".join(ops):
            ops.append("zoom")
            replies.append("Zoom punch-in ajouté sur le clip sélectionné (ou sous le curseur).")

        if re.search(r"(coupe|couper|split)", low):
            ops.append("split")
            replies.append("Coupe effectuée au curseur.")
        if re.search(r"(supprim|enlev|delete)", low) and "silence" not in low:
            ops.append("delete")
            replies.append("Clip sélectionné supprimé.")

        target = self._duration_in(low)
        if re.search(r"(raccourci|version courte|teaser|duree|durée)", low) and target:
            if analysis is None:
                needs_analysis = True
                replies.append(f"Je prépare une version de {target:.0f} s (analyse requise).")
            else:
                ops.append(f"shorten:{target}")
                replies.append(f"Version resserrée à ~{target:.0f} s : les passages les "
                               "plus faibles en énergie sont retirés.")

        if re.search(r"shorts?\b|tiktok|reels?", low):
            ops.append("shorts")
            needs_analysis = needs_analysis or analysis is None
            replies.append("Je génère des Shorts 9:16 à partir des meilleurs passages.")

        if re.search(r"export|rendu|finalis|publier", low):
            export_after = True
            replies.append("Export lancé à la fin des opérations.")

        if not ops and not replies:
            replies.append(
                "Je n'ai pas reconnu l'instruction. Exemples : « rends cette vidéo plus "
                "dynamique », « supprime les silences et les euh », « ajoute des "
                "sous-titres style gaming », « mets ce passage en valeur », « raccourcis "
                "la vidéo à 60 secondes », « génère des shorts », « exporte en 1080p ».")
            return AssistantResult("\n".join(replies), ok=False)

        return AssistantResult("\n".join(replies), ops=ops,
                               needs_analysis=needs_analysis, export_after=export_after)

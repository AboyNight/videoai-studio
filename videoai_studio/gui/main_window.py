"""Fenêtre principale de VideoAI Studio (PySide6).

Tout le traitement IA lourd tourne en arrière-plan (threads) : l'interface
reste réactive. Fonctions câblées réellement : import, analyse + montage
automatique, shorts, sous-titres, export, sauvegarde/ouverture de projet,
autosave, undo/redo, coupe, suppression, export SRT/VTT/ASS, et l'assistant
IA local : on écrit une instruction (ex. « rends cette vidéo plus dynamique »)
et il applique les modifications à la timeline.
"""
from __future__ import annotations

import ast
import logging
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QMessageBox, QProgressBar,
                               QPushButton, QSplitter, QStatusBar, QTextEdit,
                               QVBoxLayout, QWidget)

from ..assistant import Assistant
from ..config import Config, setup_logging
from ..ffmpeg_tools import probe_summary
from ..hw import detect
from ..pipeline import Studio
from ..project import Project
from ..subtitles import export_files, style_names
from ..templates import ensure_defaults
from ..timeline import Clip, Effect, Timeline, _uid
from .timeline_widget import TimelinePanel, TimelineWidget

log = logging.getLogger(__name__)


class Worker(QThread):
    progressed = Signal(float, str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def run(self) -> None:
        try:
            res = self.fn(*self.args, progress=lambda p, m: self.progressed.emit(p, m),
                          **self.kwargs)
            self.finished_ok.emit(res)
        except Exception as exc:
            log.exception("Échec du worker")
            self.failed.emit(f"{exc}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VideoAI Studio — montage vidéo IA local")
        self.resize(1500, 900)
        self.cfg = Config()
        setup_logging(self.cfg)
        self.cfg.ensure_dirs()
        self.templates = ensure_defaults(self.cfg.root)
        self.hw = detect()
        self.studio = Studio(self.cfg, self.hw,
                             progress=lambda p, m: self.set_progress(p, m))
        self.project = Project(name="Nouveau projet")
        self.analysis = None          # dernière analyse IA (réutilisée par l'assistant)
        self._pending_ops: list[str] | None = None
        self._pending_export_after = False
        self.undo_stack: list[dict] = []
        self.redo_stack: list[dict] = []
        self._worker: Worker | None = None

        self._build_ui()
        self._build_menu()
        self.installEventFilter(self)
        self._autosave = QTimer(self)
        self._autosave.setInterval(self.cfg.load().get("autosave_sec", 45) * 1000)
        self._autosave.timeout.connect(self._do_autosave)
        self._autosave.start()
        self.statusBar().showMessage(self.hw.summary())

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(QLabel("Bibliothèque de médias"))
        btn_import = QPushButton("Importer une vidéo...")
        btn_import.clicked.connect(self.import_media)
        lv.addWidget(btn_import)
        self.media_list = QListWidget()
        self.media_list.currentRowChanged.connect(self._media_selected)
        lv.addWidget(self.media_list)
        btn_auto = QPushButton("Montage automatique")
        btn_auto.clicked.connect(self.run_autoedit)
        lv.addWidget(btn_auto)
        self.tpl_box = QComboBox()
        for name, tpl in self.templates.items():
            self.tpl_box.addItem(tpl.get("label", name), name)
        lv.addWidget(self.tpl_box)
        btn_shorts = QPushButton("Générer des Shorts 9:16")
        btn_shorts.clicked.connect(self.run_shorts)
        lv.addWidget(btn_shorts)
        btn_subs = QPushButton("Sous-titres IA (transcrire)")
        btn_subs.clicked.connect(self.run_subs)
        lv.addWidget(btn_subs)
        self.style_box = QComboBox()
        self.style_box.addItems(style_names())
        lv.addWidget(self.style_box)
        btn_export_subs = QPushButton("Exporter SRT / VTT / ASS")
        btn_export_subs.clicked.connect(self.export_subtitle_files)
        lv.addWidget(btn_export_subs)

        lv.addWidget(QLabel("Assistant IA — instructions en texte"))
        self.assistant_input = QLineEdit()
        self.assistant_input.setPlaceholderText(
            "Ex. : rends cette vidéo plus dynamique, ajoute des sous-titres style gaming")
        self.assistant_input.returnPressed.connect(self._assistant_submit)
        lv.addWidget(self.assistant_input)
        self.assistant_log = QTextEdit()
        self.assistant_log.setReadOnly(True)
        self.assistant_log.setMaximumHeight(140)
        self.assistant_log.setPlaceholderText(
            "L'assistant répond ici et modifie directement la timeline.")
        lv.addWidget(self.assistant_log)
        split.addWidget(left)

        center = QWidget()
        cv = QVBoxLayout(center)
        self.player = QMediaPlayer()
        self.audio_out = QAudioOutput()
        self.player.setAudioOutput(self.audio_out)
        self.video = QVideoWidget()
        self.player.setVideoOutput(self.video)
        cv.addWidget(self.video, 1)
        pbar = QHBoxLayout()
        self.btn_play = QPushButton("▶ Lecture (Espace)")
        self.btn_play.clicked.connect(self.toggle_play)
        pbar.addWidget(self.btn_play)
        self.lbl_pos = QLabel("00:00")
        pbar.addWidget(self.lbl_pos)
        cv.addLayout(pbar)
        self.player.errorOccurred.connect(self._player_error)
        self.player.positionChanged.connect(self._on_position)
        split.addWidget(center)

        right = QWidget()
        rv = QVBoxLayout(right)
        self.twidget = TimelineWidget()
        self.panel = TimelinePanel(self.twidget)
        self.twidget.set_timeline(self.project.timeline)
        self.twidget.playhead_moved.connect(self._seek)
        self.twidget.timeline_edited.connect(self._on_edited)
        rv.addWidget(self.panel)

        export_bar = QHBoxLayout()
        self.preset_box = QComboBox()
        from ..export import PRESETS
        self.preset_box.addItems(list(PRESETS.keys()))
        export_bar.addWidget(QLabel("Export"))
        export_bar.addWidget(self.preset_box)
        b = QPushButton("Exporter la vidéo")
        b.clicked.connect(self.run_export)
        export_bar.addWidget(b)
        b2 = QPushButton("Annuler (undo)")
        b2.clicked.connect(self.undo)
        export_bar.addWidget(b2)
        b3 = QPushButton("Rétablir (redo)")
        b3.clicked.connect(self.redo)
        export_bar.addWidget(b3)
        b4 = QPushButton("Coupe au curseur")
        b4.clicked.connect(lambda: self.twidget.split_at_playhead())
        export_bar.addWidget(b4)
        b5 = QPushButton("Supprimer le clip")
        b5.clicked.connect(self.twidget.delete_selected)
        export_bar.addWidget(b5)
        rv.addLayout(export_bar)
        split.addWidget(right)
        split.setSizes([280, 640, 580])

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        root.addWidget(self.progress)
        self.setCentralWidget(central)

    def _build_menu(self) -> None:
        m = self.menuBar().addMenu("&Projet")
        act_new = QAction("Nouveau projet", self)
        act_new.triggered.connect(self.new_project)
        m.addAction(act_new)
        act_open = QAction("Ouvrir un projet...", self)
        act_open.setShortcut(QKeySequence.Open)
        act_open.triggered.connect(self.open_project)
        m.addAction(act_open)
        act_save = QAction("Sauvegarder", self)
        act_save.setShortcut(QKeySequence.Save)
        act_save.triggered.connect(self.save_project)
        m.addAction(act_save)
        m.addSeparator()
        act_quit = QAction("Quitter", self)
        act_quit.triggered.connect(self.close)
        m.addAction(act_quit)

        m2 = self.menuBar().addMenu("&Aide")
        about = QAction("À propos / matériel", self)
        about.triggered.connect(lambda: QMessageBox.information(
            self, "Matériel détecté", self.hw.summary()))
        m2.addAction(about)

    # ------------------------------------------------------------ actions
    def import_media(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Importer un média", "",
            "Vidéos (*.mp4 *.mov *.mkv *.webm *.avi *.ts);;Tous (*.*)")
        if not path:
            return
        self.set_progress(0.01, "Analyse du média...")
        self._start(self.studio.import_media, path, on_done=self._media_imported)

    def _media_imported(self, result) -> None:
        item, proxy = result
        self.project.add_media(item)
        info = probe_summary(item.path)
        if info.get("fps"):
            self.project.timeline.fps = info["fps"]
        QListWidgetItem(Path(item.path).name, self.media_list)
        self.media_list.item(self.media_list.count() - 1).setData(Qt.UserRole, item.path)
        self.set_progress(1.0, f"Importé : {Path(item.path).name}"
                          + (" (proxy créé)" if proxy else ""))
        self.media_list.setCurrentRow(self.media_list.count() - 1)

    def _media_selected(self, row: int) -> None:
        if row < 0 or row >= len(self.project.media):
            return
        item = self.project.media[row]
        if Path(item.path).exists():
            self.player.setSource(item.path)
            tl = Timeline()
            tl.fps = self.project.timeline.fps
            tl.add(Clip(id=_uid(), track_id="v1", src=item.path, start=0.0,
                        src_in=0.0, src_out=item.duration,
                        label=Path(item.path).name))
            self.twidget.set_timeline(tl)

    def run_autoedit(self) -> None:
        if not self.project.media:
            QMessageBox.warning(self, "Montage auto", "Importez d'abord une vidéo.")
            return
        src = self.project.media[0].path
        tpl_name = self.tpl_box.currentData()
        self.set_progress(0.02, "Analyse + montage automatique (IA)...")
        self._start(self._autoedit_job, src, tpl_name, on_done=self._autoedit_done)

    def _autoedit_job(self, src, tpl_name, progress=None):
        an = self.studio.analyze(src)
        tl, stats = self.studio.auto_edit(an, tpl_name)
        return an, tl, stats

    def _autoedit_done(self, result) -> None:
        an, tl, stats = result
        self.analysis = an
        vclips = tl.clips_on("v1")
        if not vclips:
            self.set_progress(0.0, "Montage auto : rien à monter")
            QMessageBox.warning(
                self, "Montage auto",
                "Aucune parole n'a été détectée dans cette vidéo : le montage "
                "automatique n'a rien à couper.\n\nVérifiez que la piste audio "
                "n'est pas muette, ou ajustez le seuil de silence dans les "
                "réglages. La timeline actuelle est conservée.")
            return
        self._push_undo()
        self.project.timeline = tl
        self.project.template = self.tpl_box.currentData()
        self.project.subtitles = an.sentences
        self.project.subtitle_style = self.style_box.currentText()
        self.twidget.set_timeline(tl)
        self.set_progress(1.0, "Montage auto terminé — "
                          f"{stats['kept']} plans, {stats['removed_s']} s retirées, "
                          f"{stats['zooms']} zooms, {stats['sfx']} effets sonores")

    def run_shorts(self) -> None:
        if not self.project.media:
            QMessageBox.warning(self, "Shorts", "Importez d'abord une vidéo.")
            return
        out_dir = QFileDialog.getExistingDirectory(self, "Dossier des Shorts")
        if not out_dir:
            return
        src = self.project.media[0].path
        self.set_progress(0.02, "Analyse + sélection des meilleurs passages...")
        self._start(self._shorts_job, src, out_dir, on_done=self._shorts_done)

    def _shorts_job(self, src, out_dir, progress=None):
        an = self.analysis or self.studio.analyze(src)
        plans = self.studio.make_shorts(an, count=5)
        results = []
        for i, plan in enumerate(plans, 1):
            progress(i / max(1, len(plans)), f"Export Short {i}/{len(plans)}")
            results.append(self.studio.export_short(
                an, plan, str(Path(out_dir) / f"short_{i}.mp4")))
        return an, plans, results, out_dir

    def _shorts_done(self, result) -> None:
        an, plans, results, out_dir = result
        self.analysis = an
        ok = sum(1 for r in results if r.get("ok"))
        QMessageBox.information(
            self, "Shorts",
            f"{len(plans)} Shorts proposés, {ok} exportés dans {out_dir}.\n"
            + "\n".join(f"- {p['title'][:50]} (score {p['score']})" for p in plans[:5]))

    def run_subs(self) -> None:
        if not self.project.media:
            QMessageBox.warning(self, "Sous-titres", "Importez d'abord une vidéo.")
            return
        self.set_progress(0.05, "Transcription IA en cours...")
        src = self.project.media[0].path
        self._start(self.studio.analyze, src, on_done=self._subs_done)

    def _subs_done(self, an) -> None:
        self.analysis = an
        self.project.subtitles = an.sentences or []
        self.project.subtitle_style = self.style_box.currentText()
        self.set_progress(1.0, f"Transcription : {len(self.project.subtitles)} phrases "
                          f"(langue {an.language}) — choisissez un style puis exportez")

    def export_subtitle_files(self) -> None:
        if not self.project.subtitles:
            QMessageBox.warning(self, "Sous-titres", "Lancez d'abord la transcription IA.")
            return
        out_dir = QFileDialog.getExistingDirectory(self, "Dossier des sous-titres")
        if not out_dir:
            return
        base = self.project.name.replace(" ", "_")
        paths = export_files(self.project.subtitles, out_dir, base,
                             self.style_box.currentText(),
                             self.project.timeline.width, self.project.timeline.height)
        QMessageBox.information(self, "Sous-titres",
                                "Exports écrits :\n" + "\n".join(paths.values()))

    def run_export(self) -> None:
        if not self.project.media or not self.project.timeline.clips:
            QMessageBox.warning(self, "Export", "Timeline vide.")
            return
        out, _ = QFileDialog.getSaveFileName(self, "Fichier de sortie", "export.mp4",
                                             "Vidéo (*.mp4 *.mkv *.mov *.webm)")
        if not out:
            return
        preset = self.preset_box.currentText()
        src = self.project.media[0].path
        self.set_progress(0.01, "Export vidéo...")
        self._start(self._export_job, src, out, preset, on_done=self._export_done)

    def _export_job(self, src, out, preset, progress=None):
        from ..export import render_timeline
        info = probe_summary(src)
        subs = remap_subs(self.project.subtitles, self.project.timeline)
        return render_timeline(info, self.project.timeline.to_dict(), out,
                               preset=preset, subs=subs or None,
                               subtitle_style=self.project.subtitle_style,
                               sfx_dir=str(self.cfg.path("assets", "sfx")))

    def _export_done(self, res) -> None:
        if res.get("ok"):
            self.set_progress(1.0, f"Export réussi : {res['output']}")
            QMessageBox.information(self, "Export", f"Fichier écrit :\n{res['output']}")
        else:
            self.set_progress(0.0, "Export échoué")
            QMessageBox.critical(self, "Export", res.get("error", "erreur inconnue"))

    # -------------------------------------------------- assistant IA local
    def _assistant_submit(self) -> None:
        text = self.assistant_input.text().strip()
        if not text:
            return
        if not self.project.media:
            self._assistant_reply(text, "Importez d'abord une vidéo, puis redonnez "
                                        "votre instruction.")
            return
        self.assistant_log.append(f"<b style='color:#7ec8ff'>Vous :</b> {text}")
        self.assistant_input.clear()
        asst = Assistant(self.cfg.root, has_media=bool(self.project.media))
        result = asst.execute(text, {
            "project": self.project,
            "analysis": self.analysis,
            "selected_clip": self.twidget.selected(),
            "playhead": self.twidget.playhead,
        })
        self._assistant_reply(text, result.message)
        if not result.ok:
            return
        if result.needs_analysis and self.analysis is None:
            self._pending_ops = result.ops
            self._pending_export_after = result.export_after
            self.set_progress(0.02, "Assistant IA : analyse de la vidéo (transcription, "
                                    "énergie, scènes)...")
            self._start(self.studio.analyze, self.project.media[0].path,
                        on_done=self._assistant_analysis_done)
            return
        self._apply_assistant_ops(result.ops, result.export_after)

    def _assistant_analysis_done(self, an) -> None:
        self.analysis = an
        self.project.subtitles = an.sentences or self.project.subtitles
        ops, export_after = self._pending_ops, self._pending_export_after
        self._pending_ops, self._pending_export_after = None, False
        self.set_progress(1.0, "Analyse terminée — application des modifications "
                          "demandées à l'assistant...")
        if ops:
            self._apply_assistant_ops(ops, export_after)

    def _assistant_reply(self, cmd: str, msg: str) -> None:
        self.assistant_log.append(f"<b style='color:#8fd18f'>Assistant :</b> "
                                  f"{msg.replace(chr(10), '<br>')}")
        sb = self.assistant_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _apply_assistant_ops(self, ops: list[str], export_after: bool) -> None:
        src = self.project.media[0].path if self.project.media else None
        for op in ops:
            name, _, spec = op.partition(":")
            if name == "automontage":
                tpl = ast.literal_eval(spec) if spec.startswith("{") else spec
                self.set_progress(0.02, "Assistant IA : montage automatique...")
                self._start(self._autoedit_job, src, tpl, on_done=self._autoedit_done)
            elif name == "subtitles":
                idx = self.style_box.findText(spec)
                if idx >= 0:
                    self.style_box.setCurrentIndex(idx)
                if self.analysis is not None and self.analysis.sentences:
                    self.project.subtitles = self.analysis.sentences
                    self.project.subtitle_style = spec
                    self.set_progress(1.0, f"Sous-titres prêts (style {spec}) — "
                                      "exportez en SRT/VTT/ASS ou exportez la vidéo "
                                      "(sous-titres incrustés).")
                else:
                    self.set_progress(0.05, "Assistant IA : transcription IA...")
                    self._start(self.studio.analyze, src, on_done=self._subs_done)
            elif name in ("highlight", "zoom"):
                self._assistant_zoom(only_highlight=(name == "highlight"))
            elif name == "split":
                n = self.twidget.split_at_playhead()
                if n:
                    self._push_undo()
                self._assistant_reply("", f"{n} coupe(s) effectuée(s) au curseur.")
            elif name == "delete":
                if self.twidget.delete_selected():
                    self._push_undo()
            elif name == "shorten":
                target = float(spec)
                self.set_progress(0.02, f"Assistant IA : version resserrée à "
                                  f"~{target:.0f} s...")
                self._start(self._shorten_job, src, target,
                            self.tpl_box.currentData(), on_done=self._autoedit_done)
            elif name == "shorts":
                self.run_shorts()
        if export_after and self.project.timeline.clips:
            self.run_export()

    def _assistant_zoom(self, only_highlight: bool) -> None:
        tl = self.project.timeline
        clip = self.twidget.selected()
        if clip is None:
            t = self.twidget.playhead
            clip = next((c for c in tl.clips_on("v1")
                         if c.start <= t < c.end), None)
        if clip is None:
            self._assistant_reply("", "Sélectionnez un clip sur la timeline (ou "
                                  "placez le curseur dessus) puis redemandez.")
            return
        self._push_undo()
        clip.effects.append(Effect("zoom", {"amount": 0.18, "dur": 0.9, "dir": "in"}))
        if only_highlight:
            tl.add(Clip(id=_uid(), track_id="t1", src="text:Passage clé",
                        start=clip.start + 0.1, src_in=0.0,
                        src_out=min(1.8, clip.duration), kind="text",
                        label="Passage clé"))
            tl.add(Clip(id=_uid(), track_id="a2", src="sfx:whoosh",
                        start=max(0.0, clip.start), src_in=0.0, src_out=0.5,
                        kind="sfx", label="whoosh"))
        self.twidget.update()
        self.set_progress(1.0, "Effet appliqué au clip sélectionné.")

    def _shorten_job(self, src, target, tpl_name, progress=None):
        from .. import autoedit as autoedit_mod
        from ..audio_analysis import speech_regions
        an = self.analysis or self.studio.analyze(src)
        sregions = speech_regions(*an.energy) if len(an.energy[0]) else []
        chunks = autoedit_mod.speech_chunks(an.transcription, sregions,
                                            an.info.get("duration", 0.0))
        ranges = autoedit_mod.keep_ranges(
            chunks, an.info.get("duration", 0.0),
            remove_fillers=self.studio.remove_fillers,
            fillers=self.studio.fillers,
            pacing_strength=0.6, energy_fn=an.energy_fn())
        keep = autoedit_mod.shorten_ranges(ranges, an.energy_fn(), target)
        tl, stats = self.studio.auto_edit(an, tpl_name, ranges=keep)
        stats["target"] = target
        return an, tl, stats

    # ---------------------------------------------------------- projet
    def new_project(self) -> None:
        self.project = Project(name="Nouveau projet")
        self.media_list.clear()
        self.twidget.set_timeline(self.project.timeline)

    def open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Ouvrir un projet", "",
                                              "Projet (*.vproj)")
        if not path:
            return
        self.project = Project.load(path)
        self.media_list.clear()
        for m in self.project.media:
            it = QListWidgetItem(Path(m.path).name, self.media_list)
            it.setData(Qt.UserRole, m.path)
        self.twidget.set_timeline(self.project.timeline)
        missing = self.project.missing_media()
        if missing:
            QMessageBox.warning(self, "Projet",
                                "Médias introuvables :\n" + "\n".join(missing))
        if getattr(self.project, "recovered_from_autosave", False):
            QMessageBox.warning(self, "Récupération",
                                "Un autosave plus récent que la dernière sauvegarde "
                                "manuelle a été restauré.")

    def save_project(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Sauvegarder le projet",
                                              self.project.name + ".vproj",
                                              "Projet (*.vproj)")
        if not path:
            return
        p = self.project.save(path)
        self.set_progress(1.0, f"Projet sauvegardé : {p}")

    def _do_autosave(self) -> None:
        if self.project.path:
            self.project.autosave()

    def _on_edited(self) -> None:
        self._push_undo()

    def _push_undo(self) -> None:
        self.undo_stack.append(self.project.timeline.snapshot())
        self.redo_stack.clear()

    def undo(self) -> None:
        if not self.undo_stack:
            return
        self.redo_stack.append(self.project.timeline.snapshot())
        self.project.timeline = Timeline.from_dict(self.undo_stack.pop())
        self.twidget.set_timeline(self.project.timeline)

    def redo(self) -> None:
        if not self.redo_stack:
            return
        self.undo_stack.append(self.project.timeline.snapshot())
        self.project.timeline = Timeline.from_dict(self.redo_stack.pop())
        self.twidget.set_timeline(self.project.timeline)

    # ------------------------------------------------------------- divers
    def toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _seek(self, t: float) -> None:
        self.player.setPosition(int(t * 1000))

    def _on_position(self, ms: int) -> None:
        t = ms / 1000.0
        self.lbl_pos.setText(f"{int(t // 60):02d}:{int(t % 60):02d}")
        if self.twidget.timeline:
            self.twidget.playhead = t
            self.twidget.update()

    def _player_error(self, err, err_str: str) -> None:
        native = self.player.errorString() or err_str
        QMessageBox.warning(
            self, "Lecture vidéo",
            "Le lecteur intégré n'a pas pu lire ce fichier.\n\n"
            f"Détail : {native or 'format non supporté'}\n\n"
            "Solutions possibles :\n"
            "— HEVC/H.265 : installez \u00ab HEVC Video Extensions \u00bb depuis le "
            "Microsoft Store (ou utilisez du H.264) ;\n"
            "— la timeline reste utilisable : le montage et l'export FFmpeg "
            "fonctionnent même si l'aperçu Windows échoue.")

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.KeyPress:
            fw = self.focusWidget()
            typing = isinstance(fw, (QLineEdit, QTextEdit))
            k = event.key()
            if k == Qt.Key_Space and not typing:
                self.toggle_play()
                return True
            if not typing:
                if k == Qt.Key_S:
                    n = self.twidget.split_at_playhead()
                    if n:
                        self._push_undo()
                    return True
                if k == Qt.Key_Delete:
                    if self.twidget.delete_selected():
                        self._push_undo()
                    return True
                if event.modifiers() & Qt.ControlModifier:
                    if k == Qt.Key_Z:
                        self.undo()
                        return True
                    if k == Qt.Key_Y:
                        self.redo()
                        return True
        return super().eventFilter(obj, event)

    def set_progress(self, p: float, msg: str) -> None:
        self.progress.setValue(int(p * 100))
        self.statusBar().showMessage(msg)

    def _start(self, fn, *args, on_done=None) -> None:
        if self._worker and self._worker.isRunning():
            QMessageBox.warning(self, "Occupé", "Un traitement est déjà en cours.")
            return
        self._worker = Worker(fn, *args)
        self._worker.progressed.connect(self.set_progress)
        self._worker.failed.connect(self._worker_failed)
        if on_done:
            self._worker.finished_ok.connect(on_done)
        self._worker.start()

    def _worker_failed(self, e: str) -> None:
        self.set_progress(0.0, "Échec")
        QMessageBox.critical(self, "Erreur", e)

    def closeEvent(self, event) -> None:
        self.studio.shutdown()
        super().closeEvent(event)


def remap_subs(subs: list[dict], tl: Timeline) -> list[dict]:
    """Remappe des sous-titres en temps source vers le temps timeline."""
    vclips = sorted(tl.clips_on("v1"), key=lambda c: c.start)
    out: list[dict] = []
    for s in subs:
        for c in vclips:
            a = max(c.src_in, s["start"])
            b = min(c.src_out, s["end"])
            if b - a > 0.05:
                off = c.start - c.src_in
                words = [dict(w, start=w["start"] + off, end=w["end"] + off)
                         for w in s.get("words", [])
                         if c.src_in <= w["start"] < c.src_out]
                out.append({"start": a + off, "end": b + off,
                            "text": s.get("text", ""), "words": words})
    return out


def main() -> int:
    import sys
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    app.setApplicationName("VideoAI Studio")
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

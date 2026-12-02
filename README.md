# VideoAI Studio

Studio de montage vidéo assisté par IA — **local, gratuit, sans abonnement, sans limite artificielle**.

Importez une vidéo brute, choisissez un template, cliquez sur **Montage automatique** : le logiciel
analyse le contenu (transcription IA, énergie vocale, silences, scènes) et construit un premier
montage professionnel que vous modifiez ensuite sur une timeline multipiste complète.

## Ce que le logiciel fait réellement (v0.1)

| Fonction | État | Détail |
|---|---|---|
| Montage automatique | ✅ testé | Suppression des silences (alignée sur les frontières de mots), suppression des hésitations (« euh », « hmm »…), rythme adapté à l'énergie locale |
| Zooms / punch-in | ✅ testé | Zoom progressif sur les passages dynamiques |
| Transitions | ✅ testé | Fondus aux coupes de scènes, flash |
| Effets sonores | ✅ testé | Whoosh, impact, pop, riser **synthétisés localement** (100 % libres de droits), synchronisés et mixés à l'export |
| Sous-titres IA | ✅ testé | faster-whisper local (CPU int8), détection de langue, timestamps par mot |
| 8 styles de sous-titres | ✅ testé | YouTube dynamique, documentaire, gaming, storytelling, minimaliste, mots-clés colorés, mot par mot, deux lignes — export **SRT / VTT / ASS** + incrustation à l'export |
| Shorts automatiques | ✅ testé | Sélection des meilleurs passages par **qualité narrative** (hooks, questions, chiffres, cohérence), export 9:16 avec sous-titres mot-par-mot |
| Recadrage intelligent | ✅ testé | Détection de visages (OpenCV, léger), trajectoire de crop lissée, fallback saillance/centre |
| Export vidéo | ✅ testé | MP4/MKV/MOV/WebM, 480p → 4K, 24/30/50/60 fps, presets YouTube, encodeur GPU AMD AMF / NVENC / QSV automatique sinon CPU x264 |
| Timeline multipiste | ✅ | Pistes vidéo/texte/audio, zoom, déplacement, trim par les bords, coupe, undo/redo |
| Projets `.vproj` | ✅ testé | JSON documenté, sauvegarde auto, récupération après crash |
| Templates | ✅ | 8 templates modifiables (JSON) |
| Mode « PC faible » | ✅ | Détection matérielle automatique, modèle whisper plus léger, proxies |
| Interface graphique | ✅ | PySide6 : bibliothèque, lecteur, timeline, IA en arrière-plan |

## Limites connues (honnêtes)

- La **transcription** nécessite un premier téléchargement du modèle (~75 Mo pour `base`,
  ~460 Mo pour `small`). Tout le reste fonctionne 100 % hors ligne.
- La détection de visages utilise des cascades Haar (léger) : bon pour un visage principal ;
  un détecteur de personnes plus précis est prévu en plugin.
- Montage par instruction en langage naturel et génération d'illustrations par modèle local :
  pas encore branchés (emplacements prévus : `plugins/`, `ai/`).
- Un export 1080p complet prend du temps réel sur un PC modeste — limite matérielle, pas artificielle.

## Installation rapide (Windows 11)

Voir [docs/INSTALL.md](docs/INSTALL.md) — résumé :

```bat
1. Copier le dossier du projet où vous voulez (ex. E:\VideoAI_Studio)
2. Double-cliquer scripts\install_windows.bat   (une seule fois)
3. Double-cliquer scripts\run_studio.bat        (à chaque utilisation)
4. (Optionnel) clic droit sur scripts\install_shortcut.ps1 -> Exécuter avec PowerShell
```

## Utilisation (CLI)

```bat
python -m videoai_studio.cli autoedit ma_video.mp4 --template youtube_dyn
python -m videoai_studio.cli shorts ma_video.mp4 --count 5 --export
python -m videoai_studio.cli gui
```

## Documentation

- [Installation](docs/INSTALL.md) · [Guide d'utilisation](docs/UTILISATION.md)
- [Format de projet](docs/FORMAT_PROJET.md) · [Licences](docs/LICENCES.md)

## Tests

```bat
python -m pytest tests/ -q
```

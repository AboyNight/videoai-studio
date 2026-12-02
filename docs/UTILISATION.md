# Guide d'utilisation

## L'interface
- **Gauche** : bibliothèque + actions IA (montage auto, shorts, sous-titres).
- **Centre** : lecteur vidéo.
- **Droite** : timeline multipiste + export.
- Tous les traitements IA tournent en arrière-plan ; l'interface reste fluide.

## Workflow YouTube long format
1. **Importer une vidéo...**
2. Choisir un **template** (ex. « YouTube dynamique »).
3. **Montage automatique** : silences retirés (frontières de mots respectées), hésitations
   supprimées, zooms sur les passages dynamiques, transitions aux changements de scène,
   effets sonores, titre.
4. Ajuster : glisser pour déplacer, tirer les bords pour trim, Alt+clic = curseur,
   « Coupe au curseur », « Supprimer le clip », undo/redo.
5. **Sous-titres IA** → style → « Exporter SRT / VTT / ASS ».
6. **Exporter la vidéo** (preset 480p → 4K, encodeur GPU auto).

## Shorts automatiques
1. Importer une vidéo longue.
2. **Générer des Shorts 9:16** → dossier de sortie.
3. Sélection par qualité narrative (hooks, questions, chiffres, phrases complètes) ;
   export 9:16 avec sous-titres mot-par-mot + rapport `shorts.json`.
   Durées personnalisables en CLI : `--durations 15,30,60`.

## Ligne de commande
```bat
python -m videoai_studio.cli probe ma_video.mp4
python -m videoai_studio.cli analyze ma_video.mp4 --json-out analyse.json
python -m videoai_studio.cli autoedit ma_video.mp4 --template gaming --out projet.vproj
python -m videoai_studio.cli shorts ma_video.mp4 --count 5 --export --reframe intelligent
python -m videoai_studio.cli subs ma_video.mp4 --style mots_cles
python -m videoai_studio.cli export projet.vproj --out final.mp4 --preset youtube_1080p
```

## Templates
`E:\VideoAI_Studio\templates\*.json` : rythme, zooms, SFX, transitions, style de
sous-titres, preset d'export. Modifiables directement.

## Projets
- Format `.vproj` (JSON) — voir `docs/FORMAT_PROJET.md`.
- Autosave 45 s + récupération après crash.
- Fichiers originaux **jamais modifiés** (non destructif).

## Raccourcis timeline
| Action | Raccourci |
|---|---|
| Zoom | Ctrl + molette |
| Curseur de lecture | Alt + clic / double-clic |
| Trim | tirer le bord du clip |

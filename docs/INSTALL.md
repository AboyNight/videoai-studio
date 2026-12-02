# Installation — Windows 11

## Prérequis

- Windows 10/11 64 bits
- [Python 3.11 ou 3.13](https://www.python.org/downloads/) — cochez **« Add python.exe to PATH »**
- Connexion internet uniquement au premier lancement (dépendances + modèle de transcription).
- Espace disque : ~2 Go (dépendances) + modèle IA (75–460 Mo selon le modèle).

## Étapes

### 1. Copier le projet
Copiez le dossier du projet à l'emplacement souhaité, par exemple `E:\VideoAI_Studio`.

### 2. Installer (une seule fois)
Double-cliquez `scripts\install_windows.bat`. Le script crée le dossier, vérifie Python,
crée un environnement virtuel, installe les dépendances et copie l'application dans
`E:\VideoAI_Studio\application`. FFmpeg est localisé automatiquement ; s'il est absent,
des binaires de secours sont téléchargés au premier lancement.

### 3. Lancer
Double-cliquez `scripts\run_studio.bat` — ou après déploiement,
`E:\VideoAI_Studio\Lancer_VideoAI_Studio.bat`.

### 4. Raccourci bureau (optionnel)
Clic droit sur `scripts\install_shortcut.ps1` → **Exécuter avec PowerShell**.

## Vérification du matériel
Au lancement, le logiciel détecte CPU, RAM, GPU et encodeurs, et affiche le profil
(`low`/`balanced`/`high`). Pour Ryzen 5 3600 + 16 Go + RX 580 : profil `balanced`,
export avec **h264_amf** (GPU AMD) si votre FFmpeg le supporte.

## Modèles IA
- Défaut : `base` (PC faible) ou `small`, **int8 CPU**.
- Modifiable dans `videoai.json` → `"whisper_model"`.
- Téléchargement automatique au premier usage de la transcription ; rien de géant sans accord.

## Dépannage
- **« ffprobe introuvable »** : installez FFmpeg (gyan.dev) et ajoutez `bin` au PATH, ou
  définissez `VIDEOAI_FFMPEG_DIR`.
- **Export lent** : vérifiez dans les logs que l'encodeur est `h264_amf` ; sinon baissez le preset.
- **La fenêtre ne s'ouvre pas** : voir `logs\studio_*.log`.

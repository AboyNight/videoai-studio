# Format de projet .vproj

Un projet `.vproj` est un fichier **JSON UTF-8** lisible et modifiable.

```jsonc
{
  "format": "videoai-project",
  "version": 1,
  "name": "Mon montage",
  "template": "youtube_dyn",
  "subtitle_style": "youtube_dyn",
  "media": [
    { "path": "D:/videos/brute.mp4", "duration": 1830.2, "width": 1920,
      "height": 1080, "fps": 30.0, "has_audio": true }
  ],
  "timeline": {
    "fps": 30.0, "width": 1920, "height": 1080,
    "tracks": [ { "id": "v1", "kind": "video", "name": "Vidéo 1" } ],
    "clips": [
      {
        "id": "ab12cd34ef56",
        "track_id": "v1",
        "src": "D:/videos/brute.mp4",
        "start": 0.0,
        "src_in": 12.4,
        "src_out": 25.9,
        "effects": [ { "type": "zoom", "params": { "amount": 0.12, "dur": 1.0 } } ],
        "label": "Plan 1",
        "kind": "video"
      }
    ]
  },
  "subtitles": [ { "start": 0.4, "end": 2.1, "text": "...", "words": [] } ],
  "export_settings": { "preset": "youtube_1080p", "container": "mp4", "prefer_hw": true }
}
```

## Règles
- **Non destructif** : `src_in`/`src_out` référencent la source ; les originaux ne sont jamais écrits.
- SFX : `src: "sfx:whoosh"` (banque synthétisée localement).
- Textes : `src: "text:Mon titre"` sur une piste `text`.

## Autosave et récupération
Après la première sauvegarde manuelle, `monprojet.autosave.vproj` est écrit toutes les 45 s.
À l'ouverture, si l'autosave est plus récent (après un crash), il est restauré et signalé.

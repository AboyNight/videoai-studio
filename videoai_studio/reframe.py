"""Cadrage automatique intelligent (16:9 -> 9:16) avec OpenCV.

Stratégie « PC faible » d'abord : visages détectés avec les cascades Haar
incluses dans OpenCV, échantillonnés à ~5 fps sur image réduite, puis
trajectoire de crop lissée (moyenne glissante + vitesse limitée) pour éviter
les mouvements de caméra artificiels. Fallback : saillance (gradient) puis
centre. Un détecteur de personnes plus précis (YOLO) pourra être branché
plus tard sans changer l'interface.
"""
from __future__ import annotations

import cv2
import numpy as np


def analyze_subject(path: str, sample_fps: float = 5.0, width: int = 480,
                    mode: str = "intelligent") -> list[dict[str, float]]:
    """Trajectoire [{t, cx, cy}] du centre de crop, en coordonnées 0..1.

    Traitement par flux (grab/retrieve) : la vidéo n'est jamais chargée
    entièrement en RAM.
    """
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return []
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, int(round(fps / max(0.5, sample_fps))))
    face_c = cv2.CascadeClassifier(cv2.data.haarcascades +
                                   "haarcascade_frontalface_default.xml")
    prof_c = cv2.CascadeClassifier(cv2.data.haarcascades +
                                   "haarcascade_profileface.xml")
    track: list[dict[str, float]] = []
    idx = 0
    while True:
        if not cap.grab():
            break
        if idx % step == 0:
            ok, frame = cap.retrieve()
            if not ok:
                break
            h, w = frame.shape[:2]
            scale = width / w
            small = cv2.resize(frame, (width, int(h * scale)))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            faces = list(face_c.detectMultiScale(gray, 1.15, 5, minSize=(30, 30)))
            faces += list(prof_c.detectMultiScale(gray, 1.15, 5, minSize=(30, 30)))
            if len(faces):
                areas = [fw * fh for (_, _, fw, fh) in faces]
                bx, by, bw, bh = faces[int(np.argmax(areas))]
                cx = (bx + bw / 2) / width
                cy = (by + bh / 2) / (h * scale)
            elif mode == "intelligent":
                sob = cv2.magnitude(cv2.Sobel(gray, cv2.CV_32F, 1, 0),
                                    cv2.Sobel(gray, cv2.CV_32F, 0, 1))
                cy_i, cx_i = np.unravel_index(int(np.argmax(sob)), sob.shape)
                cx, cy = cx_i / width, cy_i / (h * scale)
            else:
                cx, cy = 0.5, 0.5
            track.append({"t": idx / fps, "cx": float(np.clip(cx, 0.0, 1.0)),
                          "cy": float(np.clip(cy, 0.0, 1.0))})
        idx += 1
    cap.release()
    return smooth_track(track)


def smooth_track(track: list[dict[str, float]], win: float = 1.2,
                 max_speed: float = 0.25) -> list[dict[str, float]]:
    if len(track) < 3:
        return track
    ts = np.array([p["t"] for p in track])
    cx = np.array([p["cx"] for p in track])
    cy = np.array([p["cy"] for p in track])
    dt = float(np.median(np.diff(ts))) if len(ts) > 1 else 0.2
    k = max(1, int(win / dt))
    kernel = np.ones(k) / k
    cx_s = np.convolve(cx, kernel, mode="same")
    cy_s = np.convolve(cy, kernel, mode="same")
    out: list[dict[str, float]] = []
    prev = (float(cx_s[0]), float(cy_s[0]))
    for i, t in enumerate(ts):
        d = dt if i else 0.2
        nx = prev[0] + float(np.clip(cx_s[i] - prev[0], -max_speed * d, max_speed * d))
        ny = prev[1] + float(np.clip(cy_s[i] - prev[1], -max_speed * d, max_speed * d))
        prev = (nx, ny)
        out.append({"t": float(t), "cx": float(np.clip(nx, 0.0, 1.0)),
                    "cy": float(np.clip(ny, 0.0, 1.0))})
    return out


def cropplan_to_segments(plan: list[dict[str, float]], src_w: int, src_h: int,
                         out_ar: float = 9 / 16) -> list[dict[str, int]]:
    """Segments de crop concrets : [{t, w, h, x, y}] (un par échantillon)."""
    if not plan:
        return []
    crop_w = min(src_w, int(round(src_h * out_ar)) // 2 * 2)
    crop_h = src_h if crop_w < src_w else min(src_h, int(round(src_w / out_ar)) // 2 * 2)
    segs: list[dict[str, int]] = []
    for p in plan:
        x = max(0, min(src_w - crop_w, int(round(p["cx"] * src_w - crop_w / 2))))
        y = max(0, min(src_h - crop_h, int(round(p["cy"] * src_h - crop_h / 2))))
        segs.append({"t": round(p["t"], 3), "w": crop_w, "h": crop_h, "x": x, "y": y})
    return segs

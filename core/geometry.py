"""Géométrie des boîtes englobantes (pipeline M1 et scans simulés)."""
from __future__ import annotations

import numpy as np


def rotate_bbox(bbox, angle_deg: float, page_w: float, page_h: float) -> list[float]:
    """Boîte englobante (axes alignés) de `bbox` après la rotation appliquée par `degrade`.

    PIL `Image.rotate(angle)` tourne l'image dans le sens anti-horaire autour de son centre ;
    en coordonnées « y vers le bas » : x' = cx + dx·cos + dy·sin ; y' = cy − dx·sin + dy·cos.
    """
    t = np.deg2rad(angle_deg)
    cx, cy = page_w / 2, page_h / 2
    x0, y0, x1, y1 = bbox
    xs, ys = [], []
    for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
        dx, dy = x - cx, y - cy
        xs.append(cx + dx * np.cos(t) + dy * np.sin(t))
        ys.append(cy - dx * np.sin(t) + dy * np.cos(t))
    return [round(float(max(min(xs), 0)), 2), round(float(max(min(ys), 0)), 2),
            round(float(min(max(xs), page_w)), 2), round(float(min(max(ys), page_h)), 2)]

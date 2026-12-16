#!/usr/bin/env python
"""Cut green-screen character art into transparent WebP files plus silhouette
clip paths used for pixel-accurate hit testing.

Run: /Users/me/miniconda3/bin/python scripts/process.py
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "assets" / "raw"
OUT = ROOT / "assets" / "chars"
OUT.mkdir(parents=True, exist_ok=True)

PREFIX_TO_ID = {
    "01-nezha": "nezha",
    "02-judy": "judy",
    "03-wizard": "wizard",
    "04-vader": "vader",
    "05-queen": "queen",
    "06-astronaut": "astronaut",
    "07-concubine": "concubine",
    "08-barbie": "barbie",
    "09-swordsman": "swordsman",
    "10-desert": "desert",
}

TARGET_H = 840


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def key_out_green(rgb):
    r = rgb[..., 0]
    g = rgb[..., 1]
    b = rgb[..., 2]
    greenness = g - np.maximum(r, b)

    border = np.concatenate([
        rgb[0:8].reshape(-1, 3),
        rgb[-8:].reshape(-1, 3),
        rgb[:, 0:8].reshape(-1, 3),
        rgb[:, -8:].reshape(-1, 3),
    ])
    key = np.median(border, axis=0).astype(np.float32)

    alpha = 1.0 - smoothstep(22.0, 92.0, greenness)

    a = alpha[..., None]
    k = key.reshape(1, 1, 3)
    fg = (rgb - (1.0 - a) * k) / np.maximum(a, 0.02)
    fg = np.clip(fg, 0.0, 255.0)
    fg[..., 1] = np.minimum(fg[..., 1], np.maximum(fg[..., 0], fg[..., 2]) + 4.0)
    return fg, alpha


def drop_small_islands(alpha, min_area=160):
    mask = (alpha > 0.28).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    keep = np.zeros(n, dtype=bool)
    for i in range(1, n):
        keep[i] = stats[i, cv2.CC_STAT_AREA] >= min_area
    out = alpha.copy()
    out[~keep[labels]] = 0.0
    return out


def load_rgb(raw):
    img = cv2.imread(str(raw), cv2.IMREAD_UNCHANGED)
    if img is not None:
        if img.ndim == 2:
            return cv2.cvtColor(img, cv2.COLOR_GRAY2RGB).astype(np.float32)
        if img.shape[2] == 4:
            bgr = img[..., :3].astype(np.float32)
            a = img[..., 3:4].astype(np.float32) / 255.0
            flat = bgr * a + 255.0 * (1.0 - a)
            return cv2.cvtColor(flat, cv2.COLOR_BGR2RGB)
        return cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32)
    # OpenCV 通常不支持 AVIF，用 Pillow 兜底
    try:
        pil = Image.open(raw)
    except Exception:
        return None
    if pil.mode == "RGBA":
        arr = np.asarray(pil, dtype=np.float32)
        rgb = arr[..., :3]
        a = arr[..., 3:4] / 255.0
        return rgb * a + 255.0 * (1.0 - a)
    return np.asarray(pil.convert("RGB"), dtype=np.float32)


def main():
    manifest = {}
    for prefix, cid in PREFIX_TO_ID.items():
        found = sorted(p for p in RAW.glob(prefix + ".*") if p.stem == prefix)
        if not found:
            print("skip", cid)
            continue
        raw = found[0]
        print("processing", cid, raw.name)
        rgb = load_rgb(raw)
        if rgb is None:
            print("  unreadable")
            continue

        fg, alpha = key_out_green(rgb)
        alpha = drop_small_islands(alpha)

        ys, xs = np.where(alpha > 0.04)
        if len(ys) == 0:
            print("  empty cut-out")
            continue
        pad = 14
        x0 = max(0, int(xs.min()) - pad)
        x1 = min(alpha.shape[1], int(xs.max()) + pad + 1)
        y0 = max(0, int(ys.min()) - pad)
        y1 = min(alpha.shape[0], int(ys.max()) + pad + 1)
        fg = fg[y0:y1, x0:x1]
        alpha = alpha[y0:y1, x0:x1]
        h0, w0 = alpha.shape

        scale = min(1.0, TARGET_H / h0)
        nw = max(1, int(round(w0 * scale)))
        nh = max(1, int(round(h0 * scale)))
        prem = np.dstack([fg * alpha[..., None], alpha * 255.0]).astype(np.float32)
        interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
        prem = cv2.resize(prem, (nw, nh), interpolation=interp)
        a2 = np.clip(prem[..., 3] / 255.0, 0.0, 1.0)
        fg2 = prem[..., :3] / np.maximum(a2[..., None], 1e-3)
        fg2 = np.clip(fg2, 0.0, 255.0)

        rgba = np.dstack([fg2, a2 * 255.0]).round().astype(np.uint8)
        out_path = OUT / (cid + ".webp")
        Image.fromarray(rgba, "RGBA").save(out_path, "WEBP", quality=92, method=6)

        mask = (a2 > 0.18).astype(np.uint8)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        eps = max(1.2, 0.0018 * max(nw, nh))
        parts = []
        for c in contours:
            if cv2.contourArea(c) < 60:
                continue
            ap = cv2.approxPolyDP(c, eps, True).reshape(-1, 2)
            if len(ap) < 3:
                continue
            pts = " ".join(str(int(x)) + " " + str(int(y)) for x, y in ap)
            parts.append("M" + pts + "Z")
        d = " ".join(parts)
        manifest[cid] = {"file": "assets/chars/" + cid + ".webp", "w": nw, "h": nh, "d": d}
        print("  ->", nw, "x", nh, len(d), "path chars", out_path.stat().st_size // 1024, "KB")

    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    js = "window.CHAR_ASSETS = " + json.dumps(manifest, ensure_ascii=False) + ";\n"
    (ROOT / "assets" / "chars.js").write_text(js, encoding="utf-8")
    print("done", len(manifest))


if __name__ == "__main__":
    main()

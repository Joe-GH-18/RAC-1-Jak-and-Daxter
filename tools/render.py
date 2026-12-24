"""A small z-buffer renderer for checking meshes and poses offline (no GPU, numpy + Pillow)."""
import numpy as np
from PIL import Image, ImageDraw


def view_matrix(yaw, pitch):
    cy, sy = np.cos(yaw), np.sin(yaw)
    cp, sp = np.cos(pitch), np.sin(pitch)
    return np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])


def render(meshes, size=420, yaw=0.0, pitch=0.15, center=None, span=None, label=None, bg=(40, 40, 50)):
    """meshes: list of (positions Nx3 with y up, faces Fx3, colours: Fx3 uint8 per face, or Nx2 uvs with a
    texture HxWx3/4 as (uvs, tex), or one RGB tuple). Returns a PIL image."""
    R = view_matrix(yaw, pitch)
    allp = np.concatenate([m[0] for m in meshes])
    c = (allp.max(0) + allp.min(0)) / 2 if center is None else np.asarray(center)
    s = (allp.max(0) - allp.min(0)).max() if span is None else span
    Z = np.full((size, size), np.inf)
    C = np.zeros((size, size, 3), np.uint8) + np.array(bg, np.uint8)
    L = np.array([0.3, 0.6, -0.75])
    L /= np.linalg.norm(L)
    for P, F, col in meshes:
        Q = (np.asarray(P, float) - c) @ R.T
        X = size / 2 + Q[:, 0] / s * size * 0.92
        Y = size / 2 - Q[:, 1] / s * size * 0.92
        D = Q[:, 2]
        uvs = tex = None
        if isinstance(col, tuple) and len(col) == 2 and hasattr(col[0], "shape"):
            uvs, tex = col
            tex = np.asarray(tex)[..., :3]
        for fi, (a, b, cc) in enumerate(F):
            n = np.cross(Q[b] - Q[a], Q[cc] - Q[a])
            ln = np.linalg.norm(n)
            if ln == 0:
                continue
            shade = 0.35 + 0.65 * abs(n @ L) / ln
            xs, ys = X[[a, b, cc]], Y[[a, b, cc]]
            x0, x1 = int(max(0, np.floor(xs.min()))), int(min(size - 1, np.ceil(xs.max())))
            y0, y1 = int(max(0, np.floor(ys.min()))), int(min(size - 1, np.ceil(ys.max())))
            if x1 < x0 or y1 < y0:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            den = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
            if abs(den) < 1e-9:
                continue
            w0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / den
            w1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / den
            w2 = 1 - w0 - w1
            inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
            if not inside.any():
                continue
            d = w0 * D[a] + w1 * D[b] + w2 * D[cc]
            zone = Z[y0:y1 + 1, x0:x1 + 1]
            win = inside & (d < zone)
            if not win.any():
                continue
            zone[win] = d[win]
            if tex is not None:
                u = w0 * uvs[a, 0] + w1 * uvs[b, 0] + w2 * uvs[cc, 0]
                v = w0 * uvs[a, 1] + w1 * uvs[b, 1] + w2 * uvs[cc, 1]
                h, w, _ = tex.shape
                px = tex[(np.mod(v[win], 1) * h).astype(int).clip(0, h - 1), (np.mod(u[win], 1) * w).astype(int).clip(0, w - 1)]
                C[y0:y1 + 1, x0:x1 + 1][win] = (px * shade).clip(0, 255).astype(np.uint8)
            else:
                base = np.array(col[fi] if (hasattr(col, "shape") and col.ndim == 2) else col, float)
                C[y0:y1 + 1, x0:x1 + 1][win] = (base * shade).clip(0, 255).astype(np.uint8)
    im = Image.fromarray(C)
    if label:
        ImageDraw.Draw(im).text((6, 6), label, fill=(255, 255, 255))
    return im


def sheet(images, cols=4):
    w, h = images[0].size
    rows = (len(images) + cols - 1) // cols
    out = Image.new("RGB", (w * cols, h * rows), (20, 20, 25))
    for k, im in enumerate(images):
        out.paste(im, ((k % cols) * w, (k // cols) * h))
    return out

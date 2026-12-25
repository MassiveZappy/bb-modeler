"""Depth-tested, nearest-neighbor CPU rasterizer."""

import numpy as np

MAX_SAMPLES = 80_000_000


def rasterize(vertices, atlas, size):
    width, height = size
    result = np.zeros((height, width, 4), dtype=np.uint8)
    depth = np.ones((height, width), dtype=np.float32)
    reciprocal_w = 1 / vertices[:, 3:4]
    ndc = vertices[:, :3] * reciprocal_w
    screen = (ndc[:, :2] * (0.5, -0.5) + 0.5) * size
    depths = ndc[:, 2] * 0.5 + 0.5
    samples_remaining = MAX_SAMPLES
    for i in range(0, len(vertices), 3):
        points = screen[i : i + 3]
        a, b, c = points
        e1, e2 = b - a, c - a
        area = e1[0] * e2[1] - e1[1] * e2[0]
        if area >= -1e-10:
            continue  # Cull back faces and degenerate triangles.
        x0, y0 = np.maximum(np.floor(points.min(axis=0)).astype(int), 0)
        x1, y1 = np.minimum(np.ceil(points.max(axis=0)).astype(int), size)
        if x0 >= x1 or y0 >= y1:
            continue
        samples_remaining -= (x1 - x0) * (y1 - y0)
        if samples_remaining < 0:
            raise ValueError("Projected geometry exceeds the CPU rasterization limit.")
        dx = np.arange(x0, x1)[None, :] + 0.5 - a[0]
        dy = np.arange(y0, y1)[:, None] + 0.5 - a[1]
        w1 = (dx * e2[1] - dy * e2[0]) / area
        w2 = (e1[0] * dy - e1[1] * dx) / area
        w0 = 1 - w1 - w2
        existing = depth[y0:y1, x0:x1]
        z = w0 * depths[i] + w1 * depths[i + 1] + w2 * depths[i + 2]
        hit = (w0 >= -1e-10) & (w1 >= -1e-10) & (w2 >= -1e-10) & (z < existing)
        if not hit.any():
            continue
        existing[hit] = z[hit]
        weights = np.column_stack((w0[hit], w1[hit], w2[hit]))
        corrected = weights * reciprocal_w[i : i + 3].T
        uv = corrected @ vertices[i : i + 3, 4:6] / corrected.sum(axis=1, keepdims=True)
        uv *= (atlas.shape[1], atlas.shape[0])
        u, v = np.floor(uv).astype(int).T
        color = atlas[
            np.clip(v, 0, atlas.shape[0] - 1), np.clip(u, 0, atlas.shape[1] - 1)
        ]
        view = result[y0:y1, x0:x1]
        view[hit, :3] = np.rint(color * vertices[i, 6]).astype(np.uint8)
        view[hit, 3] = 255
    return result, depth

"""俯視圖：站位、朝向、機位與視角範圍。"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Polygon

from .camera import SENSOR

CAM_COLORS = ["#d1495b", "#00798c", "#c98a00", "#6a4c93", "#2e7d32"]


def hull(pts):
    """凸包（monotone chain）。"""
    pts = sorted(set(map(tuple, np.round(pts, 5))))

    def half(seq):
        h = []
        for p in seq:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h[:-1]
    return half(pts) + half(pts[::-1])


def draw(ents, cams, set_, path):
    x0, y0, x1, y1 = set_["floor"]
    big = max(1.0, (x1 - x0) / 12)
    fig, ax = plt.subplots(figsize=(10 * big, 10 * big * (y1 - y0 + 0.6) / (x1 - x0 + 0.6)))
    for e in ents.values():
        for p in sorted(e.parts, key=lambda p: p.corners()[:, 2].max()):
            if e.id == "set" and (p.corners()[:, 2].max() <= 0.01 or p.corners()[:, 2].min() > 2.5):   # 地板、天花板、橫樑
                continue
            hung = e.kind == "prop" and p.corners()[:, 2].min() > 1.7      # 吊掛物只畫虛線外框
            ax.add_patch(Polygon(hull(p.corners()[:, :2]), fc="none" if hung else p.color, ec="#444",
                                 lw=1 if hung else 0.5, ls="--" if hung else "-", alpha=0.9,
                                 zorder=2 + p.corners()[:, 2].max()))
        if e.kind == "character":
            ax.annotate("", e.head[:2] + e.look[:2] * 0.45, e.head[:2],
                        arrowprops=dict(arrowstyle="-|>", color="black", lw=1.6), zorder=8)
        if e.kind != "set":
            c = e.head if e.kind == "character" else e.pos
            dy = 0.42 if e.kind == "character" else 0.0
            span = np.ptp(np.vstack([p.corners()[:, :2] for p in e.parts]), axis=0).max()
            if e.kind == "prop" and span < 1.0:
                continue            # 小物不標字，避免蓋住站位
            ax.text(c[0], c[1] + dy, e.id, ha="center", va="center", fontsize=11, weight="bold", zorder=9,
                    bbox=dict(fc="white", ec="none", alpha=0.75, pad=1.5))
    for n, cam in enumerate(cams):
        col = CAM_COLORS[n % len(CAM_COLORS)]
        f = cam.target[:2] - cam.pos[:2]
        L = np.linalg.norm(f)
        half = np.arctan(SENSOR / 2 / cam.lens)
        rays = [cam.pos[:2] + np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) @ f / np.cos(a) for a in (half, -half)]
        ax.add_patch(Polygon([cam.pos[:2], *rays], fc=col, alpha=0.13, zorder=1.5))
        for q in rays:
            ax.plot(*zip(cam.pos[:2], q), color=col, lw=1, zorder=7)
        ax.plot(*cam.pos[:2], "o", color=col, ms=9, zorder=10)
        ax.annotate(f"{cam.id} {cam.lens:g}mm", cam.pos[:2], (0, -16), textcoords="offset points",
                    ha="center", color=col, weight="bold", zorder=10)
    lo = np.minimum([x0, y0], np.min([c.pos[:2] for c in cams], axis=0) - 0.4)
    hi = np.maximum([x1, y1], np.max([c.pos[:2] for c in cams], axis=0) + 0.4)
    ax.set(xlim=(lo[0] - 0.3, hi[0] + 0.3), ylim=(lo[1] - 0.1, hi[1] + 0.3), aspect="equal", xlabel="x (m)  west - east", ylabel="y (m)  south - north")
    ax.grid(alpha=0.25)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)

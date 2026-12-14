#!/usr/bin/env python3
"""
Figures explaining the mouth contact problem (see check_mouth_contact.py):

  D:\\LSQ\\animations\\smplx\\mouth_contact_{word}.png, one per example word: the
      frame where the index fingertip is closest to the mouth in the image, then
      the same instant seen from the side in MediaPipe (what Animics animates
      today) and in the SMPL-X fit, with the fingertip-mouth distance
  D:\\LSQ\\animations\\smplx\\mouth_contact_summary.png: how far in front of the
      mouth the fingertip is, per word, MediaPipe against SMPL-X

Run in DexAvatar's `dexavatar` env under WSL, after check_mouth_contact.py:
    python scripts/plot_mouth_contact.py a-2 abeille apprendre appeler
"""
import argparse
import json
import os

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import smplx
import torch

from check_mouth_contact import (COCO_INDEX_TIP, COCO_MOUTH, MOUTH_CONTACT_2D, MP_INDEX_TIP, MP_MOUTH, REPORT,
                                 SCORE, SMPLX_INDEX_TIP, SMPLX_MOUTH)
from fit_smplx_signavatars import LSQ_VIDEOS_DIR, MMPOSE_DIR, MP_DIR, SMPLX_DIR, SMPLX_MODEL, native

# dataviz reference palette, light mode: categorical slots 1 and 2, ink, grid
SMPLX_COLOR, MP_COLOR = "#2a78d6", "#eb6834"
INK, INK_2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"
MESH = "#b9b8b0"
# MediaPipe pose bones drawn in the side view
MP_BONES = [(0, 9), (0, 10), (7, 0), (8, 0), (11, 12), (11, 13), (13, 15), (15, 19), (12, 14), (14, 16), (16, 20)]

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRID,
                     "axes.labelcolor": INK_2, "xtick.color": INK_2, "ytick.color": INK_2,
                     "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE})


def fit_frame(word, i):
    import pickle
    with open(os.path.join(SMPLX_DIR, word + ".pkl"), "rb") as f:
        d = np.array(pickle.load(f)["smplx"], np.float32)[i:i + 1]
    model = smplx.SMPLX(SMPLX_MODEL, use_pca=False, flat_hand_mean=False, num_betas=10, batch_size=1)
    t = lambda a, b: torch.tensor(d[:, a:b])
    with torch.no_grad():
        out = model(global_orient=t(0, 3), body_pose=t(3, 66), left_hand_pose=t(66, 111),
                    right_hand_pose=t(111, 156), betas=t(159, 169), transl=t(179, 182))
    return out.vertices[0].numpy(), out.joints[0].numpy()


def best_contact(word):
    """(frame, side) where an index fingertip is closest to the mouth in the image."""
    k = np.load(os.path.join(MMPOSE_DIR, word + ".npz"))["keypoints"]
    best = (np.inf, None, None)
    for i in range(len(k)):
        if min(k[i, [5, 6], 2]) < SCORE or min(k[i, COCO_MOUTH, 2]) < SCORE:
            continue
        shoulder = np.linalg.norm(k[i, 5, :2] - k[i, 6, :2])
        mouth = k[i, COCO_MOUTH, :2].mean(axis=0)
        for side, tip in COCO_INDEX_TIP.items():
            if k[i, tip, 2] < SCORE:
                continue
            dist = np.linalg.norm(k[i, tip, :2] - mouth) / shoulder
            if dist < MOUTH_CONTACT_2D and dist < best[0]:
                best = (dist, i, side)
    return best[1], best[2], k


def side_axes(ax, title, color):
    ax.set_title(title, color=color, fontsize=11, loc="left", fontweight="bold")
    ax.set_xlabel("vers la caméra  →  (cm)")
    ax.set_ylabel("hauteur (cm)")
    ax.axvline(0, color=GRID, lw=1, zorder=0)
    ax.axhline(0, color=GRID, lw=1, zorder=0)
    ax.set_aspect("equal")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def mark_gap(ax, tip, color):
    """Mouth at the origin, fingertip at tip (cm), with the distance."""
    ax.plot([0, tip[0]], [0, tip[1]], color=color, lw=2, ls=(0, (4, 3)), zorder=3)
    ax.scatter([0], [0], s=90, color=INK, zorder=5, edgecolor=SURFACE, lw=2)
    ax.scatter([tip[0]], [tip[1]], s=90, color=color, zorder=5, edgecolor=SURFACE, lw=2)
    ax.annotate("bouche", (0, 0), xytext=(-8, -14), textcoords="offset points", ha="right", color=INK, fontsize=9)
    ax.annotate("bout de l'index", tip, xytext=(8, 8), textcoords="offset points", color=INK, fontsize=9)
    dist = float(np.hypot(*tip))
    ax.text(0.03, 0.04, f"{dist:.0f} cm de la bouche\ndont {tip[0]:+.0f} cm en profondeur",
            transform=ax.transAxes, color=INK, fontsize=10, va="bottom",
            bbox=dict(boxstyle="round,pad=0.4", fc=SURFACE, ec=GRID))


def example(word):
    i, side, k = best_contact(word)
    if i is None:
        print(f"{word}: no contact frame")
        return
    with open(os.path.join(MP_DIR, word + ".json"), encoding="utf-8") as f:
        mp = json.load(f)
    video = mp["video"]
    cap = cv2.VideoCapture(native(video) if video[1:2] == ":" else os.path.join(LSQ_VIDEOS_DIR, video))
    cap.set(cv2.CAP_PROP_POS_FRAMES, i)
    ok, frame = cap.read()
    cap.release()

    fig, ax = plt.subplots(1, 3, figsize=(15, 5.4), gridspec_kw={"width_ratios": [1, 1, 1]})
    fig.suptitle(f"« {word} », trame {i} : l'index est près de la bouche à l'image. Et en 3D ?",
                 x=0.01, ha="left", fontsize=13, color=INK, fontweight="bold")

    # 1. the image: fingertip and mouth from MMPose, cropped around the face
    tip2d, mouth2d = k[i, COCO_INDEX_TIP[side], :2], k[i, COCO_MOUTH, :2].mean(axis=0)
    shoulder = np.linalg.norm(k[i, 5, :2] - k[i, 6, :2])
    c = (tip2d + mouth2d) / 2
    half = int(shoulder * 0.55)
    x0, y0 = max(int(c[0]) - half, 0), max(int(c[1]) - half, 0)
    crop = cv2.cvtColor(frame[y0:int(c[1]) + half, x0:int(c[0]) + half], cv2.COLOR_BGR2RGB)
    ax[0].imshow(crop)
    ax[0].scatter([mouth2d[0] - x0], [mouth2d[1] - y0], s=90, color=INK, edgecolor="white", lw=2)
    ax[0].scatter([tip2d[0] - x0], [tip2d[1] - y0], s=90, color="white", edgecolor=INK, lw=2)
    ax[0].set_title("Vidéo (points MMPose)", color=INK, fontsize=11, loc="left", fontweight="bold")
    ax[0].axis("off")
    ax[0].text(0.03, 0.04, f"main {'droite' if side == 'right' else 'gauche'}\n"
               f"à {np.linalg.norm(tip2d - mouth2d) / shoulder * 38:.0f} cm de la bouche à l'image",
               transform=ax[0].transAxes, color=INK, fontsize=10,
               bbox=dict(boxstyle="round,pad=0.4", fc=SURFACE, ec=GRID))

    # 2. MediaPipe world landmarks from the side (stored with +y up, +z towards the camera)
    w = np.array([[p["x"], p["y"], p["z"]] for p in mp["data"][i]["detectionsPose"]["worldLandmarks"][0]])
    m = w[MP_MOUTH].mean(axis=0)
    side_view = lambda q: np.stack([(q[..., 2] - m[2]), (q[..., 1] - m[1])], axis=-1) * 100
    s = side_view(w)
    for a, b in MP_BONES:
        ax[1].plot(s[[a, b], 0], s[[a, b], 1], color=MP_COLOR, lw=2, alpha=0.45, zorder=2)
    mark_gap(ax[1], s[MP_INDEX_TIP[side]], MP_COLOR)
    side_axes(ax[1], "MediaPipe, de profil (Animics aujourd'hui)", MP_COLOR)

    # 3. SMPL-X fit from the side (camera axes: y down, z away from the camera)
    v, j = fit_frame(word, i)
    m = j[SMPLX_MOUTH].mean(axis=0)
    side_view = lambda q: np.stack([(m[2] - q[..., 2]), (m[1] - q[..., 1])], axis=-1) * 100
    sv = side_view(v)
    ax[2].scatter(sv[::4, 0], sv[::4, 1], s=0.4, color=MESH, zorder=1, rasterized=True)
    mark_gap(ax[2], side_view(j[SMPLX_INDEX_TIP[side]]), SMPLX_COLOR)
    side_axes(ax[2], "SMPL-X, de profil (nouveau pipeline)", SMPLX_COLOR)

    # same scale on both side views, framed on the head and the hand
    pts = np.concatenate([s[[0, 7, 8, 9, 10, MP_INDEX_TIP[side]]], [side_view(j[SMPLX_INDEX_TIP[side]])], [[0, 0]]])
    lo, hi = pts.min(axis=0) - 12, pts.max(axis=0) + 12
    span = max(hi - lo) / 2
    mid = (lo + hi) / 2
    for a in ax[1:]:
        a.set_xlim(mid[0] - span, mid[0] + span)
        a.set_ylim(mid[1] - span, mid[1] + span)
        a.grid(color=GRID, lw=0.6)

    plt.tight_layout(rect=(0, 0.04, 1, 0.93))
    path = os.path.join(SMPLX_DIR, f"mouth_contact_{word}.png")
    plt.savefig(path, dpi=110)
    plt.close(fig)
    print(path)


def summary():
    with open(REPORT, encoding="utf-8") as f:
        report = json.load(f)
    rows = [(w, r) for w, r in report.items() if r["contact_frames"] >= 15]
    rows.sort(key=lambda wr: wr[1]["smplx"]["depth_m"])
    fig, ax = plt.subplots(figsize=(9, 0.5 * len(rows) + 2.4))
    y = np.arange(len(rows))
    mp = np.array([r["mediapipe"]["depth_m"] for _, r in rows]) * 100
    sx = np.array([r["smplx"]["depth_m"] for _, r in rows]) * 100
    ax.axvspan(-3, 3, color=GRID, alpha=0.6, zorder=0, lw=0)
    ax.text(0, len(rows) - 0.35, "contact\n(±3 cm)", ha="center", va="bottom", color=INK_2, fontsize=9)
    for yi, a, b in zip(y, mp, sx):
        ax.plot([a, b], [yi, yi], color=GRID, lw=2, zorder=1)
    ax.scatter(mp, y, s=70, color=MP_COLOR, zorder=3, edgecolor=SURFACE, lw=2, label="MediaPipe (Animics aujourd'hui)")
    ax.scatter(sx, y, s=70, color=SMPLX_COLOR, zorder=3, edgecolor=SURFACE, lw=2, label="SMPL-X (nouveau pipeline)")
    # each value on the outer side of its pair, so the two never overlap
    for yi, a, b in zip(y, mp, sx):
        for v, outer_right in ((a, a >= b), (b, b > a)):
            ax.text(v + (0.8 if outer_right else -0.8), yi, f"{v:.0f}", va="center",
                    ha="left" if outer_right else "right", color=INK_2, fontsize=8)
    ax.set_yticks(y, [f"{w}  ({r['contact_frames']} trames)" for w, r in rows], color=INK)
    ax.set_xlabel("distance du bout de l'index devant la bouche, en profondeur (cm, médiane)")
    ax.set_xlim(-5, max(mp.max(), sx.max()) + 5)
    ax.set_ylim(-0.7, len(rows) + 0.3)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="upper left", bbox_to_anchor=(0, -0.09), ncol=2, frameon=False, labelcolor=INK)
    ax.set_title("L'index est près de la bouche à l'image :\nà quelle distance devant elle est-il en 3D ?",
                 loc="left", color=INK, fontsize=12, fontweight="bold")
    plt.tight_layout()
    path = os.path.join(SMPLX_DIR, "mouth_contact_summary.png")
    plt.savefig(path, dpi=110)
    plt.close(fig)
    print(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="*", default=["a-2", "abeille", "apprendre", "appeler"])
    args = parser.parse_args()
    for word in args.words:
        example(word)
    summary()


if __name__ == "__main__":
    main()

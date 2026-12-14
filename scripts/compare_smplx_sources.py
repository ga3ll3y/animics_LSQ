#!/usr/bin/env python3
"""
Compare two SMPL-X fits of the same videos made from different 2D keypoints
(by default gaelle_phrase_N = RTMW from Uni-Sign, gaelle_mp_phrase_N = MediaPipe).

1. Against an independent judge: the ViTPose+ whole-body keypoints of
   extract_hamer_animics.py ({word}_vitpose.npz), which neither fit used. The
   avatar joints are projected as in fit_smplx_signavatars.py and compared on
   the keypoints ViTPose+ sees (score >= 0.3 body, 0.5 hands, not on the image
   edge), in shoulder widths: arms (shoulders, elbows, wrists) and the 21
   points of each hand. A hand is "wrong" on a frame when its mean error is
   above 0.25 shoulder widths (about a hand length away).
   ViTPose+ and RTMW are both COCO-WholeBody models, trained on much the same
   data, so this judge may lean a little towards RTMW.
2. Between the two avatars, in 3D (both are in the same camera frame): wrist
   distance and finger shape (fingertips relative to the wrist), in cm.
3. Jitter: mean wrist acceleration, mm per frame squared.
4. The frames where the two avatars differ most (wrist distance, hand seen by
   ViTPose+), for a side-by-side look (play_5_avatars.py --headless --frame).

Run with the signavatars env (smplx, torch), from animics_LSQ:
    %USERPROFILE%\\anaconda3\\envs\\signavatars\\python scripts\\compare_smplx_sources.py
Output: D:\\LSQ\\animations\\compare\\smplx_rtmw_vs_mediapipe.txt
"""
import argparse
import os
import pickle

import numpy as np
import smplx
import torch

from fit_smplx_signavatars import (COCO_BODY, COCO_HAND, EDGE_MARGIN, HAND_KEYPOINT_SCORE, KEYPOINT_SCORE,
                                   SMPLX_HAND, SMPLX_MODEL)

SMPLX_DIR = r"D:\LSQ\animations\smplx"
MMPOSE_DIR = r"D:\LSQ\animations\mmpose"
OUT = r"D:\LSQ\animations\compare\smplx_rtmw_vs_mediapipe.txt"
ARMS = [5, 6, 7, 8, 9, 10]  # COCO shoulders, elbows, wrists
WRONG_HAND = 0.25
FINGERTIPS = [4, 8, 12, 16, 20]  # in the 21-point hand


def joints_of(pkl):
    """SMPL-X joints in the camera frame, as the fit made them (jaw and expression at 0)."""
    with open(pkl, "rb") as f:
        data = pickle.load(f)
    p = torch.tensor(np.asarray(data["smplx"], np.float32))
    n = len(p)
    model = smplx.SMPLX(SMPLX_MODEL, use_pca=False, flat_hand_mean=False, num_betas=10,
                        num_expression_coeffs=10, batch_size=n)
    with torch.no_grad():
        out = model(global_orient=p[:, 0:3], body_pose=p[:, 3:66], left_hand_pose=p[:, 66:111],
                    right_hand_pose=p[:, 111:156], betas=p[:, 159:169], transl=p[:, 179:182], return_verts=False)
    return out.joints.numpy(), float(data["focal"]), data["size"], float(data.get("fps", 30.0))


def project(j, focal, size):
    return j[..., :2] / np.maximum(j[..., 2:3], 0.1) * focal + np.array(size, np.float32) / 2


def avatar_coco(joints, focal, size):
    """Projected avatar joints at the COCO-WholeBody indices used here (arms and hands)."""
    xy = project(joints, focal, size)
    coco = {c: xy[:, j] for c, j in COCO_BODY.items() if c in ARMS}
    for side, base in COCO_HAND.items():
        for k, j in enumerate(SMPLX_HAND[side]):
            coco[base + k] = xy[:, j]
    return coco


def judge(keypoints, size):
    """ViTPose+ keypoints usable as reference: score above the fit's thresholds, not on the image edge."""
    w, h = size
    x, y, s = keypoints[..., 0], keypoints[..., 1], keypoints[..., 2]
    inside = (x > EDGE_MARGIN * w) & (x < (1 - EDGE_MARGIN) * w) & (y > EDGE_MARGIN * h) & (y < (1 - EDGE_MARGIN) * h)
    thr = np.full(keypoints.shape[1], KEYPOINT_SCORE)
    thr[91:] = HAND_KEYPOINT_SCORE
    return inside & (s >= thr)


def errors(coco, ref, ok, shoulder):
    arm = [np.linalg.norm(coco[c] - ref[:, c, :2], axis=-1)[ok[:, c]] / shoulder for c in ARMS]
    hands, wrong, seen = [], 0, 0
    for base in COCO_HAND.values():
        idx = list(range(base, base + 21))
        e = np.stack([np.linalg.norm(coco[c] - ref[:, c, :2], axis=-1) for c in idx], 1) / shoulder
        m = ok[:, idx]
        frames = m.sum(1) >= 11  # the hand is seen when most of its points are
        hands.append(e[m])
        per_frame = np.where(m, e, np.nan)[frames]
        wrong += int((np.nanmean(per_frame, 1) > WRONG_HAND).sum())
        seen += int(frames.sum())
    return np.concatenate(arm), np.concatenate(hands), wrong, seen


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--a", default="gaelle", help="prefix of the first avatars (default RTMW)")
    parser.add_argument("--b", default="gaelle_mp", help="prefix of the second avatars (default MediaPipe)")
    parser.add_argument("--names", nargs=2, default=["RTMW", "MediaPipe"])
    parser.add_argument("--phrases", nargs="+", default=["1", "2", "3", "4", "5"])
    args = parser.parse_args()
    na, nb = args.names
    lines = [f"Avatar SMPL-X ajusté sur {na} ({args.a}_phrase_N) vs sur {nb} ({args.b}_phrase_N)",
             "Juge indépendant : points ViTPose+ (aucun des deux ajustements ne les utilise) ; erreurs en largeurs d'épaules",
             f"main fausse = erreur moyenne de la main > {WRONG_HAND} largeur d'épaules", ""]
    tot = {k: [] for k in ("arm_a", "arm_b", "hand_a", "hand_b")}
    wrong_tot = {"a": 0, "b": 0, "seen": 0}
    worst = []
    for ph in args.phrases:
        wa, wb = f"{args.a}_phrase_{ph}", f"{args.b}_phrase_{ph}"
        ja, focal, size, fps = joints_of(os.path.join(SMPLX_DIR, wa + ".pkl"))
        jb, focal_b, _, _ = joints_of(os.path.join(SMPLX_DIR, wb + ".pkl"))
        ref = np.load(os.path.join(MMPOSE_DIR, f"gaelle_phrase_{ph}_vitpose.npz"))["keypoints"]
        n = min(len(ja), len(jb), len(ref))
        ja, jb, ref = ja[:n], jb[:n], ref[:n]
        ok = judge(ref, size)
        both = ok[:, 5] & ok[:, 6]
        shoulder = float(np.median(np.linalg.norm(ref[both, 5, :2] - ref[both, 6, :2], axis=-1)))
        arm_a, hand_a, wrong_a, seen = errors(avatar_coco(ja, focal, size), ref, ok, shoulder)
        arm_b, hand_b, wrong_b, _ = errors(avatar_coco(jb, focal_b, size), ref, ok, shoulder)
        for k, v in (("arm_a", arm_a), ("arm_b", arm_b), ("hand_a", hand_a), ("hand_b", hand_b)):
            tot[k].append(v)
        wrong_tot["a"] += wrong_a; wrong_tot["b"] += wrong_b; wrong_tot["seen"] += seen

        # 3D between the avatars: wrists, finger shape (tips relative to the wrist), jitter
        wrist = {s: SMPLX_HAND[s][0] for s in SMPLX_HAND}
        d_wrist = np.concatenate([np.linalg.norm(ja[:, wrist[s]] - jb[:, wrist[s]], axis=-1) for s in wrist]) * 100
        shape = []
        for s in SMPLX_HAND:
            tips = [SMPLX_HAND[s][k] for k in FINGERTIPS]
            ra, rb = ja[:, tips] - ja[:, [wrist[s]]], jb[:, tips] - jb[:, [wrist[s]]]
            shape.append(np.linalg.norm(ra - rb, axis=-1).mean(1))
        shape = np.concatenate(shape) * 100
        jit = lambda j: np.mean([np.linalg.norm(np.diff(j[:, wrist[s]], 2, axis=0), axis=-1).mean() for s in wrist]) * 1000
        lines.append(f"phrase_{ph} ({n} images, {seen} mains vues par ViTPose+)")
        lines.append(f"  bras  : erreur médiane {na} {np.median(arm_a):.3f}  {nb} {np.median(arm_b):.3f} | "
                     f"P90 {na} {np.percentile(arm_a, 90):.3f}  {nb} {np.percentile(arm_b, 90):.3f}")
        lines.append(f"  mains : erreur médiane {na} {np.median(hand_a):.3f}  {nb} {np.median(hand_b):.3f} | "
                     f"P90 {na} {np.percentile(hand_a, 90):.3f}  {nb} {np.percentile(hand_b, 90):.3f} | "
                     f"mains fausses {na} {wrong_a} ({100 * wrong_a / max(seen, 1):.0f} %)  {nb} {wrong_b} ({100 * wrong_b / max(seen, 1):.0f} %)")
        lines.append(f"  entre les deux avatars : poignets à {np.median(d_wrist):.1f} cm (médiane), {np.percentile(d_wrist, 90):.1f} cm (P90) ; "
                     f"forme des doigts {np.median(shape):.1f} cm | tremblement poignets {na} {jit(ja):.2f}  {nb} {jit(jb):.2f} mm/image²")
        for s, base in COCO_HAND.items():
            seen_s = ok[:, base:base + 21].sum(1) >= 11
            d = np.where(seen_s, np.linalg.norm(ja[:, wrist[s]] - jb[:, wrist[s]], axis=-1) * 100, -1)
            t = int(np.argmax(d))
            if d[t] > 0:
                worst.append((d[t], ph, t, s))
    A = lambda k: np.concatenate(tot[k])
    lines += ["", "TOTAL",
              f"  bras  : erreur médiane {na} {np.median(A('arm_a')):.3f}  {nb} {np.median(A('arm_b')):.3f} | "
              f"P90 {na} {np.percentile(A('arm_a'), 90):.3f}  {nb} {np.percentile(A('arm_b'), 90):.3f}",
              f"  mains : erreur médiane {na} {np.median(A('hand_a')):.3f}  {nb} {np.median(A('hand_b')):.3f} | "
              f"P90 {na} {np.percentile(A('hand_a'), 90):.3f}  {nb} {np.percentile(A('hand_b'), 90):.3f} | "
              f"mains fausses {na} {wrong_tot['a']}/{wrong_tot['seen']} ({100 * wrong_tot['a'] / wrong_tot['seen']:.0f} %)  "
              f"{nb} {wrong_tot['b']}/{wrong_tot['seen']} ({100 * wrong_tot['b'] / wrong_tot['seen']:.0f} %)",
              "", "Plus grands écarts entre les deux avatars (main vue par ViTPose+) :"]
    for d, ph, t, s in sorted(worst, reverse=True)[:5]:
        lines.append(f"  phrase_{ph} image {t} ({t / fps:.1f} s), main {'gauche' if s == 'left' else 'droite'} : {d:.1f} cm")
    txt = "\n".join(lines)
    print(txt)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(txt + "\n")


if __name__ == "__main__":
    main()

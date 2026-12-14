#!/usr/bin/env python3
"""
Use the 2D keypoints extracted with Uni-Sign (RTMW, rtmlib) in the SMPL-X fit
instead of the ViTPose+ ones of extract_hamer_animics.py.

Both are COCO-WholeBody, 133 keypoints in the same order, with scores on the
same 0-1 scale, so only the layout changes:
  Uni-Sign  {name}.pkl  {"keypoints": (T, 1, 133, 2) in [0, 1], "scores": (T, 1, 133)}
  fit       {word}.npz  keypoints (T, 133, 3) in pixels with the score last,
                        hand_depth (T, 2, 2), size [w, h], fps
Size, fps and the HaMeR hand depths are kept from the ViTPose+ file, which is
saved once as {word}_vitpose.npz; --restore puts it back.

Run with the Windows venv of animics_LSQ, after steps 1-3 of
run_signavatars_pipeline.py (it does it with --unisign-pose):
    .venv\\Scripts\\python scripts\\unisign_pose_to_mmpose.py gaelle_phrase_1 D:\\LSQ\\animations\\unisign_pose\\gaelle_phrase_1.pkl
    .venv\\Scripts\\python scripts\\unisign_pose_to_mmpose.py gaelle_phrase_1 --restore
"""
import argparse
import os
import pickle
import shutil

import numpy as np

MMPOSE_DIR = r"D:\LSQ\animations\mmpose"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("word")
    parser.add_argument("pkl", nargs="?", help="Uni-Sign pose file")
    parser.add_argument("--restore", action="store_true", help="put the ViTPose+ keypoints back")
    args = parser.parse_args()
    npz = os.path.join(MMPOSE_DIR, args.word + ".npz")
    backup = os.path.join(MMPOSE_DIR, args.word + "_vitpose.npz")

    if args.restore:
        if os.path.exists(backup):
            shutil.copyfile(backup, npz)
            print(f"{args.word}: ViTPose+ keypoints restored")
        return
    if not args.pkl:
        parser.error("give the Uni-Sign .pkl or --restore")

    # a file without "source" was written by extract_hamer_animics.py: keep it as the ViTPose+ one
    with np.load(npz) as current:
        if "source" not in current:
            shutil.copyfile(npz, backup)
    with np.load(backup) as base:
        size, fps, hand_depth = base["size"], base["fps"], base["hand_depth"]
        n_base = len(base["keypoints"])

    with open(args.pkl, "rb") as f:
        data = pickle.load(f)
    xy = np.asarray(data["keypoints"], np.float32)[:, 0] * size.astype(np.float32)
    score = np.asarray(data["scores"], np.float32)[:, 0]
    keypoints = np.concatenate([xy, score[..., None]], axis=-1)
    if len(keypoints) != n_base:
        print(f"  warning: {len(keypoints)} Uni-Sign frames, {n_base} ViTPose+ frames; the fit keeps the shortest")
    n = min(len(keypoints), n_base)
    np.savez_compressed(npz, keypoints=keypoints[:n], hand_depth=hand_depth[:n], size=size, fps=fps, source="rtmw")
    print(f"{args.word}: {n} frames of Uni-Sign RTMW keypoints -> {npz}")


if __name__ == "__main__":
    main()

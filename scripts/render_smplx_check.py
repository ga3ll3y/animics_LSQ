#!/usr/bin/env python3
"""
Front and side views of a SMPL-X fit (fit_smplx_signavatars.py) at a few
frames, to check the posture without opening the SignAvatars viewer: the 2D
error cannot show how far forward the arms are or how the back leans.

    python scripts/render_smplx_check.py gaelle_asl_1 156 300
    -> D:\\LSQ\\animations\\smplx\\gaelle_asl_1_check.png
"""
import argparse
import os
import pickle

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import smplx
import torch

from fit_smplx_signavatars import SMPLX_DIR, SMPLX_MODEL

BONES = [(0, 3), (3, 6), (6, 9), (9, 12), (12, 15), (12, 13), (12, 14), (13, 16), (14, 17),
         (16, 18), (18, 20), (17, 19), (19, 21)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("word")
    parser.add_argument("frames", nargs="+", type=int)
    args = parser.parse_args()

    with open(os.path.join(SMPLX_DIR, args.word + ".pkl"), "rb") as f:
        d = np.array(pickle.load(f)["smplx"], np.float32)[args.frames]
    model = smplx.SMPLX(SMPLX_MODEL, use_pca=False, flat_hand_mean=False, num_betas=10, batch_size=len(d))
    t = lambda a, b: torch.tensor(d[:, a:b])
    out = model(global_orient=t(0, 3), body_pose=t(3, 66), left_hand_pose=t(66, 111),
                right_hand_pose=t(111, 156), betas=t(159, 169), transl=t(179, 182))
    v, j = out.vertices.detach().numpy(), out.joints.detach().numpy()

    fig, ax = plt.subplots(len(d), 2, figsize=(10, 5 * len(d)), squeeze=False)
    # camera axes: x right, y down, z away from the camera
    for k, frame in enumerate(args.frames):
        for c, (a, b, name) in enumerate([(0, 1, "front (camera view)"), (2, 1, "side (camera on the left)")]):
            ax[k, c].scatter(v[k, ::3, a], v[k, ::3, b], s=0.3, c="gray")
            for p, q in BONES:
                ax[k, c].plot(j[k, [p, q], a], j[k, [p, q], b], "b-", lw=2)
            ax[k, c].invert_yaxis()
            ax[k, c].set_aspect("equal")
            ax[k, c].set_title(f"frame {frame}, {name}")
    plt.tight_layout()
    path = os.path.join(SMPLX_DIR, args.word + "_check.png")
    plt.savefig(path, dpi=70)
    print(path)


if __name__ == "__main__":
    main()

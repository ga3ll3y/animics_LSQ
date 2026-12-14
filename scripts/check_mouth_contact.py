#!/usr/bin/env python3
"""
Does the fitted avatar touch the mouth when the signer does?

On the frames where an index fingertip touches the mouth in the image
(MMPose keypoints, within MOUTH_CONTACT_2D shoulder widths, as in
compare_mediapipe_rtmpose.py), measures the 3D fingertip-mouth distance of:
  - MediaPipe world landmarks (what Animics animates from animics_json)
  - the SMPL-X fit of fit_smplx_signavatars.py
and its depth part (> 0: fingertip in front of the mouth, towards the camera).
A real contact is a few centimetres.

Run in DexAvatar's `dexavatar` env under WSL:
    python scripts/check_mouth_contact.py                 # every fitted word
    python scripts/check_mouth_contact.py a-2 abeille
"""
import argparse
import json
import os
import pickle

import numpy as np
import smplx
import torch

from fit_smplx_signavatars import FACE_LANDMARKS, MP_DIR, MMPOSE_DIR, SMPLX_DIR, SMPLX_MODEL, native

MOUTH_CONTACT_2D = 0.5  # shoulder widths, as compare_mediapipe_rtmpose.py
SCORE = 0.5
# MMPose (COCO-WholeBody): index fingertips, mouth corners (68-point face 48 and 54)
COCO_INDEX_TIP = {"left": 91 + 8, "right": 112 + 8}
COCO_MOUTH = [23 + 48, 23 + 54]
# SMPL-X: index fingertips, mouth corners
SMPLX_INDEX_TIP = {"left": 67, "right": 72}
SMPLX_MOUTH = [FACE_LANDMARKS + 48 - 17, FACE_LANDMARKS + 54 - 17]
# MediaPipe pose: index fingers (the pose model's, not the hand model's), mouth corners
MP_INDEX_TIP = {"left": 19, "right": 20}
MP_MOUTH = [9, 10]
REPORT = os.path.join(SMPLX_DIR, "mouth_contact.json")


def smplx_joints(word):
    with open(os.path.join(SMPLX_DIR, word + ".pkl"), "rb") as f:
        d = np.array(pickle.load(f)["smplx"], np.float32)
    model = smplx.SMPLX(SMPLX_MODEL, use_pca=False, flat_hand_mean=False, num_betas=10, batch_size=len(d))
    t = lambda a, b: torch.tensor(d[:, a:b])
    with torch.no_grad():
        out = model(global_orient=t(0, 3), body_pose=t(3, 66), left_hand_pose=t(66, 111),
                    right_hand_pose=t(111, 156), betas=t(159, 169), transl=t(179, 182))
    return out.joints.numpy()  # camera axes: x right, y down, z away from the camera


def check(word):
    k = np.load(os.path.join(MMPOSE_DIR, word + ".npz"))["keypoints"]
    with open(os.path.join(MP_DIR, word + ".json"), encoding="utf-8") as f:
        mp = json.load(f)["data"]
    j = smplx_joints(word)
    n = min(len(k), len(mp), len(j))

    stats = {"mediapipe": [], "smplx": []}
    for i in range(n):
        if k[i, 5, 2] < SCORE or k[i, 6, 2] < SCORE or min(k[i, COCO_MOUTH, 2]) < SCORE:
            continue
        shoulder = np.linalg.norm(k[i, 5, :2] - k[i, 6, :2])
        mouth_2d = k[i, COCO_MOUTH, :2].mean(axis=0)
        world = mp[i]["detectionsPose"]["worldLandmarks"]
        for side, tip in COCO_INDEX_TIP.items():
            if k[i, tip, 2] < SCORE or np.linalg.norm(k[i, tip, :2] - mouth_2d) / shoulder > MOUTH_CONTACT_2D:
                continue
            # SMPL-X, camera axes: depth part = mouth z - tip z (> 0: tip nearer the camera)
            m = j[i, SMPLX_MOUTH].mean(axis=0)
            p = j[i, SMPLX_INDEX_TIP[side]]
            stats["smplx"].append((np.linalg.norm(p - m), m[2] - p[2]))
            # MediaPipe world, stored with y and z negated (+z towards the camera)
            if world:
                w = np.array([[q["x"], q["y"], q["z"]] for q in world[0]])
                wm, wp = w[MP_MOUTH].mean(axis=0), w[MP_INDEX_TIP[side]]
                stats["mediapipe"].append((np.linalg.norm(wp - wm), wp[2] - wm[2]))

    result = {"contact_frames": len(stats["smplx"])}
    for name, v in stats.items():
        v = np.array(v)
        result[name] = ({"distance_m": round(float(np.median(v[:, 0])), 3),
                         "depth_m": round(float(np.median(v[:, 1])), 3)} if len(v) else None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="*")
    args = parser.parse_args()
    words = args.words or sorted(f[:-4] for f in os.listdir(SMPLX_DIR) if f.endswith(".pkl"))
    report = {}
    for word in words:
        report[word] = check(word)
        r = report[word]
        if r["contact_frames"]:
            print(f"{word:15s} {r['contact_frames']:4d} contact frames | MediaPipe {r['mediapipe']['distance_m']:.3f} m "
                  f"(depth {r['mediapipe']['depth_m']:+.3f}) | SMPL-X {r['smplx']['distance_m']:.3f} m "
                  f"(depth {r['smplx']['depth_m']:+.3f})", flush=True)
        else:
            print(f"{word:15s}    0 contact frames", flush=True)
    with open(REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"-> {REPORT}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Relax the hands of a fitted SMPL-X sequence while they are out of the video frame.

Out of the frame there are no reliable 2D keypoints: RTMW even puts the missing
hand's keypoints on the other hand, with low scores, and HaMeR and SMPLer-X only
see a piece of it, so the fit gives twisted wrists and broken fingers. A hand
is out of the frame when its body wrist is at the border of the image (bottom
7 %, or left/right 3 %) and its 21 keypoints score below 0.5 on average (the
fit's own hand threshold). A hand hidden by the other one in the middle of the
image is left as fitted.

There, the finger pose and the wrist rotation go to SMPL-X's relaxed hand
(hand pose 0 with flat_hand_mean=False, wrist in line with the forearm), with
0.25 s ramps in and out; arms and the rest of the body are kept.

The fitted file is saved once as {word}_fitted.pkl and the result always starts
from it, so the script can be run again with other settings.

Run with the Windows venv of animics_LSQ, after fit_smplx_signavatars.py:
    .venv\\Scripts\\python scripts\\fix_out_of_frame_hands.py gaelle_phrase_1 gaelle_phrase_2
    .venv\\Scripts\\python scripts\\fix_out_of_frame_hands.py gaelle_phrase_1 --undo
"""
import argparse
import os
import pickle
import shutil

import numpy as np

SMPLX_DIR = r"D:\LSQ_ANIMATIONS\smplx"
MMPOSE_DIR = r"D:\LSQ_ANIMATIONS\mmpose"
# SignAvatars layout: root 0:3, body 3:66 (21 joints), left hand 66:111, right hand 111:156
HANDS = {
    "left": dict(keypoints=slice(91, 112), body_wrist=9, hand_pose=slice(66, 111), wrist_pose=slice(60, 63)),
    "right": dict(keypoints=slice(112, 133), body_wrist=10, hand_pose=slice(111, 156), wrist_pose=slice(63, 66)),
}
HAND_KEYPOINT_SCORE = 0.5  # as fit_smplx_signavatars.py


def moving_average(x, k):
    pad = k // 2
    return np.convolve(np.pad(x, pad, mode="edge"), np.ones(k) / k, mode="valid")[: len(x)]


def out_of_frame(keypoints, size, side):
    w, h = size
    hand = HANDS[side]
    wrist = keypoints[:, hand["body_wrist"], :2]
    border = (wrist[:, 1] > 0.93 * h) | (wrist[:, 0] < 0.03 * w) | (wrist[:, 0] > 0.97 * w)
    weak = keypoints[:, hand["keypoints"], 2].mean(1) < HAND_KEYPOINT_SCORE
    out = (border & weak).astype(np.float32)
    # one or two frames in or out are flicker of the detector, not the hand moving
    return (moving_average(out, 5) > 0.5).astype(np.float32)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="+")
    parser.add_argument("--ramp", type=float, default=0.25, help="seconds to go to and from the relaxed hand")
    parser.add_argument("--undo", action="store_true", help="put the fitted sequence back")
    args = parser.parse_args()

    for word in args.words:
        pkl = os.path.join(SMPLX_DIR, word + ".pkl")
        fitted = os.path.join(SMPLX_DIR, word + "_fitted.pkl")
        if args.undo:
            if os.path.exists(fitted):
                shutil.copyfile(fitted, pkl)
                print(f"{word}: fitted hands put back")
            continue
        with open(pkl, "rb") as f:
            current = pickle.load(f)
        # a file without "hands_relaxed" comes from the fit (maybe a new one): it becomes the fitted one
        if "hands_relaxed" not in current or not os.path.exists(fitted):
            shutil.copyfile(pkl, fitted)
        with open(fitted, "rb") as f:
            data = pickle.load(f)
        pose = np.array(data["smplx"], np.float64)
        fps = float(data.get("fps", 30.0))
        kp = np.load(os.path.join(MMPOSE_DIR, word + ".npz"))
        keypoints, size = kp["keypoints"], tuple(int(v) for v in kp["size"])
        n = min(len(pose), len(keypoints))

        k = max(1, int(round(args.ramp * fps))) | 1
        report = []
        for side, hand in HANDS.items():
            out = np.zeros(len(pose), np.float32)
            out[:n] = out_of_frame(keypoints[:n], size, side)
            if n < len(pose):
                out[n:] = out[n - 1]
            # 0 = as fitted, 1 = relaxed; scaling an axis-angle towards 0 turns it towards the rest rotation
            a = np.clip(moving_average(out, k), 0, 1)[:, None]
            pose[:, hand["hand_pose"]] *= 1 - a
            pose[:, hand["wrist_pose"]] *= 1 - a
            report.append(f"{side} {100 * out.mean():.0f} %")
        data["smplx"] = pose.astype(np.asarray(data["smplx"]).dtype)
        # plain Python types: a numpy 2 pickle does not load in the numpy 1 envs (signavatars, dexavatar)
        data = {key: v.tolist() if isinstance(v, (np.ndarray, np.generic)) else v for key, v in data.items()}
        data["hands_relaxed"] = {"ramp": args.ramp}
        with open(pkl, "wb") as f:
            pickle.dump(data, f)
        print(f"{word}: hands relaxed out of the frame ({', '.join(report)} of the frames) -> {pkl}")


if __name__ == "__main__":
    main()

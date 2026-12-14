#!/usr/bin/env python3
"""
Compare the HaMeR (MANO) hands computed by DexAvatar with the MediaPipe hands
used by Animics, both against RTMPose as the 2D reference.

DexAvatar keeps 1 frame out of `stride` (6 fps), so the comparison is made on
those frames only, for both HaMeR and MediaPipe. It reuses:
  - D:\\LSQ_ANIMATIONS\\animics_json\\{word}.json   (extract_lsq_animics.py)
  - D:\\LSQ_ANIMATIONS\\rtmpose\\{word}.npz          (compare_mediapipe_rtmpose.py)
  - DexAvatar/outputs/LSQ_{word}/hamer/hamer.pkl    (DexAvatar step 4/7)

HaMeR's left/right comes from the ViTPose whole-body hand slot it was cropped
from, so a "wrong label" is a hand drawn from the other hand's slot.

Per word and per hand, for each method: missed %, wrong label %, median 2D
error (in hand sizes, as in compare_mediapipe_rtmpose.py), and on the frames
where both methods found the hand with the right label, how often HaMeR is the
closer one. Writes RTM_DIR/report_hamer.json and, per word, an image of the
frame where MediaPipe is worst (MediaPipe red, HaMeR blue, RTMPose green).

Run in the Uni-Sign conda env (needs torch to read hamer.pkl):
    python compare_hamer_rtmpose.py                 # every word DexAvatar ran
    python compare_hamer_rtmpose.py a-cote-de air
"""
import argparse
import io
import json
import os
import pickle
import re

import cv2
import numpy as np

from compare_mediapipe_rtmpose import (HAND_CONNECTIONS, HAND_SCORE, JSON_DIR, LSQ_VIDEOS_DIR,
                                       RTM_DIR, RTM_HANDS, extract_rtm, inside, read_frames, to_px)

DEXAVATAR_OUT = r"C:\Users\orily\OneDrive\Documents\GitHub\DexAvatar\outputs"
# A hand is matched when its mean joint distance is below this many hand sizes
MATCH = 1.5


def load_hamer(word):
    """{video frame index: [(is_right, (21, 2) pixels)]}, and the frames HaMeR ran on."""
    import torch
    # hamer.pkl holds CUDA tensors; load them on the CPU
    torch.storage._load_from_bytes = lambda b: torch.load(io.BytesIO(b), map_location="cpu")

    out_dir = os.path.join(DEXAVATAR_OUT, "LSQ_" + word)
    with open(os.path.join(out_dir, "pipeline.log"), encoding="utf-8", errors="replace") as f:
        log = f.read()
    m = re.search(r"source fps=([\d.]+), source frames=(\d+), kept=(\d+), effective fps=([\d.]+)", log)
    stride = round(float(m.group(1)) / float(m.group(4)))
    kept = int(m.group(3))

    with open(os.path.join(out_dir, "hamer", "hamer.pkl"), "rb") as f:
        results = pickle.load(f)
    hands = {}
    for name, (out, box_center, box_size, right, _) in results.items():
        k = int(re.search(r"_(\d+)\.", name).group(1))  # low_{k}.png, k from 1
        kp = out["pred_keypoints_2d"].numpy()  # crop coordinates, [-0.5, 0.5]
        c, s, r = box_center.numpy(), box_size.numpy(), right.numpy()
        pts = np.empty_like(kp)
        # left hands are run on the mirrored crop
        pts[..., 0] = c[:, None, 0] + (2 * r[:, None] - 1) * kp[..., 0] * s[:, None]
        pts[..., 1] = c[:, None, 1] + kp[..., 1] * s[:, None]
        hands[(k - 1) * stride] = [(bool(r[j]), pts[j]) for j in range(len(r))]
    frames = [(k - 1) * stride for k in range(1, kept + 1)]
    return hands, frames


def match(candidates, ref, hand_size):
    """(label, error, points) of the closest candidate landing on ref, or None."""
    best = None
    for label, pts in candidates:
        err = float(np.linalg.norm(pts - ref, axis=1).mean() / hand_size)
        if err < MATCH and (best is None or err < best[1]):
            best = (label, err, pts)
    return best


def compare(mp_frames, rtm_k, rtm_s, size, hamer, frames):
    methods = ("mediapipe", "hamer")
    stats = {side: {"visible": 0, "hamer_closer": 0, "paired": 0,
                    **{m: {"missed": 0, "wrong_label": 0, "error": [], "paired_error": []} for m in methods}}
             for side in RTM_HANDS}
    worst = (-1.0, None, None)
    for i in frames:
        if i >= len(mp_frames) or i >= len(rtm_k):
            continue
        k, s = rtm_k[i], rtm_s[i]
        f = mp_frames[i]
        mp_hands = [(h[0]["categoryName"] == "Right", to_px(lm, size))
                    for h, lm in zip(f["detectionsHands"]["handednesses"], f["detectionsHands"]["landmarks"])]
        # Animics keeps one MediaPipe hand per label, the last one wins
        mp_kept = {}
        for is_right, pts in mp_hands:
            mp_kept[is_right] = pts
        candidates = {"mediapipe": mp_hands, "hamer": hamer.get(i, [])}

        for side, sl in RTM_HANDS.items():
            ref = k[sl]
            if not (s[sl].mean() > HAND_SCORE and all(inside(p, size) for p in ref)):
                continue
            h = stats[side]
            h["visible"] += 1
            hand_size = np.linalg.norm(ref[0] - ref[9]) or 1.0
            expected = side == "right"
            ok = {}
            for m in methods:
                found = match(candidates[m], ref, hand_size)
                if found is None:
                    h[m]["missed"] += 1
                    continue
                label, err, pts = found
                h[m]["error"].append(err)
                if label != expected:
                    h[m]["wrong_label"] += 1
                elif m == "mediapipe" and mp_kept.get(label) is not pts:
                    h[m]["missed"] += 1  # overwritten by another hand with the same label
                else:
                    ok[m] = err
            if len(ok) == 2:
                h["paired"] += 1
                h["hamer_closer"] += ok["hamer"] < ok["mediapipe"]
                for m in methods:
                    h[m]["paired_error"].append(ok[m])
            badness = ok.get("mediapipe", 3.0)
            if badness > worst[0]:
                worst = (badness, i, side)

    result = {"frames_compared": len([i for i in frames if i < len(mp_frames)]), "hands": {}}
    med = lambda v: round(float(np.median(v)), 3) if v else None
    for side, h in stats.items():
        v = h["visible"]
        pct = lambda n: round(100 * n / v, 1) if v else None
        result["hands"][side] = {
            "visible_frames": v,
            **{m: {"usable_pct": pct(v - h[m]["missed"] - h[m]["wrong_label"]),
                   "missed_pct": pct(h[m]["missed"]),
                   "wrong_label_pct": pct(h[m]["wrong_label"]),
                   "error_median": med(h[m]["error"]),
                   "paired_error_median": med(h[m]["paired_error"])} for m in methods},
            "paired_frames": h["paired"],
            "hamer_closer_pct": round(100 * h["hamer_closer"] / h["paired"], 1) if h["paired"] else None,
        }
    return result, worst


def draw_worst(word, video_path, mp_frames, rtm_k, size, hamer, worst):
    _, index, side = worst
    if index is None:
        return None
    frame = next(f for i, f in enumerate(read_frames(video_path)) if i == index)
    ref = rtm_k[index][RTM_HANDS[side]]
    layers = [(ref, (0, 200, 0))]
    layers += [(to_px(lm, size), (0, 0, 230)) for lm in mp_frames[index]["detectionsHands"]["landmarks"]]
    layers += [(pts, (230, 120, 0)) for _, pts in hamer.get(index, [])]
    for pts, color in layers:
        for a, b in HAND_CONNECTIONS:
            cv2.line(frame, tuple(map(int, pts[a])), tuple(map(int, pts[b])), color, 3)
    c = ref.mean(axis=0)
    half = int(max(np.ptp(ref, axis=0).max() * 2.5, 250))
    x0, y0 = max(int(c[0]) - half, 0), max(int(c[1]) - half, 0)
    crop = frame[y0:int(c[1]) + half, x0:int(c[0]) + half]
    cv2.putText(crop, f"{word}  frame {index}  {side} hand", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    path = os.path.join(RTM_DIR, f"{word}_hamer.jpg")
    cv2.imwrite(path, crop)
    return os.path.basename(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="*", help="words to compare (default: every LSQ word DexAvatar ran)")
    args = parser.parse_args()
    words = args.words or sorted(
        d[4:] for d in os.listdir(DEXAVATAR_OUT)
        if d.startswith("LSQ_") and os.path.exists(os.path.join(DEXAVATAR_OUT, d, "hamer", "hamer.pkl"))
        and os.path.exists(os.path.join(JSON_DIR, d[4:] + ".json")))

    report = {}
    for word in words:
        with open(os.path.join(JSON_DIR, word + ".json"), encoding="utf-8") as f:
            mp = json.load(f)
        video_path = os.path.join(LSQ_VIDEOS_DIR, mp["video"])
        print(f"{word}...", flush=True)
        rtm_k, rtm_s, size = extract_rtm(word, video_path)
        hamer, frames = load_hamer(word)
        result, worst = compare(mp["data"], rtm_k, rtm_s, size, hamer, frames)
        result["worst_image"] = draw_worst(word, video_path, mp["data"], rtm_k, size, hamer, worst)
        report[word] = result
        print(f"  {json.dumps(result)}", flush=True)

    with open(os.path.join(RTM_DIR, "report_hamer.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nReport: {os.path.join(RTM_DIR, 'report_hamer.json')}")


if __name__ == "__main__":
    main()

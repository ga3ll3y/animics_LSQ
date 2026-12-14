#!/usr/bin/env python3
"""
Measure where MediaPipe fails on the LSQ videos, using RTMPose whole-body
(RTMW, 133 COCO-WholeBody keypoints, the estimator of the Uni-Sign repo) as
the 2D reference.

For each word extracted by extract_lsq_animics.py:
  1. runs RTMPose on every frame of the same video (cached in RTM_DIR/{word}.npz)
  2. compares, frame by frame, with D:\\LSQ_ANIMATIONS\\animics_json\\{word}.json

What is measured matters for Animics, which builds the avatar from these data:
  - hands: missed by MediaPipe, labelled on the wrong side (Animics files a hand
    by its Left/Right label, src/Mediapipe.js processLandmarks), or detected but
    dropped by Animics because the pose wrist visibility is <= 0.4
    (src/Editor.js createBodyAnimationFromWorldLandmarks)
  - 2D distance between MediaPipe and RTMPose, for arms and hand joints
  - face / pose detection rate
  - depth: on frames where an index fingertip touches the mouth in the image,
    how far it is from the mouth in MediaPipe's 3D world landmarks (what
    Animics animates). RTMPose is 2D, so this checks MediaPipe against itself

Writes RTM_DIR/report.json and, per word, an image of the frame where the
signing hand is worst (MediaPipe in red, RTMPose in green).

Run in the Uni-Sign conda env (rtmlib + onnxruntime):
    python compare_mediapipe_rtmpose.py                 # every extracted word
    python compare_mediapipe_rtmpose.py abeille aller
"""
import argparse
import json
import os

import cv2
import numpy as np

LSQ_VIDEOS_DIR = r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\videos"
JSON_DIR = r"D:\LSQ_ANIMATIONS\animics_json"
RTM_DIR = r"D:\LSQ_ANIMATIONS\rtmpose"

# RTMW scores are SimCC confidences (about 0-10), not probabilities. A hand is
# taken as visible when its mean score is above this and all of it is in the frame
HAND_SCORE = 4.0
# Animics ignores a MediaPipe hand when the pose wrist visibility is below this
ANIMICS_HAND_VISIBILITY = 0.4

# COCO-WholeBody indices (side = the signer's side)
RTM_HANDS = {"left": slice(91, 112), "right": slice(112, 133)}
RTM_ARM = {"left": [5, 7, 9], "right": [6, 8, 10]}   # shoulder, elbow, wrist
# MediaPipe pose indices for the same joints, and the wrist/pinky/index triplet
# Animics averages for hand visibility
MP_ARM = {"left": [11, 13, 15], "right": [12, 14, 16]}
MP_HAND_VIS = {"left": [15, 17, 19], "right": [16, 18, 20]}
MP_INDEX_TIP = {"left": 19, "right": 20}
MP_MOUTH = [9, 10]
# Fingertip at the mouth in the image: within this many shoulder widths
MOUTH_CONTACT_2D = 0.5
# MediaPipe hand and COCO-WholeBody hand share the same 21-joint order
HAND_CONNECTIONS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
                    (0, 9), (9, 10), (10, 11), (11, 12), (0, 13), (13, 14), (14, 15),
                    (15, 16), (0, 17), (17, 18), (18, 19), (19, 20), (5, 9), (9, 13), (13, 17)]


def read_frames(path):
    cap = cv2.VideoCapture(path)
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        yield frame
    cap.release()


def extract_rtm(word, video_path):
    """RTMPose keypoints in pixels (n, 133, 2) and scores (n, 133), cached."""
    cache = os.path.join(RTM_DIR, word + ".npz")
    if os.path.exists(cache):
        d = np.load(cache)
        return d["keypoints"], d["scores"], tuple(d["size"])

    from rtmlib import Wholebody
    if not hasattr(extract_rtm, "model"):
        extract_rtm.model = Wholebody(mode="performance", backend="onnxruntime", device="cpu")
    keypoints, scores, size = [], [], None
    for frame in read_frames(video_path):
        size = (frame.shape[1], frame.shape[0])
        k, s = extract_rtm.model(frame)
        if len(k) == 0:
            keypoints.append(np.full((133, 2), np.nan, np.float32))
            scores.append(np.zeros(133, np.float32))
            continue
        best = int(np.argmax(s.mean(axis=1)))  # the signer, if someone else is detected
        keypoints.append(k[best].astype(np.float32))
        scores.append(s[best].astype(np.float32))
    keypoints, scores = np.stack(keypoints), np.stack(scores)
    np.savez_compressed(cache, keypoints=keypoints, scores=scores, size=np.array(size))
    return keypoints, scores, size


def to_px(landmarks, size):
    return np.array([[p["x"] * size[0], p["y"] * size[1]] for p in landmarks], np.float32)


def inside(p, size):
    return 0 <= p[0] < size[0] and 0 <= p[1] < size[1]


def compare(word, mp_frames, rtm_k, rtm_s, size):
    n = min(len(mp_frames), len(rtm_k))
    stats = {
        "frames": n,
        "pose_detected": 0, "face_detected": 0,
        "arm_error": [],  # arm joints, in shoulder widths
        "mouth_3d": [],  # fingertip-mouth 3D distance (m) when touching in 2D
        "mouth_depth": [],  # its depth part (m), > 0 = fingertip in front of the mouth
    }
    hands = {side: {"visible": 0, "missed": 0, "wrong_label": 0, "dropped_by_animics": 0,
                    "used_by_animics": 0, "error": []} for side in RTM_HANDS}
    worst = (-1.0, None, None)  # (error, frame index, side)

    for i in range(n):
        f = mp_frames[i]
        k, s = rtm_k[i], rtm_s[i]
        shoulder_width = np.linalg.norm(k[5] - k[6]) or 1.0

        pose = f["detectionsPose"]["landmarks"]
        pose = to_px(pose[0], size) if pose else None
        pose_vis = [p["visibility"] for p in f["detectionsPose"]["landmarks"][0]] if pose is not None else None
        stats["pose_detected"] += pose is not None
        stats["face_detected"] += bool(f["detectionsFace"]["faceLandmarks"])

        if pose is not None:
            # World landmarks as saved by extract_lsq_animics.py: y and z
            # negated like Animics does, so +z points to the camera
            world = np.array([[p["x"], p["y"], p["z"]] for p in f["detectionsPose"]["worldLandmarks"][0]])
            mouth_2d = pose[MP_MOUTH].mean(axis=0)
            mouth_3d = world[MP_MOUTH].mean(axis=0)
            mp_shoulder_width = np.linalg.norm(pose[11] - pose[12]) or 1.0
            for tip in MP_INDEX_TIP.values():
                if np.linalg.norm(pose[tip] - mouth_2d) / mp_shoulder_width < MOUTH_CONTACT_2D:
                    stats["mouth_3d"].append(float(np.linalg.norm(world[tip] - mouth_3d)))
                    stats["mouth_depth"].append(float(world[tip][2] - mouth_3d[2]))

            for side in RTM_ARM:
                for r, m in zip(RTM_ARM[side], MP_ARM[side]):
                    if s[r] > HAND_SCORE and inside(k[r], size):
                        stats["arm_error"].append(float(np.linalg.norm(pose[m] - k[r]) / shoulder_width))

        # MediaPipe hands with their label; matched to the signer's hands by position
        mp_hands = [(h[0]["categoryName"], to_px(lm, size))
                    for h, lm in zip(f["detectionsHands"]["handednesses"], f["detectionsHands"]["landmarks"])]
        # Animics keeps one hand per label, the last one wins
        by_label = {}
        for label, pts in mp_hands:
            by_label[label] = pts

        for side, sl in RTM_HANDS.items():
            ref = k[sl]
            # the whole hand in the frame: hands cut by the bottom edge, on the
            # way to or from rest, are not something MediaPipe can be blamed for
            if not (s[sl].mean() > HAND_SCORE and all(inside(p, size) for p in ref)):
                continue
            h = hands[side]
            h["visible"] += 1
            hand_size = np.linalg.norm(ref[0] - ref[9]) or 1.0  # wrist to middle knuckle
            # the MediaPipe hand closest to this one, if any lands on it
            match = None
            for label, pts in mp_hands:
                err = float(np.linalg.norm(pts - ref, axis=1).mean() / hand_size)
                if err < 1.5 and (match is None or err < match[1]):
                    match = (label, err, pts)
            if match is None:
                h["missed"] += 1
                err = None
            else:
                label, err, pts = match
                h["error"].append(err)
                # Which Animics slot this hand ends up in, and is it kept?
                expected = "Left" if side == "left" else "Right"
                if label != expected:
                    h["wrong_label"] += 1
                elif by_label.get(label) is not pts:
                    h["missed"] += 1  # overwritten by another hand with the same label
                elif pose_vis is None or np.mean([pose_vis[j] for j in MP_HAND_VIS[side]]) <= ANIMICS_HAND_VISIBILITY:
                    h["dropped_by_animics"] += 1
                else:
                    h["used_by_animics"] += 1
            badness = 3.0 if err is None else err
            if badness > worst[0]:
                worst = (badness, i, side)

    arm = stats.pop("arm_error")
    result = {
        "frames": n,
        "pose_detected_pct": round(100 * stats["pose_detected"] / n, 1),
        "face_detected_pct": round(100 * stats["face_detected"] / n, 1),
        "arm_error_median": round(float(np.median(arm)), 3) if arm else None,
        "mouth_contact_frames": len(stats["mouth_3d"]),
        "mouth_3d_distance_m": round(float(np.median(stats["mouth_3d"])), 3) if stats["mouth_3d"] else None,
        "mouth_depth_m": round(float(np.median(stats["mouth_depth"])), 3) if stats["mouth_depth"] else None,
        "hands": {},
    }
    for side, h in hands.items():
        v = h["visible"]
        result["hands"][side] = {
            "visible_frames": v,
            **{key + "_pct": round(100 * h[key] / v, 1) if v else None
               for key in ("used_by_animics", "missed", "wrong_label", "dropped_by_animics")},
            "error_median": round(float(np.median(h["error"])), 3) if h["error"] else None,
        }
    return result, worst


def draw_worst(word, video_path, mp_frames, rtm_k, size, worst):
    _, index, side = worst
    if index is None:
        return None
    frame = next(f for i, f in enumerate(read_frames(video_path)) if i == index)
    ref = rtm_k[index][RTM_HANDS[side]]
    for pts, color in [(ref, (0, 200, 0))] + [
            (to_px(lm, size), (0, 0, 230)) for lm in mp_frames[index]["detectionsHands"]["landmarks"]]:
        for a, b in HAND_CONNECTIONS:
            cv2.line(frame, tuple(map(int, pts[a])), tuple(map(int, pts[b])), color, 3)
    # Crop around the signer's hand
    c = ref.mean(axis=0)
    half = int(max(np.ptp(ref, axis=0).max() * 2.5, 250))
    x0, y0 = max(int(c[0]) - half, 0), max(int(c[1]) - half, 0)
    crop = frame[y0:int(c[1]) + half, x0:int(c[0]) + half]
    cv2.putText(crop, f"{word}  frame {index}  {side} hand", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    path = os.path.join(RTM_DIR, f"{word}_worst.jpg")
    cv2.imwrite(path, crop)
    return os.path.basename(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="*", help="words to compare (default: all extracted)")
    args = parser.parse_args()
    words = args.words or sorted(f[:-5] for f in os.listdir(JSON_DIR) if f.endswith(".json"))
    os.makedirs(RTM_DIR, exist_ok=True)

    report = {}
    for word in words:
        with open(os.path.join(JSON_DIR, word + ".json"), encoding="utf-8") as f:
            mp = json.load(f)
        video_path = os.path.join(LSQ_VIDEOS_DIR, mp["video"])
        print(f"{word}: RTMPose...", flush=True)
        rtm_k, rtm_s, size = extract_rtm(word, video_path)
        result, worst = compare(word, mp["data"], rtm_k, rtm_s, size)
        result["worst_image"] = draw_worst(word, video_path, mp["data"], rtm_k, size, worst)
        report[word] = result
        print(f"  {json.dumps(result)}", flush=True)

    with open(os.path.join(RTM_DIR, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nReport: {os.path.join(RTM_DIR, 'report.json')}")


if __name__ == "__main__":
    main()

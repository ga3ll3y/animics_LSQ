#!/usr/bin/env python3
"""
Extract MediaPipe data from LSQ videos in the format Animics imports.

Each output file is {"startTime", "endTime", "data": [frame, ...]} where each
frame is {"detectionsFace", "detectionsPose", "detectionsHands"}, i.e. the same
raw data Animics records when it processes a video in the browser
(see src/Mediapipe.js and the json branch of the loader in src/Editor.js).
Drag the resulting .json into Animics to build the avatar animation.

Usage:
    python extract_lsq_animics.py                  # first 10 distinct glosses
    python extract_lsq_animics.py abeille aller    # specific glosses
    python extract_lsq_animics.py --max 50
    python extract_lsq_animics.py --video C:\\Users\\orily\\Videos\\Gaelle_ASL_1.mp4
"""
import argparse
import csv
import json
import os

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

LSQ_VIDEOS_DIR = r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\videos"
LSQ_CSV = r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\index.csv"
MODELS_DIR = r"D:\LSQ_ANIMATIONS\models"
OUTPUT_DIR = r"D:\LSQ_ANIMATIONS\animics_json"

DECIMALS = 4  # Animics rounds to 4 decimals when it saves raw data too


def r(v):
    return round(float(v), DECIMALS)


def landmarks_to_json(landmarks, flip_yz=False, with_visibility=False):
    out = []
    for lm in landmarks:
        p = {"x": r(lm.x), "y": r(lm.y), "z": r(lm.z)}
        # Animics negates y and z of world landmarks when recording
        # (src/Mediapipe.js), and the saved raw data holds the flipped values
        if flip_yz:
            p["y"], p["z"] = -p["y"], -p["z"]
        if with_visibility:
            p["visibility"] = r(lm.visibility if lm.visibility is not None else 0)
        out.append(p)
    return out


def category_to_json(c):
    return {
        "index": c.index,
        "score": r(c.score),
        "categoryName": c.category_name,
        "displayName": c.display_name or "",
    }


class AnimicsExtractor:
    """Face + pose + hand landmarkers in VIDEO mode, as in the browser."""

    def __init__(self):
        # Timestamps must increase within a landmarker, so a fresh set is
        # created for each video
        self.face = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=os.path.join(MODELS_DIR, "face_landmarker.task")),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        ))
        self.pose = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=os.path.join(MODELS_DIR, "pose_landmarker_full.task")),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
        ))
        self.hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=os.path.join(MODELS_DIR, "hand_landmarker.task")),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
        ))

    def close(self):
        self.face.close()
        self.pose.close()
        self.hands.close()

    def process_frame(self, rgb, timestamp_ms, dt):
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        face = self.face.detect_for_video(image, timestamp_ms)
        pose = self.pose.detect_for_video(image, timestamp_ms)
        hands = self.hands.detect_for_video(image, timestamp_ms)

        detections_face = {
            "faceLandmarks": [landmarks_to_json(f) for f in face.face_landmarks],
            "faceBlendshapes": [
                {"categories": [category_to_json(c) for c in b], "headIndex": -1, "headName": ""}
                for b in (face.face_blendshapes or [])
            ],
            # THREE.Matrix4.fromArray expects column-major data, like the JS API returns
            "facialTransformationMatrixes": [
                {"rows": 4, "columns": 4, "data": [r(v) for v in m.flatten(order="F")]}
                for m in (face.facial_transformation_matrixes or [])
            ],
            "dt": dt,
        }
        detections_pose = {
            "landmarks": [landmarks_to_json(p, with_visibility=True) for p in pose.pose_landmarks],
            "worldLandmarks": [landmarks_to_json(p, flip_yz=True, with_visibility=True)
                               for p in pose.pose_world_landmarks],
            "dt": dt,
        }
        detections_hands = {
            "landmarks": [landmarks_to_json(h) for h in hands.hand_landmarks],
            "worldLandmarks": [landmarks_to_json(h, flip_yz=True) for h in hands.hand_world_landmarks],
            "handednesses": [[category_to_json(c) for c in h] for h in hands.handedness],
            "dt": dt,
        }
        return {
            "detectionsFace": detections_face,
            "detectionsPose": detections_pose,
            "detectionsHands": detections_hands,
        }

    def extract(self, video_path):
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return None
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        frame_ms = 1000.0 / fps

        frames = []
        idx = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            # dt is the time since the previous frame in ms (0 on the first
            # frame), as computed in src/Mediapipe.js
            dt = 0 if idx == 0 else round(frame_ms, 3)
            frames.append(self.process_frame(rgb, int(idx * frame_ms), dt))
            idx += 1
        cap.release()

        duration = idx / fps
        return {"startTime": 0, "endTime": round(duration, 3), "fps": fps, "data": frames}


def pick_videos(glosses=None, max_words=10):
    """First video of each gloss, either the requested glosses or the first N."""
    chosen = {}
    with open(LSQ_CSV, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            gloss = row.get("gloss", "").lower()
            if not gloss or not row.get("video_path") or gloss in chosen:
                continue
            if glosses and gloss not in glosses:
                continue
            chosen[gloss] = row
            if not glosses and len(chosen) >= max_words:
                break
    if glosses:
        missing = [g for g in glosses if g not in chosen]
        if missing:
            print(f"⚠️  Glosses not found in CSV: {', '.join(missing)}")
        return [chosen[g] for g in glosses if g in chosen]
    return list(chosen.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("glosses", nargs="*", help="glosses to extract (default: first --max glosses)")
    parser.add_argument("--max", type=int, default=10, help="number of glosses when none are given")
    parser.add_argument("--video", nargs="+", help="video files outside the LSQ corpus, named after the file")
    args = parser.parse_args()

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    if args.video:
        # An absolute path stays as is when joined to LSQ_VIDEOS_DIR
        rows = [{"gloss": os.path.splitext(os.path.basename(v))[0], "video_path": os.path.abspath(v)}
                for v in args.video]
    else:
        rows = pick_videos([g.lower() for g in args.glosses], args.max)

    print("=" * 70)
    print(f"LSQ → ANIMICS EXTRACTION ({len(rows)} words)")
    print("=" * 70)

    done, skipped, failed = 0, 0, 0
    for row in rows:
        gloss = row["gloss"].lower()
        output_file = os.path.join(OUTPUT_DIR, f"{gloss}.json")
        print(f"\n✓ {gloss}  ({row['video_path']})")

        if os.path.exists(output_file):
            print("  ⏭️  Already extracted")
            skipped += 1
            continue

        extractor = AnimicsExtractor()
        try:
            result = extractor.extract(os.path.join(LSQ_VIDEOS_DIR, row["video_path"]))
        finally:
            extractor.close()

        if not result:
            print("  ❌ Cannot open video")
            failed += 1
            continue

        result["gloss"] = gloss
        result["sample_id"] = row.get("sample_id", "")
        result["video"] = row["video_path"]

        # Temp file + rename: an interrupted run never leaves a truncated file
        tmp_file = output_file + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp_file, output_file)

        n = len(result["data"])
        with_pose = sum(bool(fr["detectionsPose"]["landmarks"]) for fr in result["data"])
        print(f"  ✅ {gloss}.json  {n} frames, {result['endTime']:.2f}s, pose {with_pose / max(n, 1):.0%}, "
              f"{os.path.getsize(output_file) / 1e6:.1f} MB")
        done += 1

    print("\n" + "=" * 70)
    print(f"Extracted: {done}   Already done: {skipped}   Failed: {failed}")
    print(f"Output: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()

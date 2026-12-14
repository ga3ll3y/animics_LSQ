#!/usr/bin/env python3
"""
Draw the hands of two Animics JSON files over the source video, to compare
them by eye: MediaPipe (animics_json) in red, HaMeR (animics_json_hamer) in
blue, each hand labelled with the side Animics files it under.

    python overlay_hands.py gaelle_asl_1
    -> D:\\LSQ\\animations\\test_mains\\gaelle_asl_1_overlay.mp4
"""
import argparse
import json
import os

import cv2

from compare_mediapipe_rtmpose import HAND_CONNECTIONS, JSON_DIR, LSQ_VIDEOS_DIR

HAMER_DIR = r"D:\LSQ\animations\animics_json_hamer"
OUTPUT_DIR = r"D:\LSQ\animations\test_mains"
LAYERS = [(JSON_DIR, (0, 0, 230), "MediaPipe"), (HAMER_DIR, (230, 120, 0), "HaMeR")]
MAX_WIDTH = 1280


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("word")
    args = parser.parse_args()

    data = []
    for folder, _, _ in LAYERS:
        with open(os.path.join(folder, args.word + ".json"), encoding="utf-8") as f:
            data.append(json.load(f))
    video = data[0]["video"]
    cap = cv2.VideoCapture(video if os.path.isabs(video) else os.path.join(LSQ_VIDEOS_DIR, video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    scale = min(1.0, MAX_WIDTH / width)
    size = (int(width * scale), int(height * scale))

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = os.path.join(OUTPUT_DIR, args.word + "_overlay.mp4")
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    i = 0
    while True:
        ok, frame = cap.read()
        if not ok or i >= len(data[0]["data"]):
            break
        frame = cv2.resize(frame, size)
        for (_, color, name), d in zip(LAYERS, data):
            hands = d["data"][i]["detectionsHands"]
            for lm, h in zip(hands["landmarks"], hands["handednesses"]):
                pts = [(int(p["x"] * size[0]), int(p["y"] * size[1])) for p in lm]
                for a, b in HAND_CONNECTIONS:
                    cv2.line(frame, pts[a], pts[b], color, 2)
                cv2.putText(frame, h[0]["categoryName"][0], (pts[0][0] - 10, pts[0][1] + 25),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
        for k, (_, color, name) in enumerate(LAYERS):
            cv2.putText(frame, name, (10, 30 + 30 * k), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        cv2.putText(frame, str(i), (size[0] - 80, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        out.write(frame)
        i += 1
    cap.release()
    out.release()
    print(path)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Run SMPLer-X (DexAvatar/SMPLer-X) on every frame of a video, to start the
SMPL-X fit of fit_smplx_signavatars.py from a real 3D estimate of the body
instead of a rest pose.

    D:\\LSQ_ANIMATIONS\\smplerx\\{word}\\images\\frame_{i}.jpg   the video frames, i from 0
    D:\\LSQ_ANIMATIONS\\smplerx\\{word}\\smplerx\\smplx\\frame_{i}.pkl
        global_orient, body_pose, hands, betas, ... per frame (a frame where
        nobody is detected has no file)

Run in DexAvatar's `smpler_x` env under WSL:
    python scripts/extract_smplerx.py gaelle_asl_1
"""
import argparse
import json
import os
import subprocess
import sys

import cv2


def native(path):
    """D:\\x\\y -> /mnt/d/x/y when running under WSL."""
    if os.name == "nt" or len(path) < 2 or path[1] != ":":
        return path
    return "/mnt/" + path[0].lower() + path[2:].replace("\\", "/")


LSQ_VIDEOS_DIR = native(r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\videos")
JSON_DIR = native(r"D:\LSQ_ANIMATIONS\animics_json")
SMPLERX_DIR = native(r"D:\LSQ_ANIMATIONS\smplerx")
SMPLERX_MAIN = native(r"C:\Users\orily\OneDrive\Documents\GitHub\References\DexAvatar\SMPLer-X\main")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="+")
    args = parser.parse_args()

    for word in args.words:
        with open(os.path.join(JSON_DIR, word + ".json"), encoding="utf-8") as f:
            video = json.load(f)["video"]
        video_path = native(video) if video[1:2] == ":" else os.path.join(LSQ_VIDEOS_DIR, video)
        out = os.path.join(SMPLERX_DIR, word)
        images = os.path.join(out, "images")
        os.makedirs(images, exist_ok=True)

        cap = cv2.VideoCapture(video_path)
        n = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            path = os.path.join(images, f"frame_{n}.jpg")
            if not os.path.exists(path):
                cv2.imwrite(path, frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
            n += 1
        cap.release()
        print(f"{word}: {n} frames -> {images}", flush=True)

        # as DexAvatar's script_smplerx.py, without rendering the meshes
        subprocess.run([sys.executable, "inference.py", "--num_gpus", "1", "--exp_name", "output",
                        "--pretrained_model", "smpler_x_h32", "--agora_benchmark", "agora_model",
                        "--img_path", images, "--output_folder", os.path.join(out, "smplerx"),
                        # one split: the images are divided by split_num
                        "--split_num", "1", "--cur_num", "0"],
                       cwd=SMPLERX_MAIN, check=True)
        done = len(os.listdir(os.path.join(out, "smplerx", "smplx")))
        print(f"{word}: SMPL-X for {done} of {n} frames -> {os.path.join(out, 'smplerx', 'smplx')}", flush=True)


if __name__ == "__main__":
    main()

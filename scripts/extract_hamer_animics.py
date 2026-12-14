#!/usr/bin/env python3
"""
Replace the MediaPipe hands of an Animics JSON with HaMeR (MANO) hands,
computed on every frame of the video.

compare_hamer_rtmpose.py showed HaMeR finds both hands and their side more
reliably than MediaPipe on two-handed signs, with closer finger positions.
This script runs HaMeR alone, without the slow SMPL-X fitting of DexAvatar:

  1. reads D:\\LSQ_ANIMATIONS\\animics_json\\{word}.json (extract_lsq_animics.py)
  2. per frame, ViTPose whole-body finds the hands inside the signer's box
     (taken from the MediaPipe pose, so no body detector is needed), and
     HaMeR regresses each hand, as in DexAvatar/hamer/demo.py
  3. writes D:\\LSQ_ANIMATIONS\\animics_json_hamer\\{word}.json, the same file
     with detectionsHands replaced, to drag into Animics like the original

Face and pose stay MediaPipe. A hand HaMeR does not find in a frame is left
out of that frame, and Animics keeps the previous pose of that hand.

The hand data follows what Animics reads (src/Mediapipe.js processLandmarks,
src/Editor.js computeQuatHand / computeQuatPhalange):
  - landmarks: image coordinates in [0, 1], z relative to the wrist in the
    same scale as x, like MediaPipe
  - worldLandmarks: metres, centred on the hand, camera axes with y and z
    negated as Animics does when recording
  - handednesses: the side of the ViTPose hand slot, "Left" = signer's left

Needs a GPU, and runs in DexAvatar's `dexavatar` env under WSL (the RTX 5070
is not supported by the torch builds of the Windows envs):
    wsl
    conda activate dexavatar
    cd /mnt/c/Users/orily/OneDrive/Documents/GitHub/animics_LSQ
    python scripts/extract_hamer_animics.py a-cote-de air aile
    python scripts/extract_hamer_animics.py            # every extracted word
"""
import argparse
import json
import os
import sys
import time


def native(path):
    """D:\\x\\y -> /mnt/d/x/y when running under WSL."""
    if os.name == "nt" or len(path) < 2 or path[1] != ":":
        return path
    return "/mnt/" + path[0].lower() + path[2:].replace("\\", "/")


LSQ_VIDEOS_DIR = native(r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\videos")
JSON_DIR = native(r"D:\LSQ_ANIMATIONS\animics_json")
OUTPUT_DIR = native(r"D:\LSQ_ANIMATIONS\animics_json_hamer")
# MMPose (ViTPose+ whole-body) keypoints per frame, (n, 133, 3) in pixels
MMPOSE_DIR = native(r"D:\LSQ_ANIMATIONS\mmpose")
HAMER_DIR = native(r"C:\Users\orily\OneDrive\Documents\GitHub\References\DexAvatar\hamer")

DECIMALS = 4
# As in hamer/demo.py: a ViTPose hand needs more than 3 keypoints above this
HAND_KEYPOINT_SCORE = 0.5
RESCALE_FACTOR = 2.0
# Margin around the MediaPipe pose landmarks for the signer's box
BOX_MARGIN = 0.15


def r(v):
    return round(float(v), DECIMALS)


class HamerHands:
    def __init__(self):
        # HaMeR and ViTPose load their checkpoints from paths relative to the
        # hamer folder
        os.chdir(HAMER_DIR)
        sys.path.insert(0, HAMER_DIR)
        import torch
        from hamer.datasets.vitdet_dataset import ViTDetDataset
        from hamer.models import DEFAULT_CHECKPOINT, load_hamer
        from vitpose_model import ViTPoseModel

        self.torch = torch
        self.dataset = ViTDetDataset
        self.device = torch.device("cuda")
        self.model, self.cfg = load_hamer(DEFAULT_CHECKPOINT)
        self.model = self.model.to(self.device).eval()
        self.vitpose = ViTPoseModel(self.device)

    def __call__(self, bgr, person_box):
        """[(is_right, (21, 2) pixels, (21, 3) metres)] for the hands found,
        and the MMPose (ViTPose+) whole-body keypoints (133, 3) or None."""
        import numpy as np
        rgb = bgr[:, :, ::-1]
        people = self.vitpose.predict_pose(rgb, [np.array([person_box + [1.0]], np.float32)])
        wholebody = people[0]["keypoints"] if people else None
        boxes, right = [], []
        for person in people[:1]:
            for is_right, keyp in ((0, person["keypoints"][-42:-21]), (1, person["keypoints"][-21:])):
                valid = keyp[:, 2] > HAND_KEYPOINT_SCORE
                if valid.sum() > 3:
                    boxes.append([keyp[valid, 0].min(), keyp[valid, 1].min(),
                                  keyp[valid, 0].max(), keyp[valid, 1].max()])
                    right.append(is_right)
        if not boxes:
            return [], wholebody

        data = self.dataset(self.cfg, bgr, np.array(boxes), np.array(right), rescale_factor=RESCALE_FACTOR)
        batch = self.torch.utils.data.default_collate([data[i] for i in range(len(data))])
        batch = {k: v.to(self.device) if hasattr(v, "to") else v for k, v in batch.items()}
        with self.torch.no_grad():
            out = self.model(batch)

        kp2d = out["pred_keypoints_2d"].cpu().numpy()  # crop coordinates, [-0.5, 0.5]
        kp3d = out["pred_keypoints_3d"].cpu().numpy()  # metres, camera axes
        scale = out["pred_cam"][:, 0].cpu().numpy()  # weak-perspective scale of the crop
        center = batch["box_center"].float().cpu().numpy()
        size = batch["box_size"].float().cpu().numpy()
        hands = []
        for j, is_right in enumerate(right):
            # left hands are run on the mirrored crop
            sign = 1.0 if is_right else -1.0
            px = np.stack([center[j, 0] + sign * kp2d[j, :, 0] * size[j],
                           center[j, 1] + kp2d[j, :, 1] * size[j]], axis=1)
            world = kp3d[j].copy()
            world[:, 0] *= sign
            # How far the hand is from the camera, from its size in the image:
            # with a focal length F in pixels, the MANO origin is at depth
            # 2 F / (box size x scale), as in hamer.utils.renderer.cam_crop_to_full,
            # and the wrist world[0, 2] further
            depth = (float(size[j] * scale[j]), float(world[0, 2]))
            hands.append((bool(is_right), px, world, depth))
        return hands, wholebody


def person_box(frame, width, height):
    """Signer's box [x0, y0, x1, y1] in pixels, from the MediaPipe pose."""
    pose = frame["detectionsPose"]["landmarks"]
    if not pose:
        return [0.0, 0.0, float(width), float(height)]
    xs = [min(max(p["x"], 0.0), 1.0) for p in pose[0]]
    ys = [min(max(p["y"], 0.0), 1.0) for p in pose[0]]
    mx, my = BOX_MARGIN * (max(xs) - min(xs)), BOX_MARGIN * (max(ys) - min(ys))
    return [max(min(xs) - mx, 0.0) * width, max(min(ys) - my, 0.0) * height,
            min(max(xs) + mx, 1.0) * width, min(max(ys) + my, 1.0) * height]


def hands_to_json(hands, width, height, dt):
    import numpy as np
    landmarks, world_landmarks, handednesses = [], [], []
    for is_right, px, world, _ in hands:
        # MediaPipe z: depth relative to the wrist, in the scale of x
        # (normalised by the image width). Pixels per metre from the hand itself
        spread_px = np.linalg.norm(px - px.mean(axis=0), axis=1).mean()
        spread_m = np.linalg.norm(world[:, :2] - world[:, :2].mean(axis=0), axis=1).mean() or 1.0
        z = (world[:, 2] - world[0, 2]) * (spread_px / spread_m) / width
        landmarks.append([{"x": r(p[0] / width), "y": r(p[1] / height), "z": r(zi)} for p, zi in zip(px, z)])
        # centred like MediaPipe's hand world landmarks, then y and z negated
        # as Animics stores them
        w = world - world.mean(axis=0)
        world_landmarks.append([{"x": r(p[0]), "y": r(-p[1]), "z": r(-p[2])} for p in w])
        name = "Right" if is_right else "Left"
        handednesses.append([{"index": int(is_right), "score": 1.0, "categoryName": name, "displayName": name}])
    return {"landmarks": landmarks, "worldLandmarks": world_landmarks, "handednesses": handednesses, "dt": dt}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="*", help="words to process (default: every word in animics_json)")
    parser.add_argument("--force", action="store_true", help="redo words already written")
    args = parser.parse_args()
    words = args.words or sorted(f[:-5] for f in os.listdir(JSON_DIR) if f.endswith(".json"))
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    import cv2
    import numpy as np
    hamer = None
    for word in words:
        output_file = os.path.join(OUTPUT_DIR, word + ".json")
        if os.path.exists(output_file) and not args.force:
            print(f"{word}: already done")
            continue
        with open(os.path.join(JSON_DIR, word + ".json"), encoding="utf-8") as f:
            data = json.load(f)
        if hamer is None:
            hamer = HamerHands()

        start = time.time()
        # "video" is relative to the LSQ corpus, or an absolute Windows path
        # for videos extracted with extract_lsq_animics.py --video
        video = data["video"]
        cap = cv2.VideoCapture(native(video) if video[1:2] == ":" else os.path.join(LSQ_VIDEOS_DIR, video))
        found = {"Left": 0, "Right": 0}
        wholebody, hand_depth = [], []
        n = 0
        for frame in data["data"]:
            ok, bgr = cap.read()
            if not ok:
                break
            height, width = bgr.shape[:2]
            hands, keypoints = hamer(bgr, person_box(frame, width, height))
            frame["detectionsHands"] = hands_to_json(hands, width, height, frame["detectionsHands"].get("dt", 0))
            # per hand (left, right): box size x scale in pixels, wrist depth
            # offset in metres; 0 when HaMeR did not find the hand
            depth = np.zeros((2, 2), np.float32)
            for is_right, _, _, d in hands:
                found["Right" if is_right else "Left"] += 1
                depth[int(is_right)] = d
            wholebody.append(keypoints if keypoints is not None else np.zeros((133, 3), np.float32))
            hand_depth.append(depth)
            n += 1
        cap.release()
        if n < len(data["data"]):
            print(f"  warning: the video has {n} frames, the JSON {len(data['data'])}; the rest keep MediaPipe hands")

        # The MMPose keypoints, for fit_smplx_signavatars.py
        os.makedirs(MMPOSE_DIR, exist_ok=True)
        np.savez_compressed(os.path.join(MMPOSE_DIR, word + ".npz"), keypoints=np.stack(wholebody).astype(np.float32),
                            hand_depth=np.stack(hand_depth), size=np.array([width, height]), fps=data.get("fps", 30))

        data["hands"] = "hamer"
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(data, f)
        print(f"{word}: {n} frames in {time.time() - start:.0f}s, "
              f"left hand in {found['Left']}, right hand in {found['Right']} -> {output_file}", flush=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Fit SMPL-X to a whole video at once, SignAvatars style, from MMPose keypoints,
and write it for the SignAvatars viewer and for Animics.

The fitting code of SignAvatars is not public, so this rebuilds the idea:
per-frame SMPL-X parameters optimised jointly over the sequence against 2D
keypoints, with 3D hand guidance and temporal smoothness, starting from
SMPLer-X and with DexAvatar's SignBPoser as body pose prior, as DexAvatar does
frame by frame. Inputs, made by extract_lsq_animics.py, extract_hamer_animics.py
and extract_smplerx.py:
  - D:\\LSQ_ANIMATIONS\\mmpose\\{word}.npz            MMPose ViTPose+ whole-body, 133 keypoints,
                                                    and HaMeR hand depths
  - D:\\LSQ_ANIMATIONS\\animics_json_hamer\\{word}.json HaMeR 3D hand joints (finger directions)
  - D:\\LSQ_ANIMATIONS\\animics_json\\{word}.json       MediaPipe 3D arms (depth of the arms)
  - D:\\LSQ_ANIMATIONS\\smplerx\\{word}\\               SMPLer-X per frame (optional, the start)

Losses, over all frames at once on the GPU:
  - 2D: projected SMPL-X joints vs MMPose body, face and hand keypoints,
    weighted by their score, robust to outliers (Geman-McClure)
  - 3D: arm bones vs MediaPipe world landmarks, finger bones vs HaMeR, wrist
    depth vs HaMeR; 2D alone cannot tell how far forward an arm or a hand is
  - smoothness: joint accelerations
  - priors: SignBPoser latent code near 0 (or, with --no-prior, hand-made
    ones), no elbow bent backwards, body shape near SMPLer-X's, no leaning
    back, elbows and wrists in front of the shoulders
The legs are kept at rest: they are rarely in the frame of a sign video.

Outputs:
  - D:\\LSQ_ANIMATIONS\\smplx\\{word}.pkl: {"smplx": (T, 182), "fps"} in the
    SignAvatars layout (root 3, body 63, left hand 45, right hand 45, jaw 3,
    betas 10, expression 10, translation 3), camera frame, flat_hand_mean=False,
    as SignAvatars/visualizer/examples/play_video_avatar.py reads it
  - D:\\LSQ_ANIMATIONS\\animics_json_smplx\\{word}.json: the MediaPipe JSON with
    pose and hands replaced by the fitted SMPL-X joints (face kept)
  - D:\\LSQ_ANIMATIONS\\smplx\\{word}_fit.mp4: fitted joints (blue) over the
    video with the MMPose keypoints (green)

Run in DexAvatar's `dexavatar` env under WSL:
    python scripts/fit_smplx_signavatars.py gaelle_asl_1
"""
import argparse
import json
import os
import pickle
import time

import numpy as np
import torch


def native(path):
    """D:\\x\\y -> /mnt/d/x/y when running under WSL."""
    if os.name == "nt" or len(path) < 2 or path[1] != ":":
        return path
    return "/mnt/" + path[0].lower() + path[2:].replace("\\", "/")


LSQ_VIDEOS_DIR = native(r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\videos")
MP_DIR = native(r"D:\LSQ_ANIMATIONS\animics_json")
HAMER_DIR = native(r"D:\LSQ_ANIMATIONS\animics_json_hamer")
MMPOSE_DIR = native(r"D:\LSQ_ANIMATIONS\mmpose")
SMPLX_DIR = native(r"D:\LSQ_ANIMATIONS\smplx")
ANIMICS_OUT_DIR = native(r"D:\LSQ_ANIMATIONS\animics_json_smplx")
SMPLX_MODEL = native(r"C:\Users\orily\OneDrive\Documents\GitHub\References\SignAvatars\common\utils\smplx\SMPLX_NEUTRAL.npz")
# SMPLer-X per-frame estimates (extract_smplerx.py), to start from
SMPLERX_DIR = native(r"D:\LSQ_ANIMATIONS\smplerx")
# SignBPoser: DexAvatar's VPoser-like body pose prior learnt on sign language
SIGNBPOSER_DIR = native(r"C:\Users\orily\OneDrive\Documents\GitHub\References\DexAvatar\dexavatar_fitting\smplifyx\signbposer")

# --- SMPL-X output joints (55 skeleton joints, then 5 face, 6 feet, 10
# fingertips, 51 face landmarks = 68-point face without its contour)
NOSE, REYE, LEYE, REAR, LEAR = 55, 56, 57, 58, 59
LBIGTOE, LHEEL, RBIGTOE, RHEEL = 60, 62, 63, 65
FACE_LANDMARKS = 76
# 21 hand joints in the MMPose / MediaPipe order: wrist, then thumb, index,
# middle, ring, pinky from base to tip
SMPLX_HAND = {
    "left": [20, 37, 38, 39, 66, 25, 26, 27, 67, 28, 29, 30, 68, 34, 35, 36, 69, 31, 32, 33, 70],
    "right": [21, 52, 53, 54, 71, 40, 41, 42, 72, 43, 44, 45, 73, 49, 50, 51, 74, 46, 47, 48, 75],
}
HAND_PARENT = [0, 1, 2, 3, 0, 5, 6, 7, 0, 9, 10, 11, 0, 13, 14, 15, 0, 17, 18, 19]  # of joints 1..20

# --- COCO-WholeBody (MMPose) -> SMPL-X, with a weight per keypoint
COCO_BODY = {0: NOSE, 1: LEYE, 2: REYE, 3: LEAR, 4: REAR, 5: 16, 6: 17, 7: 18, 8: 19, 9: 20, 10: 21, 11: 1, 12: 2}
COCO_BODY_WEIGHT = {11: 0.5, 12: 0.5}  # SMPL-X hips sit inside the pelvis, COCO hips on its sides
COCO_FACE = 23  # 68 face points; 17..67 are the SMPL-X face landmarks
COCO_HAND = {"left": 91, "right": 112}
KEYPOINT_SCORE = 0.3
HAND_KEYPOINT_SCORE = 0.5  # as HaMeR; below it the hand is usually out of view or hidden
# Keypoints closer to the image edge than this share of its size are ignored,
# whatever their score: MMPose puts joints that are out of the frame on its
# edge with a high score. Elbows below the frame, put on its bottom edge,
# made the upper arms look short, and the fit pointed them at the camera
EDGE_MARGIN = 0.02

# --- MediaPipe pose -> SMPL-X, for the 3D arm directions and the Animics pose
MP_ARM_BONES = [(11, 13, 16, 18), (13, 15, 18, 20), (12, 14, 17, 19), (14, 16, 19, 21), (11, 12, 16, 17)]
MP_FROM_SMPLX = {0: NOSE, 1: LEYE, 2: LEYE, 3: LEYE, 4: REYE, 5: REYE, 6: REYE, 7: LEAR, 8: REAR,
                 # mouth corners: 68-point face 54 (signer's left) and 48
                 9: FACE_LANDMARKS + 54 - 17, 10: FACE_LANDMARKS + 48 - 17,
                 11: 16, 12: 17, 13: 18, 14: 19, 15: 20, 16: 21,
                 17: 31, 18: 46, 19: 25, 20: 40, 21: 37, 22: 52,  # pinky, index, thumb bases
                 23: 1, 24: 2, 25: 4, 26: 5, 27: 7, 28: 8, 29: LHEEL, 30: RHEEL, 31: LBIGTOE, 32: RBIGTOE}

LEG_JOINTS = [1, 2, 4, 5, 7, 8, 10, 11]  # hips, knees, ankles, feet: kept at rest

# --- loss weights
# The face has 51 keypoints against 13 for the body: at 0.3 each they
# outweighed the body and pulled the head down between the shoulders
W_2D_BODY, W_2D_FACE, W_2D_HAND = 1.0, 0.05, 1.0
W_ARM_DIR, W_FINGER_DIR = 0.3, 0.5
# Wrist depth from HaMeR (the hand size in the image): 2D keypoints cannot tell
# how far forward a hand is, and the fit stretched the arms towards the camera.
# Robust within WRIST_DEPTH_SIGMA metres
W_WRIST_DEPTH, WRIST_DEPTH_SIGMA = 1.0, 0.1
W_ACCEL, W_POSE, W_HAND_POSE, W_ELBOW = 30.0, 1e-3, 1e-3, 1e-2
# With the hips out of the frame, nothing in the image holds the shape, the
# pelvis or the back: without these the fit bent the back ~25 degrees
# backwards and inflated the belly to match the shoulders
W_BETAS = 1.0
# pelvis -> neck along the camera's up. Signers lean towards the camera, not
# away from it: leaning forward is cheap, leaning back is not
W_UPRIGHT_FORWARD, W_UPRIGHT_BACK = 1.0, 10.0
W_SPINE = 0.1  # spine joints (body_pose rows 2, 5, 8) near rest
# neck, collars, head (rows 11, 12, 13, 14): without it the fit shrugged the
# shoulders and bent the neck to bring the face closer to them
W_NECK = 0.1
NECK_ROWS = [11, 12, 13, 14]
# Elbows and wrists stay in front of the shoulders: an arm out of the frame
# otherwise swings behind the back. In metres, with this much slack
W_BEHIND, BEHIND_SLACK = 1000.0, 0.05
SPINE_ROWS = [2, 5, 8]
# Geman-McClure scale, in shoulder widths: wide while the body is far from the
# keypoints (the loss saturates, and stops pulling, beyond a few sigmas), then
# narrow so a few wrong keypoints do not drag the fit
GMOF_SIGMA_WIDE, GMOF_SIGMA = 2.0, 0.3
# Rest pose with the arms down instead of SMPL-X's T-pose: shoulders rotated
# about z (body_pose columns 45:48 left shoulder, 48:51 right shoulder). The
# fit starts from it and the pose priors pull towards it: pulled towards the
# T-pose, elbows out of the frame rose to shoulder height and the arms
# stretched forward
ARMS_DOWN = {47: -1.2, 50: 1.2}
SHOULDER_ROWS = [15, 16]
W_SHOULDER = 0.02
# Elbows stay below the shoulders unless the keypoints say otherwise, in metres
W_ELBOW_UP = 100.0
# With SignBPoser, the body pose is decoded from a 33-d latent code per frame,
# kept near 0 (a likely signing pose). It replaces the hand-made pose priors
# above (rest pose, shoulders, spine, neck, raised elbows)
W_LATENT = 0.01


def load_inputs(word):
    with open(os.path.join(MP_DIR, word + ".json"), encoding="utf-8") as f:
        mp = json.load(f)
    with open(os.path.join(HAMER_DIR, word + ".json"), encoding="utf-8") as f:
        hamer = json.load(f)
    kp = np.load(os.path.join(MMPOSE_DIR, word + ".npz"))
    keypoints, size, fps = kp["keypoints"], tuple(int(v) for v in kp["size"]), float(kp["fps"])
    hand_depth = kp["hand_depth"] if "hand_depth" in kp else np.zeros((len(keypoints), 2, 2), np.float32)
    n = min(len(keypoints), len(mp["data"]), len(hamer["data"]))

    # MediaPipe arms: world landmarks back to camera axes (Animics negated y, z)
    arms = np.zeros((n, 33, 3), np.float32)
    arms_vis = np.zeros((n, 33), np.float32)
    for i, fr in enumerate(mp["data"][:n]):
        w = fr["detectionsPose"]["worldLandmarks"]
        if w:
            arms[i] = [[p["x"], -p["y"], -p["z"]] for p in w[0]]
            arms_vis[i] = [p.get("visibility", 1.0) for p in w[0]]

    # HaMeR hands, camera axes
    hands = {s: np.zeros((n, 21, 3), np.float32) for s in SMPLX_HAND}
    hands_ok = {s: np.zeros(n, np.float32) for s in SMPLX_HAND}
    for i, fr in enumerate(hamer["data"][:n]):
        h = fr["detectionsHands"]
        for c, w in zip(h["handednesses"], h["worldLandmarks"]):
            side = c[0]["categoryName"].lower()
            hands[side][i] = [[p["x"], -p["y"], -p["z"]] for p in w]
            hands_ok[side][i] = 1.0
    return mp, keypoints[:n], size, fps, arms, arms_vis, hands, hands_ok, hand_depth[:n]


def load_smplerx(word, n):
    """SMPLer-X rotations and shape per frame, or None if it was not run.
    A frame without a detection takes the nearest frame that has one."""
    folder = os.path.join(SMPLERX_DIR, word, "smplerx", "smplx")
    if not os.path.isdir(folder):
        return None
    found = {}
    for name in os.listdir(folder):
        with open(os.path.join(folder, name), "rb") as f:
            found[int(name.split("_")[-1].split(".")[0])] = pickle.load(f)
    if not found:
        return None
    have = np.array(sorted(found))
    keys = ("global_orient", "body_pose", "left_hand_pose", "right_hand_pose", "betas")
    init = {k: np.zeros((n, np.asarray(found[have[0]][k]).size), np.float32) for k in keys}
    for i in range(n):
        d = found[have[np.abs(have - i).argmin()]]
        for k in keys:
            init[k][i] = np.asarray(d[k]).reshape(-1)
    # SMPLer-X gives its rotations in camera axes (y down, z away), as the fit;
    # its translation belongs to its own virtual camera and is not used
    init["betas"] = init["betas"].mean(axis=0, keepdims=True)
    print(f"  SMPLer-X: {len(have)} of {n} frames", flush=True)
    return init


def load_signbposer(device):
    """DexAvatar's SignBPoser (as its test_bposer.load_signbposer), frozen."""
    import configparser
    import importlib.util
    ini = configparser.ConfigParser()
    ini.read(os.path.join(SIGNBPOSER_DIR, "TR00_signbposer.ini"))
    ps = ini["All"]
    spec = importlib.util.spec_from_file_location("signbposer", os.path.join(SIGNBPOSER_DIR, "signbposer.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    model = module.SignbPoser(num_neurons=int(ps["num_neurons"]), latentD=int(ps["latentD"]),
                              data_shape=json.loads(ps["data_shape"]))
    snapshot = os.path.join(SIGNBPOSER_DIR, "snapshots", os.path.basename(ps["best_model_fname"]))
    model.load_state_dict(torch.load(snapshot, map_location="cpu"))
    model = model.to(device).eval()
    for q in model.parameters():
        q.requires_grad_(False)
    return model


def gmof(x, sigma):
    x2 = x ** 2
    return sigma ** 2 * x2 / (sigma ** 2 + x2)


def unit(v):
    return v / (v.norm(dim=-1, keepdim=True) + 1e-8)


def back_lean(joints):
    """Median lean of pelvis -> neck from the camera's up, degrees, > 0 backwards."""
    back = unit(joints[:, 12] - joints[:, 0])
    return torch.rad2deg(torch.atan2(back[:, 2], -back[:, 1])).median().item()


class Fitter:
    def __init__(self, keypoints, size, arms, arms_vis, hands, hands_ok, hand_depth, focal, device,
                 init=None, prior=None):
        import smplx
        self.device = device
        self.n = n = len(keypoints)
        self.size = size
        self.focal = focal
        self.model = smplx.SMPLX(SMPLX_MODEL, use_pca=False, flat_hand_mean=False, num_betas=10,
                                 num_expression_coeffs=10, batch_size=n).to(device)
        t = lambda a: torch.tensor(np.asarray(a), dtype=torch.float32, device=device)

        # 2D targets: SMPL-X joint index, pixel target, weight (score x keypoint weight)
        src, dst, wts = [], [], []
        for c, j in COCO_BODY.items():
            src.append(j); dst.append(c); wts.append(W_2D_BODY * COCO_BODY_WEIGHT.get(c, 1.0))
        for k in range(17, 68):
            src.append(FACE_LANDMARKS + k - 17); dst.append(COCO_FACE + k); wts.append(W_2D_FACE)
        for side, first in COCO_HAND.items():
            for k, j in enumerate(SMPLX_HAND[side]):
                src.append(j); dst.append(first + k); wts.append(W_2D_HAND)
        self.src = torch.tensor(src, device=device)
        kp = keypoints[:, dst]
        threshold = np.array([HAND_KEYPOINT_SCORE if d >= 91 else KEYPOINT_SCORE for d in dst])
        mx, my = EDGE_MARGIN * size[0], EDGE_MARGIN * size[1]
        inside = ((kp[..., 0] > mx) & (kp[..., 0] < size[0] - mx) &
                  (kp[..., 1] > my) & (kp[..., 1] < size[1] - my))
        score = np.where((kp[..., 2] > threshold) & inside, kp[..., 2], 0.0)
        self.target = t(kp[..., :2])
        self.weight = t(score * np.array(wts)[None])
        self.is_hand = torch.tensor([d >= 91 for d in dst], device=device)

        # shoulder width in pixels, to express 2D errors in shoulder widths
        sh = np.linalg.norm(keypoints[:, 5, :2] - keypoints[:, 6, :2], axis=1)
        ok = (keypoints[:, 5, 2] > KEYPOINT_SCORE) & (keypoints[:, 6, 2] > KEYPOINT_SCORE)
        self.shoulder_px = float(np.median(sh[ok])) if ok.any() else size[0] / 4

        self.arms, self.arms_vis = t(arms), t(arms_vis)
        self.hands = {s: t(v) for s, v in hands.items()}
        self.hands_ok = {s: t(v) for s, v in hands_ok.items()}
        # wrist depth targets (n, 2) for the left and right wrists, 0 = unknown
        scale, offset = hand_depth[..., 0], hand_depth[..., 1]
        self.wrist_z = t(np.where(scale > 0, 2 * focal / np.maximum(scale, 1e-6) + offset, 0.0))

        # parameters; the body faces the camera: 180 degrees about x (camera y is down)
        p = lambda a: torch.nn.Parameter(t(a))
        self.transl = p(np.zeros((n, 3)))
        if init is None:
            body = np.zeros((n, 63))
            for col, v in ARMS_DOWN.items():
                body[:, col] = v
            init = {"global_orient": np.tile([np.pi, 0, 0], (n, 1)), "body_pose": body,
                    "left_hand_pose": np.zeros((n, 45)), "right_hand_pose": np.zeros((n, 45)),
                    "betas": np.zeros((1, 10))}
        self.global_orient = p(init["global_orient"])
        self.body_pose = p(init["body_pose"])
        self.rest_pose = t(init["body_pose"])
        self.left_hand_pose = p(init["left_hand_pose"])
        self.right_hand_pose = p(init["right_hand_pose"])
        self.betas = p(init["betas"])
        self.betas_init = t(init["betas"])
        leg = torch.ones(21, 3, device=device)
        leg[[j - 1 for j in LEG_JOINTS]] = 0
        self.body_mask = leg.reshape(1, 63)
        self.prior = prior
        if prior is not None:
            # the body pose becomes a latent code; start from the code of the initial pose
            with torch.no_grad():
                z = prior.encode(t(init["body_pose"])).mean
            self.latent = torch.nn.Parameter(z)
            self.pose_params = [self.latent]
        else:
            self.pose_params = [self.body_pose]

        # start with the model's shoulders on the MMPose shoulders, at the
        # depth where they are about 38 cm apart
        z0 = focal * 0.38 / self.shoulder_px
        mid = np.nanmedian(np.where(ok[:, None], (keypoints[:, 5, :2] + keypoints[:, 6, :2]) / 2, np.nan), axis=0)
        target = t([(mid[0] - size[0] / 2) * z0 / focal, (mid[1] - size[1] / 2) * z0 / focal, z0])
        with torch.no_grad():
            j = self.forward()
            self.transl += target - (j[:, 16] + j[:, 17]) / 2

    def forward(self):
        if self.prior is not None:
            pose = self.prior.decode(self.latent, output_type="aa").reshape(self.n, 63)
        else:
            pose = self.body_pose
        self.current_body_pose = pose * self.body_mask
        out = self.model(global_orient=self.global_orient, transl=self.transl,
                         body_pose=self.current_body_pose,
                         left_hand_pose=self.left_hand_pose, right_hand_pose=self.right_hand_pose,
                         betas=self.betas.expand(self.n, -1), return_verts=False)
        return out.joints

    def project(self, joints):
        z = joints[..., 2:3].clamp(min=0.1)
        c = torch.tensor([self.size[0] / 2, self.size[1] / 2], device=self.device)
        return joints[..., :2] / z * self.focal + c

    def losses(self, joints, hands, sigma):
        L = {}
        res = (self.project(joints[:, self.src]) - self.target).norm(dim=-1) / self.shoulder_px
        w = self.weight if hands else self.weight * (~self.is_hand)
        # divided by sigma^2 so the weight of the 2D term does not depend on sigma
        L["2d"] = (w * gmof(res, sigma)).sum() / self.n / sigma ** 2

        arm = 0
        for a, b, ja, jb in MP_ARM_BONES:
            cos = (unit(joints[:, jb] - joints[:, ja]) * unit(self.arms[:, b] - self.arms[:, a])).sum(-1)
            arm = arm + (torch.minimum(self.arms_vis[:, a], self.arms_vis[:, b]) * (1 - cos)).sum()
        L["arm_dir"] = W_ARM_DIR * arm / self.n
        known = (self.wrist_z > 0).float()
        dz = (joints[:, [20, 21], 2] - self.wrist_z) / WRIST_DEPTH_SIGMA
        L["wrist_depth"] = W_WRIST_DEPTH * (known * dz ** 2 / (1 + dz ** 2)).sum() / self.n

        if hands:
            fing = 0
            for side, idx in SMPLX_HAND.items():
                j = joints[:, idx]
                h = self.hands[side]
                child = list(range(1, 21))
                cos = (unit(j[:, child] - j[:, HAND_PARENT]) * unit(h[:, child] - h[:, HAND_PARENT])).sum(-1)
                fing = fing + (self.hands_ok[side][:, None] * (1 - cos)).sum()
            L["finger_dir"] = W_FINGER_DIR * fing / self.n

        acc = joints[2:, :76] - 2 * joints[1:-1, :76] + joints[:-2, :76]
        L["accel"] = W_ACCEL * (acc ** 2).sum() / self.n
        body_pose = self.current_body_pose
        if self.prior is not None:
            L["latent"] = W_LATENT * (self.latent ** 2).sum() / self.n
        else:
            from_rest = (body_pose - self.rest_pose) * self.body_mask
            L["pose"] = W_POSE * (from_rest ** 2).sum() / self.n
            L["shoulder"] = W_SHOULDER * (from_rest.reshape(self.n, 21, 3)[:, SHOULDER_ROWS] ** 2).sum() / self.n
            # camera y points down: an elbow above its shoulder has the smaller y
            raised = torch.relu(joints[:, [16, 17], 1] - joints[:, [18, 19], 1])
            L["elbow_up"] = W_ELBOW_UP * (raised ** 2).sum() / self.n
            rows = body_pose.reshape(self.n, 21, 3)
            L["spine"] = W_SPINE * (rows[:, SPINE_ROWS] ** 2).sum() / self.n
            L["neck"] = W_NECK * (rows[:, NECK_ROWS] ** 2).sum() / self.n
        L["hand_pose"] = W_HAND_POSE * (self.left_hand_pose ** 2 + self.right_hand_pose ** 2).sum() / self.n
        L["betas"] = W_BETAS * ((self.betas - self.betas_init) ** 2).sum()
        up = torch.tensor([0.0, -1.0, 0.0], device=self.device)  # camera y is down
        back = unit(joints[:, 12] - joints[:, 0])
        away = (back[:, 2] > 0).float()  # camera z points away: leaning back
        w_up = W_UPRIGHT_BACK * away + W_UPRIGHT_FORWARD * (1 - away)
        L["upright"] = (w_up * (1 - (back * up).sum(-1))).sum() / self.n
        # camera z points away from the camera: behind the shoulders = larger z
        shoulders_z = ((joints[:, 16, 2] + joints[:, 17, 2]) / 2)[:, None]
        behind = torch.relu(joints[:, [18, 19, 20, 21], 2] - shoulders_z - BEHIND_SLACK)
        L["behind"] = W_BEHIND * (behind ** 2).sum() / self.n
        # elbows bend one way only (body_pose 52: left elbow, 55: right elbow, as SMPLify)
        L["elbow"] = W_ELBOW * (torch.exp(body_pose[:, 52]) + torch.exp(-body_pose[:, 55])).sum() / self.n
        return L

    def run_stage(self, name, params, iters, lr, hands, sigma):
        opt = torch.optim.Adam(params, lr=lr)
        for it in range(iters):
            opt.zero_grad()
            joints = self.forward()
            L = self.losses(joints, hands, sigma)
            total = sum(L.values())
            total.backward()
            opt.step()
        print(f"  {name}: " + ", ".join(f"{k} {v.item():.4f}" for k, v in L.items())
              + f", back lean {back_lean(joints.detach()):.0f} deg, shoulders at "
              f"{((joints[:, 16, 2] + joints[:, 17, 2]) / 2).median().item():.2f} m", flush=True)

    def fit(self):
        body = [self.global_orient, self.transl, self.betas] + self.pose_params
        # the body stays where the previous stages put it: free, the hands
        # stage pushed it 20 cm back and stretched the arms to reach the hands
        hands = self.pose_params + [self.left_hand_pose, self.right_hand_pose]
        self.run_stage("placement", [self.global_orient, self.transl], 200, 0.02, False, GMOF_SIGMA_WIDE)
        self.run_stage("arms", body, 400, 0.02, False, GMOF_SIGMA_WIDE)
        self.run_stage("arms, refined", body, 300, 0.01, False, GMOF_SIGMA)
        self.run_stage("hands", hands, 700, 0.01, True, GMOF_SIGMA)
        with torch.no_grad():
            return self.forward()


def to_signavatars(f):
    n = f.n
    all_pose = np.zeros((n, 182), np.float32)
    g = lambda p: p.detach().cpu().numpy()
    all_pose[:, 0:3] = g(f.global_orient)
    all_pose[:, 3:66] = g(f.current_body_pose)
    all_pose[:, 66:111] = g(f.left_hand_pose)
    all_pose[:, 111:156] = g(f.right_hand_pose)
    all_pose[:, 159:169] = g(f.betas)
    all_pose[:, 179:182] = g(f.transl)
    return all_pose


def r(v):
    return round(float(v), 4)


def to_animics(mp, joints, f):
    """The MediaPipe JSON with pose and hands taken from the fitted joints."""
    width, height = f.size
    px = f.project(joints).cpu().numpy()
    j = joints.cpu().numpy()
    for i, fr in enumerate(mp["data"][:f.n]):
        pose = fr["detectionsPose"]
        vis = [p.get("visibility", 1.0) for p in pose["landmarks"][0]] if pose["landmarks"] else [1.0] * 33
        idx = [MP_FROM_SMPLX[k] for k in range(33)]
        hips = (j[i, 1] + j[i, 2]) / 2
        # MediaPipe z of image landmarks: depth relative to the hips, in the scale of x
        z = (j[i, idx, 2] - hips[2]) * f.focal / j[i, idx, 2] / width
        pose["landmarks"] = [[{"x": r(px[i, k, 0] / width), "y": r(px[i, k, 1] / height), "z": r(zk),
                               "visibility": r(v)} for k, zk, v in zip(idx, z, vis)]]
        pose["worldLandmarks"] = [[{"x": r(p[0]), "y": r(-p[1]), "z": r(-p[2]), "visibility": r(v)}
                                   for p, v in zip(j[i, idx] - hips, vis)]]
        hands = {"landmarks": [], "worldLandmarks": [], "handednesses": [], "dt": fr["detectionsHands"].get("dt", 0)}
        for side, hidx in SMPLX_HAND.items():
            # a hand MMPose did not see stays out, as it would with MediaPipe
            if f.weight[i, f.is_hand].reshape(2, 21)[0 if side == "left" else 1].sum() == 0:
                continue
            w = j[i, hidx]
            z = (w[:, 2] - w[0, 2]) * f.focal / w[0, 2] / width
            hands["landmarks"].append([{"x": r(px[i, k, 0] / width), "y": r(px[i, k, 1] / height), "z": r(zk)}
                                       for k, zk in zip(hidx, z)])
            c = w - w.mean(axis=0)
            hands["worldLandmarks"].append([{"x": r(p[0]), "y": r(-p[1]), "z": r(-p[2])} for p in c])
            name = side.capitalize()
            hands["handednesses"].append([{"index": int(side == "right"), "score": 1.0,
                                           "categoryName": name, "displayName": name}])
        fr["detectionsHands"] = hands
    mp["body"] = "smplx"
    return mp


def draw_fit(word, video_path, joints, f, keypoints):
    import cv2
    px = f.project(joints).cpu().numpy()
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    scale = min(1.0, 1280 / f.size[0])
    size = (int(f.size[0] * scale), int(f.size[1] * scale))
    path = os.path.join(SMPLX_DIR, word + "_fit.mp4")
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    bones = [(16, 18), (18, 20), (17, 19), (19, 21), (16, 17), (12, 15)]
    for side, idx in SMPLX_HAND.items():
        bones += [(idx[HAND_PARENT[c - 1]], idx[c]) for c in range(1, 21)]
    kp_bones = [(5, 7), (7, 9), (6, 8), (8, 10), (5, 6)]
    for first in COCO_HAND.values():
        kp_bones += [(first + HAND_PARENT[c - 1], first + c) for c in range(1, 21)]
    for i in range(f.n):
        ok, frame = cap.read()
        if not ok:
            break
        for a, b in kp_bones:
            if keypoints[i, a, 2] > KEYPOINT_SCORE and keypoints[i, b, 2] > KEYPOINT_SCORE:
                cv2.line(frame, tuple(map(int, keypoints[i, a, :2])), tuple(map(int, keypoints[i, b, :2])), (0, 200, 0), 5)
        for a, b in bones:
            cv2.line(frame, tuple(map(int, px[i, a])), tuple(map(int, px[i, b])), (230, 120, 0), 3)
        frame = cv2.resize(frame, size)
        cv2.putText(frame, "MMPose", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 0), 2)
        cv2.putText(frame, "SMPL-X fit", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (230, 120, 0), 2)
        out.write(frame)
    cap.release()
    out.release()
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="+")
    parser.add_argument("--focal", type=float, default=None,
                        help="focal length in pixels (default: a webcam, 70 degrees across the widest side)")
    parser.add_argument("--no-smplerx", action="store_true",
                        help="start from a rest pose even if extract_smplerx.py was run")
    parser.add_argument("--no-prior", action="store_true",
                        help="hand-made pose priors instead of SignBPoser")
    args = parser.parse_args()
    device = torch.device("cuda")
    os.makedirs(SMPLX_DIR, exist_ok=True)
    os.makedirs(ANIMICS_OUT_DIR, exist_ok=True)
    prior = None if args.no_prior else load_signbposer(device)

    for word in args.words:
        start = time.time()
        mp, keypoints, size, fps, arms, arms_vis, hands, hands_ok, hand_depth = load_inputs(word)
        focal = args.focal or float(max(size)) / 2 / np.tan(np.radians(35))
        print(f"{word}: {len(keypoints)} frames, {size[0]}x{size[1]}, focal {focal:.0f}px, "
              f"prior {'hand-made' if prior is None else 'SignBPoser'}", flush=True)
        init = None if args.no_smplerx else load_smplerx(word, len(keypoints))
        if init is None:
            print("  starting from a rest pose", flush=True)
        f = Fitter(keypoints, size, arms, arms_vis, hands, hands_ok, hand_depth, focal, device,
                   init=init, prior=prior)
        joints = f.fit()

        # how far the fitted joints land from the MMPose keypoints, in shoulder widths
        res = (f.project(joints[:, f.src]) - f.target).norm(dim=-1) / f.shoulder_px
        seen = f.weight > 0
        body, hand = seen & ~f.is_hand, seen & f.is_hand
        print(f"  2D error, median: body {res[body].median().item():.3f}, hands {res[hand].median().item():.3f} "
              f"shoulder widths", flush=True)
        # what the 2D error cannot show: lean of the back, shape, arms behind the body
        lean = back_lean(joints)
        # neck bend: pelvis -> neck against neck -> head
        neck = torch.rad2deg(torch.acos((unit(joints[:, 12] - joints[:, 0]) * unit(joints[:, 15] - joints[:, 12]))
                                        .sum(-1).clamp(-1, 1))).median().item()
        print(f"  neck bent {neck:.0f} deg from the back", flush=True)
        shoulders_z = (joints[:, 16, 2] + joints[:, 17, 2]) / 2
        behind = (joints[:, [20, 21], 2] > shoulders_z[:, None] + BEHIND_SLACK).float().mean().item()
        front = {s: 100 * (shoulders_z - joints[:, j, 2]).median().item() for s, j in (("left", 20), ("right", 21))}
        print(f"  back lean {lean:.0f} deg (> 0 backwards), largest |beta| {f.betas.abs().max().item():.2f}, "
              f"wrists behind the shoulders in {100 * behind:.0f}% of frames, in front of them by "
              f"{front['left']:.0f} cm (left) and {front['right']:.0f} cm (right), median", flush=True)

        with open(os.path.join(SMPLX_DIR, word + ".pkl"), "wb") as fh:
            pickle.dump({"smplx": to_signavatars(f).tolist(), "fps": fps, "focal": focal, "size": list(size)}, fh)
        with open(os.path.join(ANIMICS_OUT_DIR, word + ".json"), "w", encoding="utf-8") as fh:
            json.dump(to_animics(mp, joints, f), fh)
        video = mp["video"]
        video_path = native(video) if video[1:2] == ":" else os.path.join(LSQ_VIDEOS_DIR, video)
        draw_fit(word, video_path, joints, f, keypoints)
        print(f"  done in {time.time() - start:.0f}s -> {SMPLX_DIR}, {ANIMICS_OUT_DIR}", flush=True)


if __name__ == "__main__":
    main()

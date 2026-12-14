#!/usr/bin/env python3
"""
Video -> SMPL-X avatar (SignAvatars viewer) and Animics JSON, in one command.

Runs, for each word or video, the steps below in their own environments and
skips the ones already done (--force redoes them):
  1. MediaPipe, Windows venv of animics_LSQ    extract_lsq_animics.py
  2. HaMeR + MMPose, WSL `dexavatar` env        extract_hamer_animics.py
  3. SMPLer-X, WSL `smpler_x` env                extract_smplerx.py
  4. SMPL-X fit, WSL `dexavatar` env             fit_smplx_signavatars.py
     (with SignBPoser, from SMPLer-X)
  5. front/side check image                      render_smplx_check.py
With --unisign-pose [DIR], the fit uses the 2D keypoints extracted with Uni-Sign
(RTMW) instead of ViTPose+ (unisign_pose_to_mmpose.py): the .pkl named after
the word, or after the video of step 1 (a dictionary gloss: "f48e-abeille_01"
for a/abeille/f48e-abeille_01.mp4), anywhere under DIR; without DIR, the
Uni-Sign LSQ dictionary poses. Without the option, the ViTPose+ keypoints are
put back if an earlier run replaced them.

Outputs:
  D:\\LSQ\\animations\\smplx\\{word}.pkl            SignAvatars viewer (play_video_avatar.py)
  D:\\LSQ\\animations\\animics_json_smplx\\{word}.json  drag into Animics
  D:\\LSQ\\animations\\smplx\\{word}_fit.mp4        fit over the video
  D:\\LSQ\\animations\\smplx\\{word}_check.png      front and side views

Run from the animics_LSQ folder with its venv (Windows):
    .venv\\Scripts\\python scripts\\run_signavatars_pipeline.py abeille aller
    .venv\\Scripts\\python scripts\\run_signavatars_pipeline.py --video C:\\Users\\orily\\Videos\\Gaelle_ASL_1.mp4
    .venv\\Scripts\\python scripts\\run_signavatars_pipeline.py --video D:\\LSQ\\animations\\videos_gaelle\\gaelle_phrase_1.mp4 --unisign-pose D:\\LSQ\\animations\\unisign_pose
    .venv\\Scripts\\python scripts\\run_signavatars_pipeline.py abeille aller --unisign-pose
About 12 minutes for 15 s of video, most of it SMPLer-X.
"""
import argparse
import os
import subprocess
import sys
import time

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPTS)
# same folder seen from WSL (follows the repo if it moves: C:\...\Perso\animics_LSQ -> /mnt/c/.../Perso/animics_LSQ)
WSL_REPO = "/mnt/" + REPO[0].lower() + REPO[2:].replace("\\", "/")
JSON_DIR = r"D:\LSQ\animations\animics_json"
HAMER_JSON_DIR = r"D:\LSQ\animations\animics_json_hamer"
MMPOSE_DIR = r"D:\LSQ\animations\mmpose"
SMPLERX_DIR = r"D:\LSQ\animations\smplerx"
SMPLX_DIR = r"D:\LSQ\animations\smplx"
# RTMW poses of the LSQ dictionary, extracted for Uni-Sign: {split}\{letter}\{word}\{video name}.pkl
UNISIGN_DICT_POSE = r"C:\Users\orily\OneDrive\Documents\GitHub\LSQ\Uni-Sign\dataset\Mon_Dictionnaire_LSQ\pose_format"
# the frame at a third and two thirds of the video in the check image
CHECK_FRAMES = (1 / 3, 2 / 3)


def run_windows(script, *args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], cwd=REPO, env=env, check=True)


def run_wsl(conda_env, script, *args, cwd=WSL_REPO):
    quoted = " ".join("'" + a.replace("'", "'\\''") + "'" for a in args)
    command = (f"source ~/miniforge3/etc/profile.d/conda.sh && conda activate {conda_env} && "
               f"cd {cwd} && CUDA_VISIBLE_DEVICES=0 python {script} {quoted}")
    subprocess.run(["wsl", "-e", "bash", "-lc", command], check=True)


def frames_of(word):
    import json
    with open(os.path.join(JSON_DIR, word + ".json"), encoding="utf-8") as f:
        return len(json.load(f)["data"])


def find_unisign_pose(word, folder, index={}):
    """The Uni-Sign .pkl of a job: named after the word, or after the video step 1 used, anywhere under folder."""
    import json
    if folder not in index:
        index[folder] = {}
        for root, _, files in os.walk(folder):
            for name in files:
                if name.endswith(".pkl"):
                    index[folder].setdefault(name[:-4].lower(), os.path.join(root, name))
    with open(os.path.join(JSON_DIR, word + ".json"), encoding="utf-8") as f:
        video = json.load(f).get("video", "")
    names = [word, os.path.splitext(os.path.basename(video))[0].lower()]
    for name in names:
        if name in index[folder]:
            return index[folder][name]
    raise FileNotFoundError(f"no Uni-Sign pose for {word} under {folder} (looked for {', '.join(n + '.pkl' for n in names)})")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="*", help="LSQ glosses")
    parser.add_argument("--video", nargs="+", default=[], help="video files outside the LSQ corpus")
    parser.add_argument("--force", action="store_true", help="redo every step")
    parser.add_argument("--unisign-pose", metavar="DIR", nargs="?", const=UNISIGN_DICT_POSE,
                        help="fit on Uni-Sign RTMW keypoints instead of ViTPose+ (default DIR: the LSQ dictionary poses)")
    args = parser.parse_args()
    if not args.words and not args.video:
        parser.error("give LSQ glosses or --video files")

    # step 1 names a video after its file, lower case, as extract_lsq_animics.py
    jobs = [(w.lower(), None) for w in args.words]
    jobs += [(os.path.splitext(os.path.basename(v))[0].lower(), os.path.abspath(v)) for v in args.video]

    for word, video in jobs:
        start = time.time()
        print(f"\n===== {word} =====", flush=True)
        done = lambda path: os.path.exists(path) and not args.force

        if not done(os.path.join(JSON_DIR, word + ".json")):
            print("--- 1/5 MediaPipe", flush=True)
            if args.force and os.path.exists(os.path.join(JSON_DIR, word + ".json")):
                os.remove(os.path.join(JSON_DIR, word + ".json"))
            run_windows("extract_lsq_animics.py", *(["--video", video] if video else [word]))

        if not (done(os.path.join(HAMER_JSON_DIR, word + ".json")) and done(os.path.join(MMPOSE_DIR, word + ".npz"))):
            print("--- 2/5 HaMeR + MMPose", flush=True)
            run_wsl("dexavatar", "scripts/extract_hamer_animics.py", word, "--force")

        smplerx = os.path.join(SMPLERX_DIR, word, "smplerx", "smplx")
        if not (done(smplerx) and len(os.listdir(smplerx)) > 0):
            print("--- 3/5 SMPLer-X", flush=True)
            run_wsl("smpler_x", "scripts/extract_smplerx.py", word)

        if args.unisign_pose:
            print("--- 3b/5 Uni-Sign RTMW keypoints", flush=True)
            pkl = find_unisign_pose(word, args.unisign_pose)
            print(f"  {pkl}", flush=True)
            run_windows("unisign_pose_to_mmpose.py", word, pkl)
        else:
            run_windows("unisign_pose_to_mmpose.py", word, "--restore")

        print("--- 4/5 SMPL-X fit", flush=True)
        run_wsl("dexavatar", "scripts/fit_smplx_signavatars.py", word)

        print("--- 5/5 check image", flush=True)
        n = frames_of(word)
        run_wsl("dexavatar", "render_smplx_check.py", word, *[str(int(n * c)) for c in CHECK_FRAMES],
                cwd=WSL_REPO + "/scripts")
        print(f"{word}: done in {(time.time() - start) / 60:.0f} min -> {SMPLX_DIR}", flush=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Generate avatar animations from LSQ words, automatically, by driving Animics.

For each word, loads D:\\LSQ\\animations\\animics_json\\{word}.json (produced by
extract_lsq_animics.py) into Animics' keyframe editor, builds the animation on
the Eva avatar, and exports it. Also exports one animation chaining all words.

With --compare, also loads the 3D reconstructions of the same video that exist
(METHODS: D:\\LSQ\\animations\\dexavatar\\{word}.bvh from DexAvatar), and
exports, in D:\\LSQ\\animations\\compare, each of them alone and one animation
per word playing the MediaPipe version then each reconstruction.

Requires Animics served locally:  python -m http.server 8000   (repo root)

Usage:
    python generate_lsq_avatar.py                    # every extracted word
    python generate_lsq_avatar.py abeille aller      # these words, in order
    python generate_lsq_avatar.py --headed           # watch the browser
    python generate_lsq_avatar.py --compare --gap 1  # MediaPipe then DexAvatar
"""
import argparse
import json
import os
import sys

from playwright.sync_api import sync_playwright

ANIMICS_URL = "http://localhost:8000/"
# LSQ_JSON_DIR permet d'utiliser les JSON SMPL-X (animics_json_smplx) au lieu de MediaPipe
JSON_DIR = os.environ.get("LSQ_JSON_DIR", r"D:\LSQ\animations\animics_json")
OUTPUT_DIR = os.environ.get("LSQ_OUTPUT_DIR", r"D:\LSQ\animations\avatar")  # autre dossier pour un essai
DEXAVATAR_DIR = r"D:\LSQ\animations\dexavatar"
COMPARE_DIR = r"D:\LSQ\animations\compare"
DICTIONARY_DIR = r"D:\LSQ\animations"  # {letter}/animations.json, read by viewer.html
# Fake URL prefixes, answered from the matching folder
ROUTES = {"lsq_json/": JSON_DIR, "lsq_dexavatar/": DEXAVATAR_DIR}
# Compared animations, in the order they are chained
METHODS = {"mediapipe": "MediaPipe", "dexavatar": "DexAvatar"}

# DexAvatar BVH joints are SMPL-X names, which Animics' automap
# (src/retargeting.js, computeAutoBoneMap) would misread: SMPL-X
# "left_shoulder" is the upper arm and "left_foot" the toes. Renamed to the
# Mixamo names the automap knows.
SMPLX_TO_MIXAMO = {
    "pelvis": "Hips", "spine1": "Spine", "spine2": "Spine1", "spine3": "Spine2",
    "neck": "Neck", "head": "Head", "jaw": "Jaw",
    "left_eye_smplhf": "LeftEye", "right_eye_smplhf": "RightEye",
}
for side, Side in (("left", "Left"), ("right", "Right")):
    SMPLX_TO_MIXAMO.update({
        f"{side}_hip": f"{Side}UpLeg", f"{side}_knee": f"{Side}Leg",
        f"{side}_ankle": f"{Side}Foot", f"{side}_foot": f"{Side}ToeBase",
        f"{side}_collar": f"{Side}Shoulder", f"{side}_shoulder": f"{Side}Arm",
        f"{side}_elbow": f"{Side}ForeArm", f"{side}_wrist": f"{Side}Hand",
    })
    for finger in ("thumb", "index", "middle", "ring", "pinky"):
        for i in (1, 2, 3):
            SMPLX_TO_MIXAMO[f"{side}_{finger}{i}"] = f"{Side}Hand{finger.capitalize()}{i}"


# The LSQ videos frame the signer from the waist up, so DexAvatar guesses the
# legs; they are kept in rest pose, as in the MediaPipe animation
SMPLX_LEGS = {f"{side}_{j}" for side in ("left", "right") for j in ("hip", "knee", "ankle", "foot")}


def smplx_bvh_for_animics(text):
    """Renames the joints, and puts the root at hip height: DexAvatar writes it
    at the origin, and Animics scales the root motion by trg/src hip height
    (retargetPositionTrack), which gives NaN for a zero height. The root keeps
    only its sway around its mean position. Leg rotations are zeroed (see
    SMPLX_LEGS)."""
    lines = text.splitlines()
    offsets = {}
    joint = None
    root_offset_line = None
    motion_start = None
    channel = 0
    leg_channels = []
    for i, line in enumerate(lines):
        parts = line.split()
        if len(parts) == 2 and parts[0] in ("ROOT", "JOINT"):
            joint = parts[1]
            lines[i] = line.replace(joint, SMPLX_TO_MIXAMO.get(joint, joint))
        elif parts and parts[0] == "CHANNELS":
            n = int(parts[1])
            if joint in SMPLX_LEGS:
                leg_channels += [channel + k for k in range(n) if parts[2 + k].endswith("rotation")]
            channel += n
        elif parts and parts[0] == "OFFSET" and joint not in offsets:
            offsets[joint] = [float(v) for v in parts[1:4]]
            if root_offset_line is None:
                root_offset_line = i
        elif parts and parts[0] == "Frame" and parts[1] == "Time:":
            motion_start = i + 1
            break

    hip_height = -sum(offsets[j][1] for j in ("left_hip", "left_knee", "left_ankle", "left_foot"))
    lines[root_offset_line] = lines[root_offset_line].split("OFFSET")[0] + f"OFFSET 0.000000 {hip_height:.6f} 0.000000"

    # Root position minus its mean: removes DexAvatar's camera translation, keeps
    # the sway. Animics' BVHLoader adds the root OFFSET to it itself. The pelvis
    # tilt is kept: it balances the spine flexion, removing it bends Eva forward.
    frames = [line.split() for line in lines[motion_start:] if line.strip()]
    mean = [sum(float(f[k]) for f in frames) / len(frames) for k in range(3)]
    for f in frames:
        f[0:3] = [f"{float(f[k]) - mean[k]:.6f}" for k in range(3)]
        for k in leg_channels:
            f[k] = "0.000000"
    return "\n".join(lines[:motion_start] + [" ".join(f) for f in frames]) + "\n"

# Runs inside the page. Mirrors what Animics does on a file drop
# (Editor.loadFiles -> fileToAnimation -> loadAnimation -> buildAnimation),
# then binds the clip to a global animation like the insert dialog does.
PAGE_HELPERS = """
window.lsq = {
    editor() { return window.global.app.editor; },

    // MediaPipe .json or .bvh; fileToAnimation picks the parser from the
    // extension when the file has no type
    async load(route, word, ext, clipName = word) {
        const ed = this.editor();
        const text = await (await fetch('/' + route + encodeURIComponent(word) + ext)).text();
        const file = new File([text], clipName + ext, { type: ext === '.json' ? 'application/json' : '' });
        const data = await new Promise(resolve => ed.fileToAnimation(file, resolve));
        return ed.loadAnimation(data.name, data.animation, false); // only load, do not bind
    },

    // Creates a global animation named `name` containing the given loaded
    // clips one after the other, and returns its duration
    compose(name, clipNames, gap) {
        const ed = this.editor();
        ed.setGlobalAnimation(name);
        let t = 0;
        for (const clip of clipNames) {
            const bound = ed.bindAnimationToCharacter(clip, null, { startTime: t });
            if (!bound) { throw new Error('Cannot bind ' + clip); }
            t += bound.duration + gap;
        }
        return t - gap;
    },

    showAt(name, t) {
        const ed = this.editor();
        ed.setGlobalAnimation(name);
        ed.setTime(t, true);
        ed.gui.globalTimeline.setTime(t, true); // time shown in the timeline
    },
};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="*", help="words to generate, in order (default: all extracted)")
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    parser.add_argument("--gap", type=float, default=0.0, help="seconds between words in the sequence")
    parser.add_argument("--sequence-name", default="sequence", help="name of the chained animation")
    parser.add_argument("--compare", action="store_true",
                        help="per word, MediaPipe animation followed by the 3D reconstructions (in COMPARE_DIR)")
    args = parser.parse_args()

    words = [w.lower() for w in args.words] or sorted(
        f[:-5] for f in os.listdir(JSON_DIR) if f.endswith(".json"))
    missing = [w for w in words if not os.path.exists(os.path.join(JSON_DIR, w + ".json"))]
    if missing:
        sys.exit(f"❌ Not extracted yet: {', '.join(missing)}  (run extract_lsq_animics.py first)")
    if args.compare:
        no_bvh = [w for w in words if not methods_for(w)]
        if no_bvh:
            print(f"⚠️  No DexAvatar BVH, skipped: {', '.join(no_bvh)}")
            words = [w for w in words if w not in no_bvh]
        if not words:
            sys.exit("❌ Nothing to compare")

    output_dir = COMPARE_DIR if args.compare else OUTPUT_DIR
    os.makedirs(output_dir, exist_ok=True)
    print(f"Words ({len(words)}): {', '.join(words)}")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=not args.headed,
            # WebGL without a GPU in headless mode
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
        )
        page = browser.new_page(viewport={"width": 1600, "height": 900}, accept_downloads=True)
        page.on("pageerror", lambda e: print(f"  [page error] {e}"))

        def serve_from(prefix, folder):
            def serve(route):
                from urllib.parse import unquote
                path = os.path.join(folder, unquote(route.request.url.split(prefix, 1)[1]))
                if path.endswith(".bvh"):
                    with open(path, encoding="utf-8") as f:
                        route.fulfill(body=smplx_bvh_for_animics(f.read()), content_type="text/plain")
                else:
                    route.fulfill(path=path, content_type="text/plain")
            return serve

        for prefix, folder in ROUTES.items():
            page.route(f"**/{prefix}**", serve_from(prefix, folder))

        print("Starting Animics (keyframe mode)...")
        page.goto(ANIMICS_URL)
        page.click("#keyframe-project")
        page.wait_for_function(
            "() => window.global && window.global.app.editor && window.global.app.editor.currentAnimation",
            timeout=120_000)
        page.evaluate(PAGE_HELPERS)

        def export(global_name, file_base):
            """Export a global animation as GLB (web avatar) and BVHE (body + face)."""
            for kind, ext in (("GLB", "glb"), ("BVH extended", "bvhe")):
                with page.expect_download(timeout=120_000) as dl:
                    page.evaluate(
                        "([n, k, f]) => window.lsq.editor().export([n], k, true, f)",
                        [global_name, kind, file_base])
                out = os.path.join(output_dir, f"{file_base}.{ext}")
                dl.value.save_as(out)
            print(f"  ✅ {file_base}.glb / .bvhe")

        def screenshot(name, t, file_base):
            page.evaluate("([n, t]) => window.lsq.showAt(n, t)", [name, t])
            page.wait_for_timeout(300)
            page.screenshot(path=os.path.join(output_dir, f"{file_base}.png"))

        clip_names = []
        for word in words:
            print(f"\n✓ {word}")
            clip = page.evaluate("w => window.lsq.load('lsq_json/', w, '.json')", word)
            clip_names.append(clip)
            if args.compare:
                # MediaPipe then each 3D reconstruction available for the word,
                # plus each reconstruction alone for the viewer's buttons
                clips = {"mediapipe": clip}
                for method in methods_for(word):
                    clips[method] = page.evaluate("([r, w, n]) => window.lsq.load(r, w, '.bvh', n)",
                                                  [f"lsq_{method}/", word, f"{word}_{method}"])
                middles = {}  # mid-sign time of each version in the chained animation
                start = 0
                for method, c in clips.items():
                    d = page.evaluate("([n, c]) => window.lsq.compose(n, [c], 0)", [f"{word}_{method}", c])
                    if method != "mediapipe":
                        export(f"{word}_{method}", f"{word}_{method}")
                    print(f"  {METHODS[method]}: {d:.2f}s")
                    middles[method] = start + d / 2
                    start += d + args.gap
                page.evaluate("([n, c, g]) => window.lsq.compose(n, c, g)", [word, list(clips.values()), args.gap])
                export(word, word)
                # Mid-sign in each version, side by side in the output folder
                for method, t in middles.items():
                    screenshot(word, t, f"{word}_{method}")
                continue

            duration = page.evaluate("([n, c]) => window.lsq.compose(n, [c], 0)", [word, clip])
            print(f"  animation built: {duration:.2f}s")
            export(word, word)

            # Screenshot mid-sign to check the result at a glance
            screenshot(word, duration / 2, word)

        if args.compare:
            browser.close()
            link_dictionary_compare(words)
            print(f"\nOutput: {output_dir}")
            return

        if len(clip_names) > 1:
            print(f"\n✓ {args.sequence_name} ({len(clip_names)} words)")
            duration = page.evaluate("([n, c, g]) => window.lsq.compose(n, c, g)",
                                     [args.sequence_name, clip_names, args.gap])
            print(f"  animation built: {duration:.2f}s")
            export(args.sequence_name, args.sequence_name)

        browser.close()

    link_dictionary()
    print(f"\nOutput: {OUTPUT_DIR}")


def methods_for(word):
    """3D reconstruction methods with a BVH for this word."""
    return [m for m in METHODS if m != "mediapipe"
            and os.path.exists(os.path.join(ROUTES[f"lsq_{m}/"], word + ".bvh"))]


def link_dictionary_compare(words):
    """Record each reconstruction and the chained comparison in the
    dictionary, for viewer.html's version buttons."""
    folder = os.path.basename(COMPARE_DIR)
    link_dictionary(words, lambda w: {
        **{f"avatar_glb_{m}": f"{folder}/{w}_{m}.glb" for m in methods_for(w)},
        "avatar_glb_compare": f"{folder}/{w}.glb",
    })


def link_dictionary(words=None, fields=None):
    """Record each word's animation in the dictionary ({letter}/animations.json),
    so viewer.html shows the avatar on the matching gloss."""
    if words is None:
        words = sorted(f[:-4] for f in os.listdir(OUTPUT_DIR)
                       if f.endswith(".glb") and f[:-4] != "sequence")
    if fields is None:
        fields = lambda w: {"avatar_glb": f"{os.path.basename(OUTPUT_DIR)}/{w}.glb"}
    by_letter = {}
    for word in words:
        by_letter.setdefault(word[0], []).append(word)

    linked = 0
    for letter, letter_words in by_letter.items():
        path = os.path.join(DICTIONARY_DIR, letter, "animations.json")
        if not os.path.exists(path):
            print(f"⚠️  No dictionary file for '{letter}': {', '.join(letter_words)} not linked")
            continue
        with open(path, encoding="utf-8") as f:
            entries = json.load(f)
        for word in letter_words:
            if word not in entries:
                print(f"⚠️  '{word}' is not in the dictionary, not linked")
                continue
            entries[word].update(fields(word))
            linked += 1
        with open(path, "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)
    print(f"\n🔗 {linked} words linked to their animation in the dictionary")


if __name__ == "__main__":
    main()

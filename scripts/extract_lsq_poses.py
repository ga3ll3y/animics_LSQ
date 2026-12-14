#!/usr/bin/env python3
"""
Extract poses from LSQ video dataset using MediaPipe
Generate animation data from video frames
"""
import cv2
import mediapipe as mp
import json
import os
from pathlib import Path
from collections import defaultdict
import numpy as np

# Paths
LSQ_VIDEOS_DIR = r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\videos"
OUTPUT_DIR = r"D:\LSQ_ANIMATIONS\extracted_poses"
LSQ_CSV = r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\index.csv"

# Create output directory
os.makedirs(OUTPUT_DIR, exist_ok=True)

# MediaPipe setup
mp_pose = mp.solutions.pose
mp_hands = mp.solutions.hands
mp_face_mesh = mp.solutions.face_mesh

class PoseExtractor:
    def __init__(self):
        self.pose = mp_pose.Pose(
            static_image_mode=False,
            model_complexity=1,
            smooth_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        )
        self.hands = mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=2,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        )
        self.face_mesh = mp_face_mesh.FaceMesh(
            static_image_mode=False,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        )
    
    def extract_from_video(self, video_path):
        """Extract poses, hands, and facial landmarks from video"""
        if not os.path.exists(video_path):
            print(f"  ❌ File not found: {video_path}")
            return None
        
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            print(f"  ❌ Cannot open video: {video_path}")
            return None
        
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration = frame_count / fps if fps > 0 else 0
        
        frames_data = []
        frame_idx = 0
        
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break
            
            # Convert to RGB
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            
            # Extract poses
            pose_results = self.pose.process(rgb_frame)
            hands_results = self.hands.process(rgb_frame)
            face_results = self.face_mesh.process(rgb_frame)
            
            frame_data = {
                "frame": frame_idx,
                "timestamp": frame_idx / fps if fps > 0 else 0,
                "pose": None,
                "hands": None,
                "face": None
            }
            
            # Pose landmarks
            if pose_results.pose_landmarks:
                pose_data = []
                for lm in pose_results.pose_landmarks.landmark:
                    pose_data.append({
                        "x": float(lm.x),
                        "y": float(lm.y),
                        "z": float(lm.z),
                        "visibility": float(lm.visibility)
                    })
                frame_data["pose"] = pose_data
            
            # Hand landmarks
            # Keyed by handedness ("Left"/"Right" as reported by MediaPipe) so
            # each hand keeps a stable identity across frames
            if hands_results.multi_hand_landmarks:
                hands_data = {}
                for hand, handedness in zip(hands_results.multi_hand_landmarks,
                                            hands_results.multi_handedness):
                    label = handedness.classification[0].label
                    score = float(handedness.classification[0].score)
                    # Keep only the most confident detection per side
                    if label in hands_data and hands_data[label]["score"] >= score:
                        continue
                    hands_data[label] = {
                        "score": score,
                        "landmarks": [
                            {"x": float(lm.x), "y": float(lm.y), "z": float(lm.z)}
                            for lm in hand.landmark
                        ]
                    }
                frame_data["hands"] = hands_data
            
            # Face landmarks (simplified - just key points)
            if face_results.multi_face_landmarks:
                face_data = []
                for face in face_results.multi_face_landmarks:
                    # Get key facial points
                    key_points = [0, 1, 2, 5, 10, 33, 133, 152, 155, 158, 133, 263, 362, 398]
                    face_subset = []
                    for idx in key_points:
                        if idx < len(face.landmark):
                            lm = face.landmark[idx]
                            face_subset.append({
                                "index": idx,
                                "x": float(lm.x),
                                "y": float(lm.y),
                                "z": float(lm.z)
                            })
                    frame_data["face"] = face_subset
            
            frames_data.append(frame_data)
            frame_idx += 1
            
            if frame_idx % 30 == 0:
                print(f"    Processed {frame_idx} frames...")
        
        cap.release()
        
        return {
            "video_path": video_path,
            "fps": fps,
            "frame_count": frame_count,
            "duration": duration,
            "frames": frames_data
        }

def extract_lsq_poses(max_videos=10):
    """Extract poses from LSQ video dataset"""
    
    print("=" * 70)
    print("LSQ POSE EXTRACTION - TEST MODE")
    print("=" * 70)
    
    extractor = PoseExtractor()
    
    # Read CSV to get video mappings
    import csv
    videos_processed = 0
    videos_skipped = 0
    videos_failed = 0
    
    print(f"\nReading video list from: {LSQ_CSV}")
    
    with open(LSQ_CSV, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            if videos_processed >= max_videos:
                break
            
            gloss = row.get('gloss', '').lower()
            video_path = row.get('video_path', '')

            if not gloss or not video_path:
                continue

            full_video_path = os.path.join(LSQ_VIDEOS_DIR, video_path)

            # One gloss can have several videos: the video name keeps files unique
            video_name = row.get('name') or Path(video_path).stem
            output_name = f"{gloss}__{video_name}_poses.json"
            output_file = os.path.join(OUTPUT_DIR, output_name)

            print(f"\n✓ Processing: {gloss}")
            print(f"  Video: {video_path}")

            if os.path.exists(output_file):
                print(f"  ⏭️  Already extracted: {output_name}")
                videos_skipped += 1
                videos_processed += 1
                continue

            # Extract poses
            pose_data = extractor.extract_from_video(full_video_path)

            if pose_data:
                pose_data["gloss"] = gloss
                pose_data["sample_id"] = row.get('sample_id', '')
                pose_data["name"] = video_name

                # Write to a temp file first so an interrupted run never leaves
                # a truncated file that would be skipped on the next run
                tmp_file = output_file + ".tmp"
                with open(tmp_file, 'w', encoding='utf-8') as f:
                    json.dump(pose_data, f, ensure_ascii=False, separators=(',', ':'))
                os.replace(tmp_file, output_file)

                print(f"  ✅ Saved: {output_name}")
                print(f"  Frames: {pose_data['frame_count']}, Duration: {pose_data['duration']:.2f}s")
                
                videos_processed += 1
            else:
                print(f"  ❌ Failed to extract")
                videos_failed += 1
    
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Successfully processed: {videos_processed} videos ({videos_skipped} already extracted)")
    print(f"Failed: {videos_failed} videos")
    print(f"Output directory: {OUTPUT_DIR}")
    print("\nExtracted pose files:")
    for f in sorted(os.listdir(OUTPUT_DIR))[:5]:
        print(f"  • {f}")
    if len(os.listdir(OUTPUT_DIR)) > 5:
        print(f"  ... and {len(os.listdir(OUTPUT_DIR))-5} more")

if __name__ == "__main__":
    extract_lsq_poses(max_videos=10)

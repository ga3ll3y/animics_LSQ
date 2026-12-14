#!/usr/bin/env python3
"""
Generate LSQ animations respecting the dataset folder structure
Output directly to D: with a/b/c/... folders and individual gloss animations
"""
import json
import os
import csv
from pathlib import Path

# Paths
LSQ_VIDEOS_DIR = r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\videos"
LSQ_CSV = r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\index.csv"
OUTPUT_DIR = r"D:\LSQ_ANIMATIONS"  # Output on D drive

# Create output directory
os.makedirs(OUTPUT_DIR, exist_ok=True)

def generate_bml_for_gloss(gloss_name: str, definition: str, video_path: str = None) -> dict:
    """Generate BML animation for an LSQ gloss"""
    bml = {
        "id": f"lsq_{gloss_name.replace('-', '_')}",
        "gloss": gloss_name,
        "definition": definition,
        "video_path": video_path,
        "bml": {
            "speech": [],
            "gaze": {
                "targets": ["FRONT"],
                "shifts": []
            },
            "gesture": {
                "manual": {
                    "hands": [
                        {
                            "id": "left_hand",
                            "side": "left",
                            "start": 0.0,
                            "ready": 0.2,
                            "stroke": 0.5,
                            "relax": 0.8,
                            "end": 1.0,
                            "location": "NEUTRAL_SPACE",
                            "handshape": "NEUTRAL",
                            "movement": "NONE",
                            "direction": "FRONT"
                        },
                        {
                            "id": "right_hand",
                            "side": "right",
                            "start": 0.0,
                            "ready": 0.2,
                            "stroke": 0.5,
                            "relax": 0.8,
                            "end": 1.0,
                            "location": "NEUTRAL_SPACE",
                            "handshape": "NEUTRAL",
                            "movement": "NONE",
                            "direction": "FRONT"
                        }
                    ]
                },
                "non_manual": {
                    "faces": [
                        {
                            "start": 0.2,
                            "ready": 0.3,
                            "stroke": 0.7,
                            "end": 1.0,
                            "expression": "NEUTRAL"
                        }
                    ]
                }
            }
        }
    }
    return bml

def create_lsq_animation_library():
    """Create animation library organized by letter and gloss"""
    
    print("=" * 70)
    print("LSQ ANIMATION LIBRARY GENERATOR - DISK D OUTPUT")
    print("=" * 70)
    
    if not os.path.exists(LSQ_CSV):
        print(f"ERROR: CSV file not found at {LSQ_CSV}")
        return
    
    if not os.path.exists(LSQ_VIDEOS_DIR):
        print(f"ERROR: Videos directory not found at {LSQ_VIDEOS_DIR}")
        return
    
    # Load glosses from CSV
    glosses_by_letter = {}
    glosses_data = {}
    total_count = 0
    
    print(f"\nReading CSV: {LSQ_CSV}")
    
    with open(LSQ_CSV, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            total_count += 1
            gloss = row.get('gloss', '').lower()
            definition = row.get('text', '')
            video_path = row.get('video_path', '')
            
            if not gloss:
                continue
            
            # Get first letter
            first_letter = gloss[0]
            
            if first_letter not in glosses_by_letter:
                glosses_by_letter[first_letter] = {}
            
            # Store gloss info (only once per unique gloss)
            if gloss not in glosses_data:
                glosses_data[gloss] = {
                    'definition': definition,
                    'video_path': video_path,
                    'count': 0
                }
            
            glosses_data[gloss]['count'] += 1
            glosses_by_letter[first_letter][gloss] = glosses_data[gloss]
    
    print(f"✓ Loaded {total_count} samples")
    print(f"✓ Found {len(glosses_data)} unique glosses")
    print(f"✓ Letters covered: {sorted(glosses_by_letter.keys())}")
    
    # Create letter directories and animation files
    print("\n" + "=" * 70)
    print("GENERATING ANIMATION FILES")
    print("=" * 70)
    
    master_index = {
        "language": "LSQ",
        "language_full_name": "Langue des Signes Québécoise",
        "total_glosses": len(glosses_data),
        "total_samples": total_count,
        "folders": {}
    }
    
    for letter in sorted(glosses_by_letter.keys()):
        letter_dir = os.path.join(OUTPUT_DIR, letter)
        os.makedirs(letter_dir, exist_ok=True)
        
        glosses = glosses_by_letter[letter]
        animations = {}
        
        # Create BML animations for each gloss
        for gloss_name, gloss_info in glosses.items():
            bml = generate_bml_for_gloss(
                gloss_name,
                gloss_info['definition'],
                gloss_info['video_path']
            )
            animations[gloss_name] = bml
        
        # Save letter index file
        letter_index = {
            "letter": letter,
            "count": len(glosses),
            "glosses": {k: {
                "definition": v['definition'],
                "video_path": v['video_path'],
                "samples": v['count']
            } for k, v in glosses.items()}
        }
        
        index_file = os.path.join(letter_dir, "index.json")
        with open(index_file, 'w', encoding='utf-8') as f:
            json.dump(letter_index, f, ensure_ascii=False, indent=2)
        
        # Save animations file
        animations_file = os.path.join(letter_dir, "animations.json")
        with open(animations_file, 'w', encoding='utf-8') as f:
            json.dump(animations, f, ensure_ascii=False, indent=2)
        
        # Add to master index
        master_index["folders"][letter] = {
            "count": len(glosses),
            "index_file": f"{letter}/index.json",
            "animations_file": f"{letter}/animations.json"
        }
        
        print(f"✓ Letter '{letter}': {len(glosses):3d} glosses → {letter}/ folder")
    
    # Save master index
    master_index_file = os.path.join(OUTPUT_DIR, "index.json")
    with open(master_index_file, 'w', encoding='utf-8') as f:
        json.dump(master_index, f, ensure_ascii=False, indent=2)
    
    print(f"\n✓ Master index saved: {master_index_file}")
    
    # Print summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Output directory: {OUTPUT_DIR}")
    print(f"Total glosses: {len(glosses_data)}")
    print(f"Total samples: {total_count}")
    print(f"Folders created: {len(glosses_by_letter)}")
    print(f"\nFolder structure:")
    print(f"  D:/LSQ_ANIMATIONS/")
    print(f"  ├── index.json (master index)")
    print(f"  ├── a/")
    print(f"  │   ├── index.json")
    print(f"  │   └── animations.json")
    print(f"  ├── b/")
    print(f"  ├── c/")
    print(f"  └── ... (z/)")
    
    print("\n" + "=" * 70)
    print("✅ Animation library generated successfully!")
    print("=" * 70)
    
    # Show top glosses
    print("\nTop 10 most frequent glosses:")
    sorted_glosses = sorted(glosses_data.items(), key=lambda x: x[1]['count'], reverse=True)
    for i, (gloss, data) in enumerate(sorted_glosses[:10], 1):
        print(f"  {i:2d}. {gloss:30s} ({data['count']} samples)")
    
    return OUTPUT_DIR

if __name__ == "__main__":
    output = create_lsq_animation_library()
    print(f"\n📁 Result saved to: {output}")

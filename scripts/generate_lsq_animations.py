#!/usr/bin/env python3
"""
Convert LSQ glosses to BML (Behavior Markup Language) animations
This creates procedurally generated animations for LSQ signs
"""
import json
import os
import re
from pathlib import Path

# Paths
LSQ_GLOSSES = r"c:\Users\orily\OneDrive\Documents\GitHub\animics_LSQ\data\lsq\glosses.json"
OUTPUT_DIR = r"c:\Users\orily\OneDrive\Documents\GitHub\animics_LSQ\data\lsq\animations"

# Create output directory
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Base BML template for a simple sign animation
def generate_bml_for_gloss(gloss_name: str, definition: str) -> dict:
    """
    Generate a basic BML animation for an LSQ gloss
    This is a template - in production, these would be mapped to actual SiGML descriptions
    """
    
    # Simple mapping: create animation based on gloss characteristics
    # This is a placeholder - real animations would need proper SiGML encoding
    
    bml = {
        "bml": {
            "id": f"lsq_{gloss_name}",
            "description": definition,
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
    """Create animation library for LSQ glosses"""
    
    if not os.path.exists(LSQ_GLOSSES):
        print(f"ERROR: {LSQ_GLOSSES} not found")
        return
    
    print("=" * 60)
    print("LSQ ANIMATION LIBRARY GENERATOR")
    print("=" * 60)
    
    with open(LSQ_GLOSSES, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    glosses = data.get('glosses', {})
    total = len(glosses)
    
    print(f"\nGenerating animations for {total} LSQ glosses...")
    
    # Create individual animation files for each gloss
    animations_by_letter = {}
    
    for idx, (gloss_name, gloss_info) in enumerate(glosses.items(), 1):
        definition = gloss_info.get('definition', '')
        bml_anim = generate_bml_for_gloss(gloss_name, definition)
        
        # Organize by first letter
        first_letter = gloss_name[0].lower()
        if first_letter not in animations_by_letter:
            animations_by_letter[first_letter] = {}
        
        animations_by_letter[first_letter][gloss_name] = bml_anim
        
        if idx % 50 == 0:
            print(f"  Processed {idx}/{total} glosses...")
    
    # Save animations grouped by first letter
    for letter, animations in animations_by_letter.items():
        output_file = os.path.join(OUTPUT_DIR, f"lsq_{letter}.json")
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(animations, f, ensure_ascii=False, indent=2)
        print(f"✓ Saved {len(animations)} animations to: lsq_{letter}.json")
    
    # Create index file
    index = {
        "language": "LSQ",
        "language_full_name": "Langue des Signes Québécoise",
        "total_glosses": total,
        "animation_files": {letter: f"lsq_{letter}.json" for letter in sorted(animations_by_letter.keys())},
        "description": "LSQ animation library - procedurally generated BML animations"
    }
    
    index_file = os.path.join(OUTPUT_DIR, "index.json")
    with open(index_file, 'w', encoding='utf-8') as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    
    print(f"\n✓ Animation index created: {index_file}")
    print(f"\nAnimation Library Summary:")
    print(f"  Total glosses: {total}")
    print(f"  Organized by: first letter")
    print(f"  Output directory: {OUTPUT_DIR}")
    print("\n" + "=" * 60)
    print("NEXT STEPS:")
    print("=" * 60)
    print("1. Map each LSQ gloss to proper SiGML descriptions")
    print("2. Import BML animations into Animics")
    print("3. Test animation generation for sample LSQ signs")
    print("=" * 60)

if __name__ == "__main__":
    create_lsq_animation_library()

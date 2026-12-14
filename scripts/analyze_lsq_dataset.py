#!/usr/bin/env python3
"""
Analyze and convert LSQ dataset to Animics-compatible format
"""
import csv
import json
import os
from pathlib import Path

# Paths
LSQ_CSV = r"D:\DATASET FOR LSQ PROJECT\mon_dictionnaire_LSQ\corpus_separe\mots\index.csv"
OUTPUT_DIR = r"c:\Users\orily\OneDrive\Documents\GitHub\animics_LSQ\data\lsq"

def analyze_lsq_dataset():
    """Analyze the LSQ CSV dataset"""
    
    print("=" * 60)
    print("LSQ DATASET ANALYSIS")
    print("=" * 60)
    
    if not os.path.exists(LSQ_CSV):
        print(f"ERROR: CSV file not found at {LSQ_CSV}")
        return
    
    glosses = {}
    unique_glosses = set()
    splits = {"train": 0, "test": 0, "dev": 0}
    
    try:
        with open(LSQ_CSV, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            count = 0
            for row in reader:
                count += 1
                split = row.get('split', 'train')
                gloss = row.get('gloss', '')
                
                splits[split] = splits.get(split, 0) + 1
                unique_glosses.add(gloss)
                
                if gloss not in glosses:
                    glosses[gloss] = {
                        'count': 0,
                        'entries': [],
                        'definition': row.get('text', '')
                    }
                
                glosses[gloss]['count'] += 1
                glosses[gloss]['entries'].append({
                    'sample_id': row.get('sample_id', ''),
                    'name': row.get('name', ''),
                    'video_path': row.get('video_path', ''),
                })
        
        print(f"\nTotal samples: {count}")
        print(f"Unique glosses: {len(unique_glosses)}")
        print(f"\nSplit distribution:")
        for split, count in splits.items():
            print(f"  {split}: {count}")
        
        print(f"\nTop 20 most frequent glosses:")
        sorted_glosses = sorted(glosses.items(), key=lambda x: x[1]['count'], reverse=True)
        for i, (gloss, data) in enumerate(sorted_glosses[:20], 1):
            print(f"  {i:2d}. {gloss:30s} ({data['count']} variations)")
        
        # Save glosses index
        glosses_output = os.path.join(OUTPUT_DIR, "glosses.json")
        with open(glosses_output, 'w', encoding='utf-8') as f:
            json.dump(
                {
                    'metadata': {
                        'language': 'LSQ',
                        'language_full_name': 'Langue des Signes Québécoise',
                        'total_glosses': len(unique_glosses),
                        'total_samples': count
                    },
                    'glosses': {k: {'count': v['count'], 'definition': v['definition']} for k, v in glosses.items()}
                },
                f,
                ensure_ascii=False,
                indent=2
            )
        
        print(f"\n✓ Glosses index saved to: {glosses_output}")
        
        # Save sample glosses for UI
        sample_glosses = dict(sorted_glosses[:50])  # Top 50
        sample_output = os.path.join(OUTPUT_DIR, "sample_glosses.json")
        with open(sample_output, 'w', encoding='utf-8') as f:
            json.dump(
                {k: {'count': v['count'], 'definition': v['definition']} for k, v in sample_glosses.items()},
                f,
                ensure_ascii=False,
                indent=2
            )
        print(f"✓ Sample glosses saved to: {sample_output}")
        
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    analyze_lsq_dataset()

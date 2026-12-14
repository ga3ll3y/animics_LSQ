# LSQ (Langue des Signes Québécoise) Integration Guide

## Overview
This guide explains how to integrate LSQ (Quebec Sign Language) into the Animics project. The integration includes 518 unique LSQ glosses with procedurally generated animations.

## Components Added

### 1. Data Structure (`data/lsq/`)
- **glosses.json** - Complete index of 518 LSQ glosses with definitions
- **sample_glosses.json** - Top 50 most frequent glosses for quick access
- **animations/** - Procedurally generated BML animations organized by first letter
  - `lsq_a.json` through `lsq_z.json` - Animations for glosses starting with each letter
  - `index.json` - Master index of all animations

### 2. Conversion Scripts (`scripts/`)
- **analyze_lsq_dataset.py** - Analyzes LSQ dataset and extracts glosses
- **generate_lsq_animations.py** - Converts glosses to BML animations

### 3. Language Module (`src/LSQLanguageModule.js`)
Handles all LSQ-related operations:
- Loading and caching LSQ data
- Animation retrieval
- Gloss searching and filtering
- Statistics

### 4. Configuration (`data/languages.json`)
Defines available sign languages including LSQ

## Dataset Statistics
- **Total Glosses**: 518 unique LSQ signs
- **Total Samples**: 829 video examples
- **Split Distribution**:
  - Training: 523 samples
  - Testing: 272 samples
  - Development: 34 samples
- **Most Common Glosses**: carte, moins, pas, passer, aile

## Integration Steps

### Step 1: Load LSQ Module in Editor
Add to `src/Animics.js`:
```javascript
import { LSQLanguageModule } from './LSQLanguageModule.js';

// In constructor or initialization
this.lsqModule = new LSQLanguageModule();
await this.lsqModule.initialize();
```

### Step 2: Add Language Selector UI
Modify `src/Gui.js` to add language selection:
```javascript
// In ScriptGui constructor, add:
const languageSelector = new LX.Dropdown(
    ["NGT", "LSF-CH", "LSQ"],
    "NGT",
    (value) => {
        this.currentLanguage = value;
        this.editor.lsqModule.currentLanguage = value;
        console.log("Selected language:", value);
    },
    { width: "200px" }
);
```

### Step 3: Update Repository Loading
Modify `src/Gui.js` `createRepositoryDialog()` to handle LSQ:
```javascript
if (this.currentLanguage === "LSQ") {
    // Load from local data/lsq/ instead of remote server
    await this.loadLSQRepository();
}
```

### Step 4: Implement LSQ Repository Loader
```javascript
async loadLSQRepository() {
    const glosses = this.editor.lsqModule.getGlosses();
    const items = glosses.map(gloss => ({
        id: gloss,
        name: gloss,
        type: "file",
        info: this.editor.lsqModule.getGlossInfo(gloss)
    }));
    // Display items in repository view
}
```

## Usage

### For Users
1. Open Animics and go to Script Mode
2. Select "LSQ" from the language dropdown (to be added)
3. Browse or search for LSQ signs
4. Use them to build animations just like NGT or LSF-CH signs

### For Developers

#### Get all LSQ glosses:
```javascript
const lsq = new LSQLanguageModule();
await lsq.initialize();
const allGlosses = lsq.getGlosses();
const glossesStartingWithA = lsq.getGlosses('a');
```

#### Search for a gloss:
```javascript
const results = lsq.searchGlosses('main') // searches gloss names and definitions
```

#### Get animation for a gloss:
```javascript
const animation = await lsq.getAnimation('maison');
const bml = await lsq.glossToBML('maison');
```

## Animation Structure

Each LSQ gloss is encoded as a BML (Behavior Markup Language) animation:
```json
{
  "bml": {
    "id": "lsq_gloss_name",
    "description": "Definition in French",
    "speech": [],
    "gaze": { "targets": ["FRONT"] },
    "gesture": {
      "manual": { "hands": [...] },
      "non_manual": { "faces": [...] }
    }
  }
}
```

## Next Steps for Production Use

1. **Improve Animation Mapping**
   - Map LSQ glosses to proper SiGML descriptions
   - Add hand shape, location, and movement data
   - Include non-manual features (facial expressions, head movements)

2. **Extract Motion Capture Data**
   - Use MediaPipe or similar to extract skeleton data from LSQ videos
   - Convert to BVH format for Keyframe Mode integration
   - Fine-tune with IK solver

3. **Add Video Clips**
   - Copy LSQ video examples to `data/lsq/videos/`
   - Link videos to glosses for reference and learning

4. **Extend UI**
   - Add LSQ video playback in repository browser
   - Add filtering by gloss category or frequency
   - Add integration with Keyframe Mode

5. **Deploy to Server** (optional)
   - Upload LSQ data to animics-lfs.gti.upf.edu
   - Create remote version for team collaboration

## File Locations Summary
```
animics_LSQ/
├── data/
│   ├── languages.json          # Language configuration
│   └── lsq/
│       ├── glosses.json        # All glosses + definitions
│       ├── sample_glosses.json # Top 50 glosses
│       └── animations/         # BML animation files
│           ├── index.json
│           ├── lsq_a.json through lsq_z.json
│
├── src/
│   ├── LSQLanguageModule.js    # LSQ language module
│   └── Gui.js                  # Modify to add UI
│
└── scripts/
    ├── analyze_lsq_dataset.py  # Dataset analysis
    └── generate_lsq_animations.py # Animation generation
```

## Troubleshooting

**LSQ module fails to load:**
- Check that `data/lsq/` exists with all required JSON files
- Verify file paths are correct and accessible

**Glosses not appearing:**
- Check browser console for fetch errors
- Verify CORS is enabled if loading from different domain

**Animations not playing:**
- Ensure BML format is correct and compatible with Animics engine
- Check that hand shape, location, and movement are defined

## Support & Contributing
For questions or improvements to LSQ integration, see the main Animics documentation.

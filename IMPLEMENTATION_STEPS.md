# LSQ Integration - Step-by-Step Implementation Guide

This guide provides concrete steps to integrate LSQ into your Animics project.

## Phase 1: Preparation (Already Complete ✅)

- [x] LSQ dataset analyzed (518 glosses extracted)
- [x] BML animations generated
- [x] LSQLanguageModule created
- [x] UI components ready
- [x] Documentation prepared

## Phase 2: Code Integration (Follow These Steps)

### Step 1: Add LSQ Module Import to Index.js
**File**: `Index.js`

**Action**: Add this import near the top with other module imports:
```javascript
import { LSQLanguageModule } from './src/LSQLanguageModule.js';
```

### Step 2: Initialize LSQ Module in Animics Class
**File**: `src/Animics.js`

**Find this section** (around line 100-150):
```javascript
this.session = null;
this.connected = await animics.loadSession();
```

**Add this code** after initialization:
```javascript
// Initialize LSQ Language Module
try {
    this.lsqModule = new LSQLanguageModule();
    await this.lsqModule.initialize();
    console.log("[Animics] LSQ module initialized successfully");
} catch (error) {
    console.warn("[Animics] LSQ module initialization failed:", error);
    this.lsqModule = null;
}
```

### Step 3: Add Language Selector to Gui
**File**: `src/Gui.js`

**In the `createMenubar()` method**, add this after the existing menu items (around line 100):

```javascript
// Add LSQ Language Selector
if (this.constructor == ScriptGui) { // Only in Script Mode
    this.createLSQLanguageSelector(area);
}
```

**Then add this new method to the Gui class**:
```javascript
createLSQLanguageSelector(menubarArea) {
    const menubar = menubarArea.root;
    
    const languageContainer = LX.makeContainer(
        ["auto", "auto"],
        "flex flex-row items-center gap-3 ml-auto px-4",
        "",
        menubar
    );
    
    LX.makeContainer(
        ["auto", "auto"],
        "text-sm font-medium text-muted-foreground",
        "Language:",
        languageContainer
    );
    
    this.currentLanguage = "NGT";
    
    const dropdown = new LX.Dropdown(
        ["NGT", "LSF-CH", "LSQ"],
        this.currentLanguage,
        async (value) => {
            console.log(`[LSQ] Language changed to: ${value}`);
            this.currentLanguage = value;
            
            // Initialize LSQ module on first select if needed
            if (value === "LSQ" && !this.editor.lsqModule?.isLoaded) {
                LX.toast("Loading LSQ data...", null, {
                    position: "bottom-center",
                    timeout: 2000
                });
                try {
                    await this.editor.lsqModule.initialize();
                } catch (error) {
                    console.error("[LSQ] Initialization failed:", error);
                    LX.toast(
                        `Failed to load LSQ: ${error.message}`,
                        "",
                        { position: "bottom-center", timeout: 3000 }
                    );
                    this.currentLanguage = "NGT";
                }
            }
        },
        { 
            width: "130px",
            className: "language-selector"
        }
    );
    
    languageContainer.appendChild(dropdown.root);
    
    return languageContainer;
}
```

### Step 4: Integrate LSQ with Repository Dialog
**File**: `src/Gui.js`

**In the `ScriptGui` class**, find the `createRepositoryDialog()` method (around line 514).

**Add this check at the beginning of the method**:
```javascript
createRepositoryDialog(title, types, mainFolder, previewActions, actions = {}) {
    // NEW CODE: Handle LSQ language
    if (this.currentLanguage === "LSQ") {
        return this.showLSQRepository();
    }
    
    // Original code continues...
    let repository = this.editor.fileSystem.repository;
    // ... rest of method
}
```

**Add this new method to the ScriptGui class**:
```javascript
async showLSQRepository() {
    if (!this.editor.lsqModule?.isLoaded) {
        LX.toast("LSQ module not ready", "Please wait...", {
            position: "bottom-center"
        });
        return;
    }

    const glosses = this.editor.lsqModule.getGlosses();
    const stats = this.editor.lsqModule.getStats();
    
    const dialog = new LX.Dialog(
        `LSQ Glosses (${glosses.length} total)`,
        (panel) => {
            // Search input
            let filterText = "";
            const searchInput = panel.addTextInput(
                "search",
                "",
                "🔍 Search glosses or definitions...",
                (value) => {
                    filterText = value.toLowerCase();
                    updateGlosslist();
                },
                { width: "100%", className: "mb-3" }
            );

            // Alphabet quick select
            const alphabetContainer = panel.addContainer("", {
                width: "100%",
                className: "flex flex-wrap gap-1 mb-3"
            });
            
            const alphabet = "abcdefghijklmnopqrstuvwxyz".split("");
            alphabet.forEach(letter => {
                const btn = new LX.Button(letter, letter.toUpperCase(), () => {
                    searchInput.root.value = "";
                    filterText = "";
                    updateGlosslist(letter);
                }, { width: "30px", height: "30px" });
                alphabetContainer.appendChild(btn.root);
            });

            // Glosses list
            const glossListContainer = panel.addContainer("", {
                width: "100%",
                height: "350px",
                className: "overflow-y-auto border rounded p-2 bg-muted"
            });

            const updateGlosslist = (filterByLetter = null) => {
                glossListContainer.root.innerHTML = "";
                
                let filteredGlosses = glosses;
                
                if (filterByLetter) {
                    filteredGlosses = glosses.filter(g => 
                        g.toLowerCase().startsWith(filterByLetter.toLowerCase())
                    );
                } else if (filterText) {
                    filteredGlosses = this.editor.lsqModule.searchGlosses(filterText);
                }
                
                if (filteredGlosses.length === 0) {
                    LX.makeContainer(
                        ["100%", "auto"],
                        "p-4 text-center text-muted-foreground",
                        "No glosses found",
                        glossListContainer
                    );
                    return;
                }

                filteredGlosses.forEach(gloss => {
                    const glossInfo = this.editor.lsqModule.getGlossInfo(gloss);
                    const glossItem = LX.makeContainer(
                        ["100%", "auto"],
                        "p-3 mb-1 border rounded cursor-pointer hover:bg-accent transition",
                        `<div class="font-semibold">${gloss}</div><div class="text-xs text-muted-foreground mt-1">${glossInfo.definition.substring(0, 100)}...</div>`,
                        glossListContainer
                    );
                    
                    glossItem.addEventListener("click", async () => {
                        await this.selectLSQGloss(gloss);
                        dialog.destroy();
                    });
                });
            };

            // Initial load
            updateGlosslist();

            // Info panel
            panel.addTextArea(
                "info",
                `${stats.language}\nGlosses: ${stats.totalGlosses}\n${stats.description}`,
                null,
                { 
                    disabled: true, 
                    height: "60px",
                    className: "text-xs"
                }
            );

            // Buttons
            panel.sameLine(1, "justify-end gap-2");
            panel.addButton(null, "Clear", () => {
                searchInput.root.value = "";
                filterText = "";
                updateGlosslist();
            });
            panel.addButton(null, "Close", () => dialog.destroy());
        },
        {
            modal: true,
            closable: true,
            size: ["70%", "80%"],
            className: "lsq-repository-dialog"
        }
    );
}

async selectLSQGloss(glossName) {
    try {
        console.log(`[Animics] Loading LSQ gloss: ${glossName}`);
        
        const animation = await this.editor.lsqModule.getAnimation(glossName);
        if (!animation) {
            throw new Error("Animation not found");
        }

        const bml = animation.bml || animation;
        
        // Load into editor (this will trigger animation playback)
        if (this.editor.loadBML) {
            this.editor.loadBML(bml, glossName);
        } else {
            console.warn("[Animics] loadBML method not available");
        }
        
        LX.popup(
            `LSQ gloss loaded: ${glossName}`,
            "Animation loaded",
            { position: ["10px", "50px"], timeout: 2000 }
        );
        
    } catch (error) {
        console.error("[Animics] Error loading LSQ gloss:", error);
        LX.toast(
            `Error loading ${glossName}`,
            error.message,
            { position: "bottom-center", timeout: 3000 }
        );
    }
}
```

## Phase 3: Testing

### Test 1: Module Loads
1. Open browser DevTools (F12)
2. Check console for "[Animics] LSQ module initialized successfully"
3. No errors should appear

### Test 2: Language Selector Works
1. Look for "Language:" dropdown in top menu
2. Should have options: NGT, LSF-CH, LSQ
3. Select LSQ - should see "Loading LSQ data..." message

### Test 3: Browse LSQ Glosses
1. In Script Mode, click "Load Animation" or "Browse Repository"
2. With LSQ selected, should see LSQ glosses browser
3. Should see list of 518 glosses
4. Search should work (e.g., type "main" should find relevant glosses)

### Test 4: Load Animation
1. Click on a gloss in the list (e.g., "maison")
2. Animation should load and preview
3. 3D character should display animation
4. No console errors

## Phase 4: Troubleshooting

### Issue: "LSQ module not loading"
**Solution**:
1. Check that `data/lsq/` folder exists
2. Verify `data/lsq/glosses.json` file exists
3. Check browser console for fetch errors
4. Ensure file paths are correct

### Issue: "Glosses not appearing"
**Solution**:
1. Check `data/lsq/animations/` exists with lsq_a.json through lsq_z.json
2. Verify JSON files are valid (use JSON validator)
3. Check browser Network tab for failed requests

### Issue: "Animation not playing"
**Solution**:
1. Check BML format in animation files
2. Verify hand shapes and movements are defined
3. Check `editor.loadBML()` method exists
4. Try with sample glosses first (e.g., "maison", "chat")

## Phase 5: Enhancement Options

### Option 1: Add Video Display
Modify `showLSQRepository()` to show video previews:
```javascript
// Add video path if available
const videoPath = `data/lsq/videos/${gloss}.mp4`;
// Display in glossItem
```

### Option 2: Add Favorites
```javascript
// Save favorited glosses to localStorage
localStorage.setItem('lsq_favorites', JSON.stringify([...]));
```

### Option 3: Add Categories
```javascript
// Group glosses by semantic category
const categories = lsqModule.getCategories();
```

## Files Modified/Created Summary

| File | Action | Lines |
|------|--------|-------|
| `Index.js` | Import LSQLanguageModule | +1 |
| `src/Animics.js` | Initialize LSQ module | +6 |
| `src/Gui.js` | Add language selector | +5 |
| `src/Gui.js` | ScriptGui methods | +150 |
| `src/LSQLanguageModule.js` | Create module | +200 |
| `src/LSQGuiExtension.js` | Create UI components | +300 |
| `data/languages.json` | Configuration | Created |
| `data/lsq/` | LSQ data | Created |

## Next Steps After Integration

1. **Test thoroughly** with various glosses
2. **Optimize performance** if needed
3. **Add video playback** for gloss examples  
4. **Improve animations** by mapping to proper SiGML
5. **Deploy to production** (optional)

---

**Ready to integrate!** Follow the steps above to add LSQ to your Animics project.

For questions or issues, refer to `LSQ_INTEGRATION_GUIDE.md` for detailed API documentation.

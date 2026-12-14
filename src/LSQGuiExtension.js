/**
 * LSQ UI Extensions for Animics Gui
 * Add this code to src/Gui.js to enable LSQ language selection
 */

// Add this import at the top of src/Gui.js with other imports:
// import { LSQLanguageModule } from './LSQLanguageModule.js';

/**
 * Add this to the Gui class constructor (after this.sidePanelArea line):
 */
/*
this.currentLanguage = "NGT"; // Default language
this.lsqModule = null; // Will be initialized when needed
this.languages = ["NGT", "LSF-CH", "LSQ"];
*/

/**
 * Add this method to Gui class:
 */
class GuiExtension {
    
    /**
     * Create language selector in menubar
     * Call this from createMenubar() method
     */
    static createLanguageSelector(gui, menubarArea) {
        
        const languageContainer = LX.makeContainer(
            ["200px", "auto"],
            "flex flex-row items-center gap-2 px-2",
            "",
            menubarArea.root
        );
        
        LX.makeContainer(
            ["auto", "auto"],
            "text-sm font-medium",
            "Sign Language:",
            languageContainer
        );
        
        const dropdown = new LX.Dropdown(
            gui.languages,
            gui.currentLanguage,
            async (value) => {
                console.log("[LSQ] Language selected:", value);
                gui.currentLanguage = value;
                
                // Initialize LSQ module if needed
                if (value === "LSQ" && !gui.lsqModule) {
                    try {
                        const { LSQLanguageModule } = await import('./LSQLanguageModule.js');
                        gui.lsqModule = new LSQLanguageModule();
                        await gui.lsqModule.initialize();
                        console.log("[LSQ] Module initialized");
                    } catch (error) {
                        console.error("[LSQ] Failed to initialize:", error);
                        LX.toast(
                            "Failed to load LSQ module",
                            error.message,
                            { position: "bottom-center", timeout: 3000 }
                        );
                        gui.currentLanguage = "NGT";
                    }
                }
            },
            { 
                width: "150px",
                className: "lsq-language-selector"
            }
        );
        
        languageContainer.appendChild(dropdown.root);
        
        return languageContainer;
    }

    /**
     * Show LSQ glosses in repository dialog
     * Replace the standard repository viewer when LSQ is selected
     */
    static async showLSQRepository(gui) {
        
        if (!gui.lsqModule || !gui.lsqModule.isLoaded) {
            LX.toast("LSQ module not loaded", "Please wait...", { 
                position: "bottom-center" 
            });
            return;
        }

        const glosses = gui.lsqModule.getGlosses();
        
        // Create search dialog
        const dialog = new LX.Dialog(
            "LSQ Glosses",
            (panel) => {
                // Search bar
                const searchContainer = panel.addContainer("", {
                    width: "100%",
                    className: "mb-2"
                });
                
                const searchInput = panel.addTextInput(
                    "search",
                    "",
                    "Search glosses...",
                    (value) => {
                        // Filter glosses
                        const results = value ? gui.lsqModule.searchGlosses(value) : glosses;
                        updateGlosslist(results);
                    },
                    { 
                        width: "100%",
                        className: "mb-2"
                    }
                );

                // Glosses list
                const glossContainer = panel.addContainer("", {
                    width: "100%",
                    height: "300px",
                    className: "overflow-y-auto border rounded p-2"
                });
                
                const updateGlosslist = (currentGlosses) => {
                    glossContainer.root.innerHTML = "";
                    
                    currentGlosses.forEach(gloss => {
                        const glossInfo = gui.lsqModule.getGlossInfo(gloss);
                        const glossItem = LX.makeContainer(
                            ["100%", "auto"],
                            "p-2 border-b cursor-pointer hover:bg-mix rounded",
                            `<div class="font-semibold text-sm">${gloss}</div><div class="text-xs text-muted-foreground">${glossInfo.definition}</div>`,
                            glossContainer
                        );
                        
                        glossItem.addEventListener("click", async () => {
                            // Load animation for this gloss
                            const animation = await gui.lsqModule.getAnimation(gloss);
                            if (animation) {
                                console.log(`[LSQ] Selected gloss: ${gloss}`);
                                // Trigger animation loading in editor
                                gui.editor.loadLSQAnimation(animation, gloss);
                            }
                            dialog.destroy();
                        });
                    });
                };
                
                // Initial load
                updateGlosslist(glosses);
                
                // Show statistics
                const stats = gui.lsqModule.getStats();
                panel.addTextArea(
                    "stats",
                    `Language: ${stats.language}\nTotal Glosses: ${stats.totalGlosses}\n${stats.description}`,
                    null,
                    { disabled: true, height: "80px" }
                );
                
                panel.sameLine(1, "justify-end");
                panel.addButton(null, "Close", () => {
                    dialog.destroy();
                });
            },
            {
                modal: true,
                closable: true,
                size: ["60%", "auto"],
                className: "lsq-repository-dialog"
            }
        );
    }

    /**
     * Add LSQ glosses to Script Mode repository
     * Modify createRepositoryDialog() in ScriptGui class
     */
    static async integrateWithRepository(gui, isScriptMode = true) {
        
        if (gui.currentLanguage !== "LSQ") {
            // Use standard repository loading
            return false;
        }

        if (!gui.lsqModule?.isLoaded) {
            console.warn("[LSQ] Module not initialized");
            return false;
        }

        const glosses = gui.lsqModule.getGlosses();
        const languageFolder = {
            id: "LSQ",
            type: "folder",
            fullpath: "/LSQ",
            children: glosses.map(gloss => ({
                id: gloss,
                type: "file",
                filename: gloss,
                fullpath: `/LSQ/${gloss}`,
                extension: ".bml",
                info: gui.lsqModule.getGlossInfo(gloss)
            }))
        };

        return languageFolder;
    }
}

export { GuiExtension };

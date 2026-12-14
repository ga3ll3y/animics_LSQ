/**
 * LSQ (Langue des Signes Québécoise) Integration Module
 * Handles loading and managing LSQ sign language animations in Animics
 */

class LSQLanguageModule {
    constructor() {
        this.name = "LSQ";
        this.fullName = "Langue des Signes Québécoise";
        this.glosses = {};
        this.animations = {};
        this.isLoaded = false;
        this.dataPath = "data/lsq/";
    }

    /**
     * Initialize and load LSQ data
     */
    async initialize() {
        try {
            console.log("[LSQ] Initializing LSQ Language Module...");
            
            // Load glosses index
            const glossesResponse = await fetch(`${this.dataPath}glosses.json`);
            if (!glossesResponse.ok) throw new Error("Failed to load LSQ glosses");
            
            const glossesData = await glossesResponse.json();
            this.glosses = glossesData.glosses || {};
            
            console.log(`[LSQ] Loaded ${Object.keys(this.glosses).length} glosses`);
            
            // Load animation index
            const animationIndexResponse = await fetch(`${this.dataPath}animations/index.json`);
            if (!animationIndexResponse.ok) throw new Error("Failed to load animation index");
            
            const animationIndex = await animationIndexResponse.json();
            this.animationIndex = animationIndex;
            
            console.log("[LSQ] Animation index loaded");
            
            this.isLoaded = true;
            console.log("[LSQ] LSQ Language Module initialized successfully");
            
            return this;
        } catch (error) {
            console.error("[LSQ Error]", error);
            throw error;
        }
    }

    /**
     * Get animation for a specific gloss
     */
    async getAnimation(glossName) {
        glossName = glossName.toLowerCase();
        const firstLetter = glossName[0];
        
        try {
            // Check if animation is already cached
            if (this.animations[glossName]) {
                return this.animations[glossName];
            }
            
            // Load animation file for this letter
            const animFile = `${this.dataPath}animations/lsq_${firstLetter}.json`;
            const response = await fetch(animFile);
            
            if (!response.ok) {
                console.warn(`[LSQ] Animation file not found: ${animFile}`);
                return null;
            }
            
            const animData = await response.json();
            
            // Cache all animations from this file
            for (const [key, value] of Object.entries(animData)) {
                this.animations[key.toLowerCase()] = value;
            }
            
            return this.animations[glossName] || null;
        } catch (error) {
            console.error(`[LSQ] Error loading animation for ${glossName}:`, error);
            return null;
        }
    }

    /**
     * Get all glosses or filtered by starting letter
     */
    getGlosses(startingLetter = null) {
        if (!startingLetter) {
            return Object.keys(this.glosses);
        }
        
        const letter = startingLetter.toLowerCase();
        return Object.keys(this.glosses).filter(g => g[0].toLowerCase() === letter);
    }

    /**
     * Search glosses by text
     */
    searchGlosses(query) {
        const q = query.toLowerCase();
        return Object.keys(this.glosses).filter(gloss => 
            gloss.toLowerCase().includes(q) || 
            this.glosses[gloss].definition.toLowerCase().includes(q)
        );
    }

    /**
     * Get gloss information
     */
    getGlossInfo(glossName) {
        return this.glosses[glossName] || null;
    }

    /**
     * Get statistics
     */
    getStats() {
        return {
            language: this.fullName,
            code: this.name,
            totalGlosses: Object.keys(this.glosses).length,
            description: "Quebec Sign Language with procedurally generated animations"
        };
    }

    /**
     * Convert LSQ gloss to BML format for animation
     */
    async glossToBML(glossName) {
        const animation = await this.getAnimation(glossName);
        if (!animation) return null;
        
        // Extract BML from animation data
        return animation.bml || null;
    }
}

// Export for use in Animics
export { LSQLanguageModule };

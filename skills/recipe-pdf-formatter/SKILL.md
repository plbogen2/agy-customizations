---
name: recipe-pdf-formatter
description: >-
  Formats raw recipe notes into clean, concise recipe cards without AI filler,
  and compiles them into single-page printable PDF recipe sheets via ReportLab.
  Use when the user asks to format a recipe, turn recipe notes into a card, or generate a printable recipe PDF.
---

# Recipe PDF Formatter

## Overview
Turns informal recipe notes, kitchen scribbles, or multi-step cooking procedures into:
1. **Clean Markdown Recipe Cards:** Strictly formatted with zero conversational fluff, zero romanticized filler adjectives, and clear, numbered physical steps.
2. **Single-Page Printable PDFs:** Publication-quality 8.5" × 11" PDF sheets formatted with professional culinary color palettes (`bbq`, `poultry`, `classic`) using ReportLab.

---

## Guidelines & Tone Rules

* **Zero AI Fluff / Slop:** Strictly avoid narrative storytelling or generic adjectives ("mouthwatering", "symphony of flavors", "culinary delight", "comforting"). Stick purely to measurable yields, temperatures, exact ingredients, times, and tangible actions (e.g., "gloved hand-mixing", "sweat covered for 20 min").
* **Interactive Clarification First:** Before generating the final card or PDF, verify any ambiguities with the user (e.g., whether to use a binder, coarse vs. fine salt, powders vs. granulated spices, straining sequences, thickening agents).
* **Single-Page Priority:** PDF layouts are tuned to fit strictly onto one single 8.5" × 11" page so the user can easily print, laminate, or slip the sheet into a binder.

---

## Utility Scripts

The skill provides a Python CLI script to generate the PDF from a structured JSON file:

```bash
python "C:\Users\plbog\.gemini\config\skills\recipe-pdf-formatter\scripts\generate_recipe_pdf.py" --input <recipe.json> --output <recipe.pdf>
```

### JSON Input Format

```json
{
  "title": "RECIPE TITLE",
  "subtitle": "Short descriptive subtitle & total yield",
  "theme": "poultry",
  "sections": [
    {
      "title": "PART 1: TITLE",
      "method_title": "METHOD",
      "ingredients": [
        {"amount": "1 tbsp", "item": "Ingredient name and prep notes"}
      ],
      "instructions": [
        "<b>1. Step Name:</b> Step action description.",
        "<b>2. Step Name:</b> Step action description."
      ]
    }
  ],
  "side_by_side": [
    {
      "title": "VARIATION A",
      "steps": ["<b>1. Step:</b> Details..."]
    },
    {
      "title": "VARIATION B",
      "steps": ["<b>1. Step:</b> Details..."]
    }
  ],
  "full_width_card": {
    "title": "OPTIONAL FINISHING CARD / NOTES",
    "content": "Full description of instructions or variations..."
  }
}
```

### Theme Palettes
* `bbq`: Deep crimson/mahogany (`#7A1C0A`), warm amber (`#A84216`), warm cream background (`#FDFBF7`).
* `poultry`: Roast gravy brown (`#5C2C16`), cider amber (`#8C4A20`), warm off-white background (`#FDFBF7`).
* `classic`: Slate/navy (`#2C3E50`), dark charcoal text, cool crisp background (`#FAFAFA`).

---

## Step-by-Step Workflow

1. **Digest the User's Notes:**
   * Extract yields, ingredients, times, and cooking instructions.
   * Ask targeted clarifying questions if techniques or critical measurements are ambiguous.
2. **Present the Markdown Recipe Card:**
   * Present the concise, fluff-free recipe in chat.
3. **Generate the PDF:**
   * Construct the JSON structure matching the recipe layout.
   * Save the JSON in a scratch directory (e.g. `<scratch>/recipe.json`).
   * Run `generate_recipe_pdf.py` with `--input` and `--output`.
   * Return a direct clickable link to the generated `.pdf`.

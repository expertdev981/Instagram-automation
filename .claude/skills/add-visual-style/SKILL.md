---
name: add-visual-style
description: Add a new visual style (rendering, palettes, fonts, transitions, music, camera language) to the Creative Direction Engine without breaking variety rules. Use when the user wants a new look.
---
# Add a visual style

1. In `studio/creative/library.py` add a `StyleDef` to `STYLES` (unique id) with: `Rendering` (shading, outline, texture, frame_step, glow, vignette, border), compatible `genres`, `palette_families` (add palettes to `PALETTES` if needed), `fonts` (must exist in `FONTS` and `assets/fonts/` with an OFL/compatible licence — record it in docs/LICENCE_AUDIT.md), xfade `transitions`, `camera_language`, `music_modes`, `instruments`, `sfx_palette`, `pacing`, subtitle style.
2. If a new texture/border is needed, implement it in `studio/render/textures.py`.
3. Run `pytest -q tests/test_creative.py` and render a preview: `studio make "..." --preset test` with `creative.pinned_style` set to the new id, then unpin.
4. Update docs/TECHNOLOGY_DECISIONS.md (TD-07) with the new style.

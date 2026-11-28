---
name: regenerate-scene
description: Regenerate a single scene or a single voice line of an existing production without re-rendering the whole video. Use when the user dislikes one scene or QA flags a scene.
---
# Regenerate one scene / line

- Scene: `studio regenerate <id> --scene s03` → invalidates scene art + animation for s03 only, then re-assembles edit/mix/subtitles/render/QA/export.
- Voice line: `studio regenerate <id> --line s03_l2` → re-voices that line; timing for its scene changes, so that scene is re-animated.
- To change WHAT happens (camera, action, background), first edit the shot in `data/productions/<id>/05_storyboard.json` (valid values in studio/schemas.py), then regenerate the scene.
- Characters are locked: do not edit `06_characters.json` to "fix" one scene; consistency QA will reject mismatched hashes.
- Previously approved files are no longer approved after regeneration (approval is bound to the file hash) — ask the user to re-approve.

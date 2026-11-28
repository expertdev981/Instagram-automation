---
name: produce-video
description: End-to-end playbook for producing a children's animated story video from one instruction (e.g. "Create a 60-second animated moral story about honesty for children aged 5-8 and publish it to Instagram Reels and YouTube Shorts"). Use when the user asks the studio to make a video.
---
# Produce a video

1. Start: `studio make "<instruction>"` (add `--preset test` for a fast low-res preview, `--formats reels,shorts,longform`, `--duration 60`, `--age 5-8`). The CLI prints the production id.
2. The engine runs stages in dependency order (topic → research → story → validation → storyboard → characters → scene_art → voice → timing → animation → edit → audio_mix → subtitles → render → qa → export), skipping fresh stages and retrying only failures.
3. Delegate judgement to specialists rather than doing it yourself:
   - topic/story problems → `research-agent`, `story-writer`
   - framing/motion problems → `script-director`, `animation-agent`
   - audio problems → `voice-audio-agent`; subtitles/render → `video-editor`
   - before approval → `qa-agent`; publishing → `publishing-agent`
4. If a stage fails: `studio status <id>` shows the error; fix the cause, then `studio resume <id>`.
5. Mode handling: development = dry-run only; review (default) = stop at `awaiting_approval` and ask the user to review the video in the dashboard (`studio dashboard`, http://127.0.0.1:8000); autonomous = publish on schedule only if enabled and accounts are authorised.
6. Report to the user: title, style chosen and why (05_direction.json rationale), QA result, video paths, cost (`studio costs <id>`), and what needs their action.

---
name: review-and-approve
description: Prepare a production for the user's approval in Review mode — summarise QA, show the video, and record approval bound to the exact file hash. Use when a production reaches awaiting_approval.
---
# Review and approve

1. `studio status <id>`; confirm every QA report passed (`14_qa.json`). Warnings (e.g. reading speed) should be mentioned.
2. Ask the `qa-agent` to sample frames (`ffmpeg -ss <t> -i renders/final_short.mp4 -frames:v 1 f.png`) and check them for safety, on-model characters and defects.
3. Present to the user: video path or dashboard link, title/caption/hashtags from `16_exports.json`, style rationale, cost.
4. Only when the USER approves: `studio approve <id> --by "<their name>"`. Never approve on the user's behalf.

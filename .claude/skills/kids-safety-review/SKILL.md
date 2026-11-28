---
name: kids-safety-review
description: Review any story, script, image, caption or video for children's content safety and IP issues against docs/SAFETY_POLICY.md. Use before validation sign-off, approval, or when a user supplies custom story text.
---
# Kids' safety review

1. Automated text scan: `python -c "from studio.safety import scan_text; print(scan_text(open('FILE').read()))"`.
2. Manually check against docs/SAFETY_POLICY.md hard rules (violence, fear, romance, dangerous acts, substances, language, stereotypes, false facts, commercial content, IP, voice imitation, personal data, engagement bait).
3. Age band matters: ages 2-4 get no peril at all and very simple language.
4. Cultural stories: respectful, specific details; no caricature.
5. Report findings with severity critical/warning and the stage to fix (story, scene_art, voice, export).

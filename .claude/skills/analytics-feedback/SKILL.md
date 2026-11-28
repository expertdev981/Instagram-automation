---
name: analytics-feedback
description: Collect analytics and turn them into recommendations for future topics, openings, pacing and styles. Use weekly or when the user asks what is working.
---
# Analytics feedback loop

1. `studio analytics` (needs connected accounts) → snapshots in DB, summary in `data/insights.md`.
2. Ask the `analytics-agent` to compare styles/values/durations and identify weak openings (YouTube retention curve drop in the first 10%).
3. Recommendations go into `data/insights.md`; the Research agent reads it automatically for the next topic selection.
4. Never recommend engagement bait; keep visual variety (style memory still applies).

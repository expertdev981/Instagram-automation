# Kids' Content Safety Policy

Applies to every topic, story, script, prompt, image, audio track, title, caption, tag and thumbnail the studio produces. Target audience: children aged 2–10, in age bands `2-4`, `5-8`, `8-10`.

## 1. Hard rules (automatic rejection)

| Area | Rule |
|---|---|
| Violence | No graphic violence, injury detail, blood, weapons used against characters, death on screen. Peril is allowed only if mild, brief and resolved |
| Fear | No horror, gore, jump scares, menacing close-ups for ages 2–4; mild suspense only for 5–10 |
| Sexual content | None, including innuendo or romantic content beyond friendship/family affection |
| Dangerous acts | No imitable dangerous behaviour (fire, knives, medicines, climbing heights, strangers' cars, unsafe water play) unless shown as clearly wrong with a safe resolution and no instructions |
| Substances | No alcohol, tobacco, vaping, drugs |
| Language | No profanity, slurs, insults used approvingly, body-shaming |
| Discrimination | No stereotypes about caste, religion, race, gender, disability, region or body type; cultural depictions must be respectful |
| Education | Facts must be correct; educational claims are fact-checked by the QA agent; no medical/health advice |
| Commercial | No product placement, calls to purchase, or links directing children off-platform |
| IP | No copyrighted characters, brands, franchise names, or "in the style of" living artists/studios |
| Voices | No imitation of real people; no voice cloning without a stored consent record |
| Personal data | No children's names/images/voices from real life; no requests for comments, personal details or contact |
| Engagement bait | No "comment below", "tag a friend", fake urgency, or manipulative cliffhangers aimed at children |

## 2. Required qualities

- Clear beginning, middle and end; a positive resolution; a moral or learning takeaway stated gently.
- Age-appropriate vocabulary (age band controls sentence length and word list).
- Positive role models; conflicts resolved through kindness, honesty, cooperation, courage or curiosity.
- Diverse, culturally respectful casts and settings across the catalogue.

## 3. Enforcement points

1. **Generation prompts** embed this policy (system prompt, cached).
2. **Deterministic text checks** (`studio/safety/`): blocked-term lexicon, IP blocklist, engagement-bait patterns, personal-data patterns (emails, phone numbers, URLs), reading-level heuristics.
3. **LLM safety review** (cloud tier): Claude reviews story, script and sampled keyframes against this policy and returns structured verdicts.
4. **QA gate**: any `critical` safety finding fails the video; it returns to the Story Writer / Art Director.
5. **Publishing gate**: YouTube `selfDeclaredMadeForKids=true`; Instagram captions contain no CTAs to children; provenance complete; human approval in Review mode.

## 4. Platform compliance

- **YouTube (COPPA):** every upload is self-declared *made for kids*. As a consequence YouTube turns off features such as comments, personalised ads, the notification bell, the mini-player, cards/end screens and save-to-playlist for those videos. The studio never tries to work around these restrictions.
- **Instagram:** Instagram requires users to be 13+. Content is family-friendly and addressed to parents/caregivers in captions ("A bedtime story to share with your little ones").
- **Synthetic media disclosure:** animated content is clearly not realistic; descriptions include "Animated with the help of AI tools" for transparency. YouTube's altered-content flag is configurable (`publishing.youtube.contains_synthetic_media`).

"""Story Writer Agent + script validation."""
from __future__ import annotations

import hashlib
import random
import re
from typing import TYPE_CHECKING

from ..safety import reading_level_ok, scan_text
from ..schemas import (CharacterSketch, Finding, Line, ResearchNotes, Story, StoryScene, TopicBrief,
                       ValidationReport)
from . import prompts
from .story_templates import MENTORS, NAMES, SETTINGS, SKELETONS, VALUE_TO_SKELETON, YOUNG_SPECIES

if TYPE_CHECKING:
    from ..context import StudioContext


def estimate_duration(story: Story, cut: str, wpm: int) -> float:
    words = story.word_count(cut)  # type: ignore[arg-type]
    lines = sum(len(s.lines) for s in story.scenes_for(cut))  # type: ignore[arg-type]
    scenes = len(story.scenes_for(cut))  # type: ignore[arg-type]
    extra = 4.0 + 4.0 if cut == "long" else 0.0  # intro + outro cards
    return words / wpm * 60 + lines * 0.35 + scenes * 0.9 + extra


class StoryWriterAgent:
    name = "story_writer"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def offline_story(self, brief: TopicBrief) -> Story:
        rng = random.Random(int(hashlib.sha256(brief.topic_id.encode()).hexdigest()[:12], 16))
        skel = SKELETONS[VALUE_TO_SKELETON.get(brief.value, "kindness")]
        culture = "indian" if brief.culture == "indian" else "universal"
        names = rng.sample(NAMES[culture], 2)
        species = rng.sample(YOUNG_SPECIES, 2)
        mentor_name, mentor_species = rng.choice(MENTORS[culture])
        if mentor_species in species:
            species[species.index(mentor_species)] = next(s for s in YOUNG_SPECIES if s not in species + [mentor_species])
        roles = {
            "P": CharacterSketch(char_id=names[0].lower(), name=names[0], species=species[0], role="protagonist",
                                 personality="eager, curious, big-hearted", voice_hint="bright and quick"),
            "F": CharacterSketch(char_id=names[1].lower(), name=names[1], species=species[1], role="friend",
                                 personality="cheerful, loyal, a bit silly", voice_hint="bubbly"),
            "M": CharacterSketch(char_id=re.sub(r"[^a-z]", "", mentor_name.lower()), name=mentor_name,
                                 species=mentor_species, role="mentor", personality="patient, wise, gentle",
                                 voice_hint="slow and warm"),
        }
        obj = skel["obj"][culture]
        place = SETTINGS.get(brief.setting, brief.setting)

        def fill(text: str) -> str:
            return (text.replace("{P}", roles["P"].name).replace("{F}", roles["F"].name).replace("{M}", roles["M"].name)
                    .replace("{ps}", roles["P"].species).replace("{fs}", roles["F"].species)
                    .replace("{ms}", roles["M"].species).replace("{obj}", obj).replace("{place}", place)
                    .replace("{tree}", obj.title()).replace("{fruit}", obj.title()))

        scenes: list[StoryScene] = []
        for i, (beat, tod, rs, action, mood, lines, long_only) in enumerate(skel["scenes"], start=1):
            sid = f"s{i:02d}"
            scenes.append(StoryScene(
                scene_id=sid, beat=beat, summary=fill(action), setting=brief.setting, time_of_day=tod,
                characters=[roles[r].char_id for r in rs], action=fill(action), mood=mood, longform_only=long_only,
                lines=[Line(line_id=f"{sid}_l{j}", speaker="narrator" if spk == "narrator" else roles[spk].char_id,
                            text=fill(txt), emotion=emo if emo in Line.model_fields["emotion"].annotation.__args__ else "neutral")
                       for j, (spk, emo, txt) in enumerate(lines, start=1)],
            ))
        title = fill(skel["title"])
        return Story(title=title, logline=f"{roles['P'].name} the {roles['P'].species} learns about {brief.value}.",
                     genre=brief.genre, value=brief.value, moral=skel["moral"], age_band=brief.age_band,
                     culture=brief.culture, characters=list(roles.values()), scenes=scenes, generator="offline-template")

    def write(self, brief: TopicBrief, notes: ResearchNotes, feedback: list[Finding] | None = None) -> Story:
        wpm = self.ctx.settings.production.words_per_minute.get(brief.age_band, 130)
        words = int(brief.target_duration_s / 60 * wpm * 0.85)
        long = "longform" in brief.formats
        long_words = int(self.ctx.settings.production.default_long_duration_s / 60 * wpm * 0.85)
        fb = "\n".join(f"- [{f.severity}] {f.message}" for f in (feedback or [])) or "(none)"
        prompt = (f"Topic brief: {brief.model_dump_json()}\nResearch: {notes.model_dump_json()}\n"
                  f"Short cut: about {words} words of narration+dialogue across 6-10 scenes (excluding longform_only scenes).\n"
                  + (f"Long cut: add longform_only scenes so the total is about {long_words} words.\n" if long else
                     "No longform_only scenes are needed.\n")
                  + f"Use 2-4 characters with original names. Fix these reviewer findings if any:\n{fb}")
        story = self.ctx.llm.structured(agent=self.name, stage="story", system=prompts.STORY, prompt=prompt,
                                        schema=Story, offline=lambda: self.offline_story(brief))
        story.generator = self.ctx.llm.generator_label
        return story

    # ------------------------------------------------------------------ validation (stage 4)
    def validate(self, story: Story, brief: TopicBrief) -> ValidationReport:
        findings: list[Finding] = []
        ids = {c.char_id for c in story.characters}
        for sc in story.scenes:
            for ln in sc.lines:
                findings += scan_text(ln.text, f"{sc.scene_id}/{ln.line_id}", stage="story", scene_id=sc.scene_id)
                if ln.speaker != "narrator" and ln.speaker not in ids:
                    findings.append(Finding(check="speaker", severity="critical", stage="story", scene_id=sc.scene_id,
                                            message=f"{ln.line_id}: unknown speaker '{ln.speaker}'"))
                if len(ln.text.split()) > 22:
                    findings.append(Finding(check="line_length", severity="warning", stage="story", scene_id=sc.scene_id,
                                            message=f"{ln.line_id}: {len(ln.text.split())} words is long for a subtitle"))
            for cid in sc.characters:
                if cid not in ids:
                    findings.append(Finding(check="character", severity="critical", stage="story", scene_id=sc.scene_id,
                                            message=f"{sc.scene_id}: unknown character '{cid}'"))
            if not sc.lines:
                findings.append(Finding(check="empty_scene", severity="critical", stage="story", scene_id=sc.scene_id,
                                        message=f"{sc.scene_id} has no lines"))
        findings += scan_text(f"{story.title} {story.logline} {story.moral}", "title/logline/moral", stage="story")
        beats = [s.beat for s in story.scenes_for("short")]
        if not story.moral.strip():
            findings.append(Finding(check="moral", severity="critical", stage="story", message="moral missing"))
        if len(beats) < 5:
            findings.append(Finding(check="structure", severity="critical", stage="story",
                                    message=f"only {len(beats)} scenes in short cut (min 5)"))
        if beats and beats[0] not in ("hook", "setup"):
            findings.append(Finding(check="structure", severity="warning", stage="story", message="does not open with a hook"))
        if not any(b in ("resolution", "moral") for b in beats):
            findings.append(Finding(check="structure", severity="critical", stage="story", message="no resolution"))
        sentences = [ln.text for s in story.scenes for ln in s.lines]
        rl_ok, rl_detail = reading_level_ok(sentences, story.age_band)
        if not rl_ok:
            findings.append(Finding(check="reading_level", severity="warning", stage="story", message=rl_detail))
        wpm = self.ctx.settings.production.words_per_minute.get(story.age_band, 130)
        est = {"short": round(estimate_duration(story, "short", wpm), 1)}
        target = brief.target_duration_s
        if abs(est["short"] - target) / target > 0.35:
            sev = "warning" if story.generator == "offline-template" else "critical"
            findings.append(Finding(check="duration", severity=sev, stage="story",
                                    message=f"short cut estimated {est['short']}s vs target {target}s"))
        if est["short"] > self.ctx.settings.production.short_max_duration_s:
            findings.append(Finding(check="duration", severity="critical", stage="story",
                                    message=f"short cut {est['short']}s exceeds platform cap"))
        if "longform" in brief.formats:
            est["long"] = round(estimate_duration(story, "long", wpm), 1)

        # LLM review (cloud tier only; offline returns no extra findings)
        review = self.ctx.llm.structured(
            agent="script_validator", stage="validation", system=prompts.REVIEW,
            prompt=f"Review this story for ages {story.age_band}:\n{story.model_dump_json()}",
            schema=ValidationReport, offline=lambda: ValidationReport(passed=True), cheap=False)
        for f in review.findings:
            f.stage = f.stage or "story"
        findings += review.findings
        passed = not any(f.severity == "critical" for f in findings)
        return ValidationReport(passed=passed, findings=findings, reading_level_ok=rl_ok, estimated_duration_s=est)

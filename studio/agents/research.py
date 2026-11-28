"""Research Agent: topic discovery, de-duplication, topic database, story research."""
from __future__ import annotations

import hashlib
import random
import re
from typing import TYPE_CHECKING

from pydantic import BaseModel
from sqlalchemy import select

from ..db import Topic
from ..safety import is_clean, scan_text
from ..schemas import Fact, ResearchNotes, TopicBrief
from . import prompts
from .story_templates import SETTINGS, SKELETONS, VALUE_TO_SKELETON

if TYPE_CHECKING:
    from ..context import StudioContext

GENRE_WORDS = {
    "honest": "honesty", "truth": "honesty", "lie": "honesty", "kind": "kindness", "help": "kindness",
    "brave": "courage", "courage": "courage", "afraid": "courage", "share": "sharing", "sharing": "sharing",
    "patien": "patience", "wait": "patience", "team": "teamwork", "together": "teamwork", "grat": "gratitude",
    "thank": "gratitude", "persever": "perseverance", "respect": "respect", "responsib": "responsibility",
    "curio": "curiosity", "empath": "empathy", "forgiv": "forgiveness",
}
GENRE_HINTS = {
    "bedtime": "bedtime", "fairy": "fairy_tale", "animal": "animal_adventure", "educat": "educational",
    "friend": "friendship", "funny": "funny", "fantasy": "fantasy", "folktale": "indian_folktale",
    "panchatantra": "indian_folktale", "moral": "moral",
}


class ParsedInstruction(BaseModel):
    value: str | None = None
    genre: str | None = None
    age_band: str | None = None
    duration_s: int | None = None
    formats: list[str] = []
    culture: str | None = None
    topic_text: str = ""


def parse_instruction(text: str) -> ParsedInstruction:
    """Rule-based parse of a natural-language production request."""
    t = text.lower()
    out = ParsedInstruction(topic_text=text.strip())
    for k, v in GENRE_WORDS.items():
        if k in t:
            out.value = v
            break
    for k, v in GENRE_HINTS.items():
        if k in t:
            out.genre = v
            break
    if m := re.search(r"(\d{1,3})\s*[-–to ]+\s*(\d{1,3})\s*(?:years?|yrs?)?", t):
        lo, hi = int(m.group(1)), int(m.group(2))
        if 1 <= lo <= 12 and lo < hi <= 13:
            out.age_band = "2-4" if hi <= 4 else ("8-10" if lo >= 8 else "5-8")
    if m := re.search(r"(\d{1,3})\s*-?\s*(second|sec|s\b)", t):
        out.duration_s = int(m.group(1))
    elif m := re.search(r"(\d{1,2})\s*-?\s*minute", t):
        out.duration_s = int(m.group(1)) * 60
    fmts = []
    if "reel" in t or "instagram" in t:
        fmts.append("reels")
    if "short" in t:
        fmts.append("shorts")
    if "long" in t or "16:9" in t or ("youtube" in t and "short" not in t):
        fmts.append("longform")
    out.formats = fmts
    if any(w in t for w in ("indian", "india", "panchatantra", "diwali", "village", "hindi")):
        out.culture = "indian"
    return out


def _keywords(*texts: str) -> set[str]:
    stop = {"the", "and", "a", "an", "of", "to", "for", "in", "on", "with", "story", "little", "big"}
    return {w for t in texts for w in re.findall(r"[a-z]+", t.lower()) if w not in stop and len(w) > 2}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


class TopicChoice(BaseModel):
    candidates: list[TopicBrief]
    chosen_index: int


class ResearchAgent:
    name = "research"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def recent_topics(self, n: int = 60) -> list[Topic]:
        with self.ctx.db.session() as s:
            return list(s.scalars(select(Topic).where(Topic.status == "used").order_by(Topic.created_at.desc()).limit(n)))

    def is_duplicate(self, brief: TopicBrief, threshold: float = 0.6) -> bool:
        kw = _keywords(brief.title, brief.moral, " ".join(brief.keywords))
        return any(jaccard(kw, _keywords(t.title, t.moral, " ".join(t.keywords or []))) >= threshold
                   for t in self.recent_topics())

    def select_topic(self, instruction: str, defaults: dict) -> TopicBrief:
        parsed = parse_instruction(instruction)
        recent = self.recent_topics()
        used_values = [t.value for t in recent[:6]]
        seed = int(hashlib.sha256((self.ctx.production_id + instruction).encode()).hexdigest()[:12], 16)
        rng = random.Random(seed)

        def offline() -> TopicBrief:
            value = parsed.value or next((v for v in rng.sample(list(SKELETONS), len(SKELETONS)) if v not in used_values),
                                         rng.choice(list(SKELETONS)))
            culture = parsed.culture or rng.choice(["universal", "universal", "indian"])
            genre = parsed.genre or ("indian_folktale" if culture == "indian" and rng.random() < 0.5 else "moral")
            setting = "village" if culture == "indian" else rng.choice(list(SETTINGS))
            skel = SKELETONS[VALUE_TO_SKELETON.get(value, value)]
            title = skel["title"].replace("{P}", "A Little Friend").replace("{tree}", "Tree").replace("{fruit}", "Treats")
            return TopicBrief(
                topic_id=f"t_{self.ctx.production_id}", title=title, genre=genre, value=value, moral=skel["moral"],
                age_band=parsed.age_band or defaults.get("age_band", "5-8"), culture=culture, setting=setting,
                keywords=sorted(_keywords(title, value, setting, genre))[:8],
                target_duration_s=parsed.duration_s or defaults["duration_s"],
                formats=parsed.formats or defaults["formats"],
                rationale=f"Offline selection: value '{value}' not used in the last {len(used_values)} productions.",
            )

        recent_titles = "\n".join(f"- {t.title} ({t.value}, {t.genre})" for t in recent[:30]) or "- (none yet)"
        insights = self._latest_insights()
        prompt = (f"Production request: {instruction!r}\n"
                  f"Parsed hints: {parsed.model_dump_json()}\n"
                  f"Defaults: duration {defaults['duration_s']}s, formats {defaults['formats']}, age band {defaults.get('age_band', '5-8')}\n"
                  f"Recently used topics (avoid repeating):\n{recent_titles}\n"
                  f"Analytics insights:\n{insights}\n"
                  f"Propose 3 candidate topics as TopicBrief objects (topic_id 't_{self.ctx.production_id}_<n>'), "
                  f"honouring every explicit requirement in the request, and choose the best one.")

        def offline_choice() -> TopicChoice:
            return TopicChoice(candidates=[offline()], chosen_index=0)

        choice = self.ctx.llm.structured(agent=self.name, stage="topic", system=prompts.RESEARCH, prompt=prompt,
                                         schema=TopicChoice, offline=offline_choice)
        ranked = [choice.candidates[min(choice.chosen_index, len(choice.candidates) - 1)]] + choice.candidates
        for brief in ranked:
            if is_clean(f"{brief.title} {brief.moral} {' '.join(brief.keywords)}") and not self.is_duplicate(brief):
                brief.topic_id = f"t_{self.ctx.production_id}"
                return brief
        brief = offline()
        brief.rationale += " (LLM candidates rejected by safety/duplicate checks)"
        return brief

    def _latest_insights(self) -> str:
        path = self.ctx.settings.data_dir / "insights.md"
        return path.read_text()[:3000] if path.exists() else "(no analytics yet)"

    def record_topic(self, brief: TopicBrief, status: str = "used") -> None:
        with self.ctx.db.session() as s:
            t = s.get(Topic, brief.topic_id) or Topic(id=brief.topic_id)
            t.title, t.genre, t.value, t.moral = brief.title, brief.genre, brief.value, brief.moral
            t.age_band, t.culture, t.setting, t.keywords = brief.age_band, brief.culture, brief.setting, brief.keywords
            t.status, t.source = status, self.ctx.llm.name
            s.merge(t)

    def research(self, brief: TopicBrief) -> ResearchNotes:
        def offline() -> ResearchNotes:
            notes = ResearchNotes(
                themes=[brief.value, brief.genre.replace("_", " "), f"life in the {brief.setting}"],
                cultural_notes=(["Use respectful, everyday Indian village details: clay pots, mango trees, rangoli, diyas.",
                                 "Elders are addressed warmly (Dadi, Nana, Mausi)."] if brief.culture == "indian" else
                                ["Keep settings universal and inclusive."]),
                facts_to_verify=[Fact(claim="Seeds need water, sunlight and time to sprout", verified=True)]
                if brief.value in ("patience", "perseverance") else [],
                originality_guardrails=["Original characters and names", "Original dialogue", "No franchise references"],
                audience_hooks=["Start on a surprising sound or action", "Ask a gentle question in the first line"],
                avoid=["Peril longer than one scene", "Mocking any character", "Unsafe climbing details"],
            )
            return notes

        prompt = (f"Research this topic for an original children's story.\nTopic: {brief.model_dump_json()}\n"
                  "List themes, cultural notes, facts that must be verified (mark verified=true only for well-established "
                  "facts), originality guardrails, 3-second hook ideas and things to avoid.")
        notes = self.ctx.llm.structured(agent=self.name, stage="research", system=prompts.RESEARCH, prompt=prompt,
                                        schema=ResearchNotes, offline=offline)
        for f in notes.facts_to_verify:
            for finding in scan_text(f.claim, "research fact"):
                if finding.severity == "critical":
                    f.verified = False
        return notes

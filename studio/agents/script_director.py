"""Script Director Agent: story -> production storyboard (shots, camera, actions, backgrounds, SFX)."""
from __future__ import annotations

import hashlib
import random
import re
from typing import TYPE_CHECKING

from ..schemas import (BackgroundSpec, CharacterAction, CreativeDirection, SfxCue, Shot, Story, Storyboard,
                       StoryboardScene)
from . import prompts

if TYPE_CHECKING:
    from ..context import StudioContext

BACKGROUND_KINDS = ("forest", "village", "river", "meadow", "garden", "house", "night_sky", "mountain", "beach",
                    "jungle", "desert", "palace", "school", "farm")
SETTING_MAP = {"riverbank": "river", "stream": "river", "seaside": "beach", "ocean": "beach", "hill": "meadow",
               "hilltop": "meadow", "valley": "mountain", "home": "house", "kitchen": "house", "field": "farm",
               "park": "garden", "woods": "forest", "sky": "night_sky"}
ACTION_WORDS = [("run", "run"), ("walk", "walk_across"), ("jump", "jump"), ("hop", "hop"), ("wave", "wave"),
                ("cheer", "cheer"), ("bow", "bow"), ("sit", "sit"), ("sleep", "sleep"), ("dance", "dance"),
                ("think", "think"), ("look", "look_around"), ("peek", "look_around"), ("climb", "jump"),
                ("push", "walk_across"), ("hug", "cheer"), ("hide", "think"), ("kick", "jump"), ("smile", "nod")]
PROP_WORDS = ["pot", "matka", "kite", "tree", "bridge", "basket", "seed", "log", "lantern", "diya", "flower",
              "sunflower", "marigold", "ball", "stars", "fireflies", "picnic", "sprout", "stick", "mango", "berries"]
SFX_WORDS = [("bonk", "pop"), ("crack", "crack"), ("thump", "thump"), ("ball", "boing"), ("run", "footsteps"),
             ("push", "thump"), ("roll", "whoosh"), ("kite", "wind"), ("firefl", "sparkle"), ("glow", "chime"),
             ("sprout", "sparkle"), ("bloom", "chime"), ("rain", "rain"), ("water", "splash"), ("stream", "water"),
             ("tumbled", "boing"), ("giggl", "pop"), ("magic", "sparkle"), ("bridge", "creak")]


def normalise_kind(setting: str) -> str:
    s = setting.lower().replace(" ", "_")
    if s in BACKGROUND_KINDS:
        return s
    for k, v in SETTING_MAP.items():
        if k in s:
            return v
    for kind in BACKGROUND_KINDS:
        if kind in s:
            return kind
    return "meadow"


def _weighted(rng: random.Random, weights: dict[str, float]) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


class ScriptDirectorAgent:
    name = "script_director"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def offline_storyboard(self, story: Story, direction: CreativeDirection) -> Storyboard:
        rng = random.Random(int(hashlib.sha256((story.title + direction.style_id).encode()).hexdigest()[:12], 16))
        wpm = self.ctx.settings.production.words_per_minute.get(story.age_band, 130)
        scenes: list[StoryboardScene] = []
        prev_kind = None
        n = len(story.scenes)
        for idx, sc in enumerate(story.scenes):
            kind = normalise_kind(sc.setting)
            text = f"{sc.action} {sc.summary} " + " ".join(ln.text for ln in sc.lines)
            low = text.lower()
            props = sorted({p for p in PROP_WORDS if re.search(rf"\b{p}", low)})[:4]
            particles = "fireflies" if sc.time_of_day == "night" else ("sparkles" if any(w in low for w in ("glow", "magic", "sprout", "stars")) else
                                                                       ("leaves" if kind in ("forest", "jungle") and rng.random() < 0.4 else
                                                                        ("petals" if kind == "garden" else "none")))
            bg = BackgroundSpec(kind=kind, time_of_day=sc.time_of_day, props=props, particles=particles,
                                weather="windy" if "kite" in low else "clear")
            sfx = [SfxCue(name=name, at=0.4) for w, name in SFX_WORDS if w in low][:2]
            if sc.beat == "moral":
                sfx.append(SfxCue(name="chime", at=0.2))
            action = next((a for w, a in ACTION_WORDS if w in sc.action.lower()), "idle")
            chars = sc.characters or []
            k = max(1, len(chars))
            positions = [0.5] if k == 1 else [0.3 + 0.4 * i / (k - 1) for i in range(k)]

            groups: list[list] = []
            for ln in sc.lines:
                if groups and (len(groups[-1]) < 2 and ln.speaker == "narrator" == groups[-1][-1].speaker):
                    groups[-1].append(ln)
                else:
                    groups.append([ln])
            shots: list[Shot] = []
            for gi, grp in enumerate(groups):
                words = sum(len(ln.text.split()) for ln in grp)
                dur = round(words / wpm * 60 + 0.6 * len(grp) + 0.8, 2)
                speaker = next((ln.speaker for ln in grp if ln.speaker != "narrator"), None)
                if gi == 0 and (kind != prev_kind or idx == 0):
                    shot_type = "establishing" if idx == 0 or rng.random() < 0.5 else "wide"
                elif speaker and grp[0].emotion in ("sad", "worried", "surprised", "proud", "excited"):
                    shot_type = "close_up"
                elif len(chars) >= 2:
                    shot_type = rng.choice(["two_shot", "medium", "wide"])
                else:
                    shot_type = rng.choice(["medium", "close_up", "wide"])
                move = _weighted(rng, direction.camera_moves)
                if shot_type == "establishing" and move in ("static", "shake_gentle"):
                    move = "pan_right"
                acts = []
                for ci, cid in enumerate(chars):
                    a = action if gi == 0 and ci == 0 else ("talk" if cid == speaker else "idle")
                    emo = next((ln.emotion for ln in grp if ln.speaker == cid), grp[0].emotion if ci == 0 else "neutral")
                    facing = 1 if positions[ci] < 0.5 else -1
                    if k == 1:
                        facing = rng.choice([1, -1])
                    acts.append(CharacterAction(char_id=cid, action=a, x=round(positions[ci], 3), facing=facing, emotion=emo))
                shots.append(Shot(
                    shot_id=f"{sc.scene_id}_sh{gi + 1}", scene_id=sc.scene_id, shot_type=shot_type, camera_move=move,
                    planned_duration_s=dur, line_ids=[ln.line_id for ln in grp], actions=acts,
                    focus=speaker or (chars[0] if chars else None), background=bg, sfx=sfx if gi == 0 else [],
                    hero=sc.beat == "climax" and gi == 0,
                ))
            prev_kind = kind
            trans = rng.choice(direction.transitions) if idx < n - 1 else "fadeblack"
            scenes.append(StoryboardScene(scene_id=sc.scene_id, beat=sc.beat, shots=shots, transition_out=trans,
                                          longform_only=sc.longform_only))
        return Storyboard(scenes=scenes)

    def repair(self, sb: Storyboard, story: Story, direction: CreativeDirection) -> Storyboard:
        """Make an LLM storyboard consistent with the story (every line exactly once, valid ids)."""
        by_scene = {s.scene_id: s for s in story.scenes}
        fixed: list[StoryboardScene] = []
        offline = {s.scene_id: s for s in self.offline_storyboard(story, direction).scenes}
        for sc in story.scenes:
            cand = next((x for x in sb.scenes if x.scene_id == sc.scene_id), None)
            if cand is None or not cand.shots:
                fixed.append(offline[sc.scene_id])
                continue
            valid_lines = [ln.line_id for ln in by_scene[sc.scene_id].lines]
            seen: set[str] = set()
            for sh in cand.shots:
                sh.scene_id = sc.scene_id
                sh.line_ids = [l for l in sh.line_ids if l in valid_lines and not (l in seen or seen.add(l))]
                sh.actions = [a for a in sh.actions if a.char_id in sc.characters]
                sh.background.kind = normalise_kind(sh.background.kind)
                if sh.camera_move not in direction.camera_moves and sh.shot_type != "establishing":
                    sh.camera_move = max(direction.camera_moves, key=direction.camera_moves.get)  # type: ignore[arg-type]
            missing = [l for l in valid_lines if l not in seen]
            if missing:
                cand.shots[-1].line_ids += missing
            if cand.transition_out not in direction.transitions:
                cand.transition_out = direction.transitions[0]
            cand.longform_only = sc.longform_only
            cand.beat = sc.beat
            fixed.append(cand)
        fixed[-1].transition_out = "fadeblack"
        return Storyboard(scenes=fixed, intro_card=sb.intro_card, outro_card=sb.outro_card)

    def storyboard(self, story: Story, direction: CreativeDirection) -> Storyboard:
        prompt = (f"Story: {story.model_dump_json()}\nCreative direction: style {direction.style_name}, camera language "
                  f"{direction.camera_language}, allowed camera moves {list(direction.camera_moves)}, transitions "
                  f"{direction.transitions}, pacing {direction.pacing}.\nBackground kinds: {list(BACKGROUND_KINDS)}.\n"
                  "Produce the storyboard. Every line_id must appear in exactly one shot of its own scene.")
        sb = self.ctx.llm.structured(agent=self.name, stage="storyboard", system=prompts.DIRECTOR, prompt=prompt,
                                     schema=Storyboard, offline=lambda: self.offline_storyboard(story, direction))
        return self.repair(sb, story, direction)

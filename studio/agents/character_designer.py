"""Character Designer Agent: sketches -> locked CharacterSpecs + reference sheets + voices."""
from __future__ import annotations

import hashlib
import random
from typing import TYPE_CHECKING

from ..creative.library import CHARACTER_VOICES
from ..render.character import SPECIES_COLORS, TEMPLATES, reference_sheet
from ..render.color import contrast, hex_rgba
from ..schemas import CharacterBible, CharacterSpec, CreativeDirection, Story

if TYPE_CHECKING:
    from ..context import StudioContext

SPECIES_ALIASES = {
    "bunny": "rabbit", "hare": "rabbit", "tiger": "lion", "cub": "bear", "goat": "deer", "fawn": "deer",
    "kitten": "cat", "puppy": "dog", "parrot": "owl", "sparrow": "duck", "bird": "duck", "hen": "duck",
    "chick": "duck", "turtle": "tortoise", "rat": "mouse", "boy": "child", "girl": "child", "kid": "child",
    "squirrel": "squirrel", "crow": "owl", "toad": "frog", "ape": "monkey", "langur": "monkey",
}
SIZE = {"elephant": 1.25, "bear": 1.12, "lion": 1.08, "deer": 1.05, "child": 1.0, "dog": 0.95, "fox": 0.95,
        "peacock": 1.0, "monkey": 0.92, "rabbit": 0.9, "owl": 0.85, "cat": 0.85, "penguin": 0.85, "tortoise": 0.78,
        "duck": 0.8, "squirrel": 0.75, "hedgehog": 0.72, "frog": 0.72, "mouse": 0.68}
PITCH = {"mouse": 1.1, "squirrel": 1.08, "hedgehog": 1.06, "frog": 1.05, "duck": 1.06, "rabbit": 1.04,
         "elephant": 0.94, "bear": 0.95, "lion": 0.95}
SKIN_TONES = ["#F1C27D", "#E0AC69", "#C68642", "#8D5524", "#B07150", "#D9A27E"]
HAIR_COLOURS = ["#2B1D16", "#4A2E1E", "#1C1C1C", "#7A4B2A", "#C68B3C"]


def resolve_species(name: str) -> str:
    n = name.lower().strip()
    if n in TEMPLATES:
        return n
    for k, v in SPECIES_ALIASES.items():
        if k in n:
            return v
    for t in TEMPLATES:
        if t in n:
            return t
    return "bear"


class CharacterDesignerAgent:
    name = "character_designer"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def design(self, story: Story, direction: CreativeDirection) -> CharacterBible:
        rng = random.Random(int(hashlib.sha256((story.title + direction.style_id).encode()).hexdigest()[:12], 16))
        pal = direction.palette
        accents = list(pal.accents)
        rng.shuffle(accents)
        ground = hex_rgba(pal.ground)
        voices = [v for v in CHARACTER_VOICES if v != direction.narrator_voice]
        specs: list[CharacterSpec] = []
        for i, sk in enumerate(story.characters):
            species = resolve_species(sk.species)
            colors = dict(SPECIES_COLORS[species])
            if species == "child":
                skin = rng.choice(SKIN_TONES)
                colors.update(body=skin, belly=skin, inner=skin, nose=skin, hair=rng.choice(HAIR_COLOURS))
            # outfit colour: palette accent with the best contrast against the ground
            outfit = max(accents, key=lambda a: contrast(hex_rgba(a), ground) + (0.5 if a not in
                         [s.colors.get("outfit") for s in specs] else -5))
            colors["outfit"] = outfit
            colors["outfit2"] = next(a for a in pal.accents if a != outfit)
            colors["eye"] = "#2B1D16"
            if species in ("tortoise", "lion"):
                colors["accent"] = "#7A5233" if species == "tortoise" else "#9C5B1E"
            if story.culture == "indian":
                garment = "shawl" if sk.role == "mentor" else rng.choice(["kurta", "kurta", "dress", "scarf"])
            else:
                garment = {"mentor": rng.choice(["shawl", "vest"]), "protagonist": rng.choice(["scarf", "vest", "none", "dress"])}.get(
                    sk.role, rng.choice(["none", "scarf", "vest", "shirt"]))
            if species in ("peacock", "penguin", "duck", "owl") and garment in ("kurta", "dress", "shirt"):
                garment = "scarf"
            accessory = "glasses" if sk.role == "mentor" and species not in ("elephant",) else rng.choice(
                ["none", "bow", "flower", "hat", "none"])
            if story.culture == "indian" and species == "child" and rng.random() < 0.5:
                accessory = "bindi"
            features = {"eyes": "big" if sk.role in ("protagonist", "friend") else "normal",
                        "blush": "yes" if sk.role != "mentor" else "no"}
            if species == "child":
                features["hair"] = rng.choice(["short", "curly", "braids", "bun"])
            if sk.role == "mentor":
                voice = "bm_george" if direction.narrator_voice != "bm_george" else "bf_isabella"
                speed = 0.9
            else:
                voice = voices[i % len(voices)]
                speed = 1.05 if sk.role == "protagonist" else 1.0
            spec = CharacterSpec(
                char_id=sk.char_id, name=sk.name, species=species, template=species, colors=colors,
                proportions={"scale": SIZE.get(species, 1.0) * (1.08 if sk.role == "mentor" else 1.0),
                             "head": 1.08 if sk.role in ("protagonist", "friend") else 1.0},
                features=features, outfit=garment, accessory=accessory, voice_id=voice, voice_speed=speed,
                voice_pitch=PITCH.get(species, 1.0), personality=sk.personality,
            )
            spec.prompt = (f"{spec.name}, an original cartoon {species} character, {garment} in {outfit}, "
                           f"{accessory if accessory != 'none' else 'no accessories'}, body colour {colors['body']}, "
                           f"{direction.style_name} style, friendly expression, full body, plain background")
            specs.append(spec)
        bible = CharacterBible(characters=specs)
        for spec in specs:
            sheet = reference_sheet(spec, direction.palette.outline, max(1.5, direction.rendering.outline_px),
                                    direction.rendering.shading, size=384)
            path = self.ctx.workspace.path("characters", f"{spec.char_id}_sheet.png")
            sheet.convert("RGB").save(path)
            self.ctx.record_asset(path, "character_sheet", "procedural-rig", "studio-original (generated)", model="rig-v1")
            bible.reference_sheets[spec.char_id] = self.ctx.workspace.rel(path)
            bible.hashes[spec.char_id] = spec.spec_hash
        return bible

"""Style, palette, typography and voice libraries used by the Creative Direction Engine."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..schemas import Palette, Rendering

FONTS = {
    "Fredoka": "Fredoka.ttf",
    "Andika": "Andika-Bold.ttf",
    "Baloo 2": "Baloo2.ttf",
    "Patrick Hand": "PatrickHand-Regular.ttf",
    "Mali": "Mali-Bold.ttf",
    "Comic Neue": "ComicNeue-Bold.ttf",
    "Kalam": "Kalam-Bold.ttf",
    "Nunito": "Nunito.ttf",
    "Cinzel Decorative": "CinzelDecorative-Bold.ttf",
}

# FFmpeg xfade transition names grouped by feel.
TRANSITIONS = {
    "fade", "dissolve", "fadeblack", "fadewhite", "wipeleft", "wiperight", "wipeup", "slideleft", "slideright",
    "slideup", "slidedown", "circleopen", "circlecrop", "radial", "smoothleft", "smoothup", "zoomin", "hblur",
    "vertopen", "horzopen",
}


def _p(name, family, sky, ground, foliage, accents, outline="#2B2B2B", text="#FFFFFF", text_outline="#2B2B2B"):
    return Palette(name=name, family=family, sky_top=sky[0], sky_bottom=sky[1], ground=ground[0], ground_dark=ground[1],
                   foliage=foliage, accents=accents, outline=outline, text=text, text_outline=text_outline)


PALETTES: dict[str, Palette] = {p.name: p for p in [
    _p("sunny_meadow", "bright", ("#6FC3F0", "#D9F2FF"), ("#7CC85A", "#4E9A3A"), ["#3E8E41", "#5DB85F", "#8FD16A"], ["#FF6B6B", "#FFD93D", "#6BCBFF", "#C77DFF"]),
    _p("candy_pop", "bright", ("#FF9FD2", "#FFE3F1"), ("#9BE15D", "#5DBB3F"), ["#2EC4B6", "#56E39F", "#B5F44A"], ["#FF5D8F", "#FFD23F", "#3BCEAC", "#7B5CFF"], outline="#3A2E5C", text_outline="#3A2E5C"),
    _p("golden_hour", "warm", ("#FFB36B", "#FFE6B8"), ("#C9A227", "#8C6D12"), ["#6B8E23", "#8FB339", "#B5C94C"], ["#E4572E", "#F3A712", "#A8201A", "#29335C"], outline="#3B2414", text_outline="#3B2414"),
    _p("moonlit_blue", "night", ("#0B1D51", "#3A5BA0"), ("#24476B", "#13304A"), ["#1F4E5F", "#2C6E7F", "#3F8E8C"], ["#FFE66D", "#F7F7FF", "#B8B8FF", "#FF9F1C"], outline="#0A0F24", text="#FFF7D6", text_outline="#0A0F24"),
    _p("pastel_dream", "pastel", ("#BDE0FE", "#FFF1F7"), ("#CDEAC0", "#A9D19E"), ["#B5E2B8", "#CFE8C4", "#E2F0CB"], ["#FFAFCC", "#CDB4DB", "#A2D2FF", "#FFE5A5"], outline="#6D6875", text_outline="#6D6875"),
    _p("spring_blossom", "pastel", ("#A0E7E5", "#FFF6FB"), ("#B4F8C8", "#7FD8A4"), ["#7FD8A4", "#A0E7A0", "#C8F7C5"], ["#FBE7C6", "#FFAEBC", "#B4A0E5", "#FF8FAB"], outline="#5B5F97", text_outline="#5B5F97"),
    _p("autumn_harvest", "earthy", ("#F6C177", "#FDF0D5"), ("#BC6C25", "#7F4F24"), ["#DDA15E", "#BC6C25", "#606C38"], ["#9B2226", "#EE9B00", "#283618", "#CA6702"], outline="#3D2B1F", text_outline="#3D2B1F"),
    _p("jungle_emerald", "lush", ("#7AD3C7", "#E0FFF7"), ("#2D6A4F", "#1B4332"), ["#2D6A4F", "#40916C", "#52B788"], ["#FFB703", "#FB8500", "#E63946", "#8338EC"], outline="#081C15", text_outline="#081C15"),
    _p("ocean_breeze", "cool", ("#48CAE4", "#CAF0F8"), ("#F2D7A6", "#D4A373"), ["#2A9D8F", "#52B69A", "#76C893"], ["#FF6F59", "#FFD166", "#118AB2", "#073B4C"], outline="#073B4C", text_outline="#073B4C"),
    _p("desert_sunset", "warm", ("#F76B5E", "#FFD6A5"), ("#E9C46A", "#C08A3E"), ["#8A9A5B", "#A3B18A", "#606C38"], ["#E76F51", "#264653", "#F4A261", "#9D4EDD"], outline="#3C1518", text_outline="#3C1518"),
    _p("madhubani_earth", "indian", ("#F4DFB6", "#FBF1DD"), ("#D9A441", "#A8741A"), ["#1E5631", "#4C9A2A", "#76BA1B"], ["#C0392B", "#F1C40F", "#1F3A93", "#E67E22"], outline="#1A1A1A", text="#FFF8E7", text_outline="#5A1A0A"),
    _p("royal_peacock", "indian", ("#0F4C5C", "#5FA8A0"), ("#9A8C4A", "#6B5E2E"), ["#1B7F5E", "#2A9D8F", "#3BB273"], ["#D4AF37", "#C2185B", "#1565C0", "#FF8F00"], outline="#11151C", text="#FFF4D6", text_outline="#11151C"),
    _p("frosty_winter", "cool", ("#A9D6E5", "#F1FAFF"), ("#E8F1F8", "#C6D8E4"), ["#2C5F5D", "#3E7C78", "#5E9C95"], ["#E63946", "#457B9D", "#FFB4A2", "#1D3557"], outline="#1D3557", text_outline="#1D3557"),
    _p("enchanted_violet", "fantasy", ("#3C096C", "#C77DFF"), ("#5A189A", "#3C096C"), ["#7B2CBF", "#9D4EDD", "#56CFE1"], ["#FFD60A", "#72EFDD", "#FF70A6", "#F8F7FF"], outline="#10002B", text="#FFF6D5", text_outline="#10002B"),
    _p("storybook_vintage", "muted", ("#C9D6DF", "#F5EFE6"), ("#A3B18A", "#6B7F5A"), ["#588157", "#3A5A40", "#A3B18A"], ["#B56576", "#E5989B", "#6D597A", "#EAAC8B"], outline="#3E2F26", text="#FFFDF7", text_outline="#3E2F26"),
]}


@dataclass(frozen=True)
class StyleDef:
    id: str
    name: str
    rendering: Rendering
    genres: tuple[str, ...]
    palette_families: tuple[str, ...]
    fonts: tuple[str, ...]
    title_fonts: tuple[str, ...]
    transitions: tuple[str, ...]
    camera_language: str
    music_modes: tuple[str, ...]
    instruments: tuple[str, ...]
    sfx_palette: str
    pacing: str
    subtitle: dict = field(default_factory=dict)
    cultures: tuple[str, ...] = ()
    moods: tuple[str, ...] = ()
    composition: str = "rule_of_thirds"


STYLES: dict[str, StyleDef] = {s.id: s for s in [
    StyleDef("cartoon_3d", "3D cartoon animation",
             Rendering(shading="soft3d", outline_px=0, texture="none", saturation=1.1, vignette=0.1),
             ("funny", "animal_adventure", "friendship", "educational", "moral"), ("bright", "lush", "cool"),
             ("Fredoka", "Baloo 2"), ("Fredoka", "Baloo 2"), ("circleopen", "slideleft", "zoomin", "fade"),
             "dynamic", ("major", "mixolydian"), ("marimba", "pluck", "bass", "shaker"), "cartoon", "brisk",
             {"box": False, "karaoke": True, "position": "lower_third"}, moods=("playful", "excited")),
    StyleDef("hand_drawn_2d", "2D hand-drawn animation",
             Rendering(shading="flat", outline_px=4, texture="crayon", line_boil=0.8, frame_step=2),
             ("funny", "friendship", "moral", "educational", "animal_adventure"), ("bright", "warm", "earthy"),
             ("Patrick Hand", "Comic Neue"), ("Patrick Hand", "Comic Neue"), ("wipeleft", "slideright", "fade"),
             "storybook", ("major", "pentatonic"), ("pluck", "glockenspiel", "bass"), "cartoon", "medium",
             {"box": True, "position": "bottom"}),
    StyleDef("watercolor_storybook", "Watercolour storybook",
             Rendering(shading="flat", outline_px=1.5, texture="watercolor", saturation=0.85, vignette=0.2, border="storybook"),
             ("bedtime", "fairy_tale", "moral", "friendship"), ("pastel", "muted", "warm", "night"),
             ("Andika", "Mali"), ("Mali", "Andika"), ("dissolve", "fade", "fadewhite"),
             "gentle", ("lullaby", "lydian"), ("music_box", "pad", "harp"), "natural", "slow",
             {"box": False, "position": "lower_third"}, moods=("calm", "sleepy", "tender")),
    StyleDef("clay", "Clay animation",
             Rendering(shading="soft3d", outline_px=0, texture="clay", frame_step=2, line_boil=0.35, saturation=1.05),
             ("funny", "animal_adventure", "friendship", "educational"), ("bright", "earthy", "warm"),
             ("Baloo 2", "Fredoka"), ("Baloo 2",), ("circlecrop", "slideup", "fade"),
             "dynamic", ("mixolydian", "major"), ("marimba", "bass", "woodblock"), "cartoon", "brisk",
             {"box": True, "position": "bottom", "karaoke": True}),
    StyleDef("paper_cut", "Paper-cut animation",
             Rendering(shading="flat", outline_px=0, texture="paper", frame_step=2, cutout_shadow=True, border="paper_edge"),
             ("fairy_tale", "cultural", "indian_folktale", "moral", "animal_adventure"), ("earthy", "indian", "muted", "warm"),
             ("Mali", "Kalam"), ("Kalam", "Mali"), ("slideleft", "wipeup", "radial"),
             "storybook", ("pentatonic", "dorian"), ("pluck", "flute", "pad"), "natural", "medium",
             {"box": True, "position": "bottom"}, cultures=("indian", "west_african", "japanese", "chinese")),
    StyleDef("soft_pastel", "Soft pastel animation",
             Rendering(shading="gradient", outline_px=2, texture="pastel", saturation=0.72, vignette=0.18),
             ("bedtime", "friendship", "moral", "fairy_tale"), ("pastel",),
             ("Nunito", "Andika"), ("Nunito",), ("fade", "dissolve"),
             "gentle", ("lullaby", "major"), ("music_box", "pad", "celesta"), "minimal", "slow",
             {"box": False, "position": "lower_third"}, moods=("calm", "sleepy")),
    StyleDef("cinematic_fantasy", "Cinematic fantasy animation",
             Rendering(shading="soft3d", outline_px=0, texture="grain", glow=0.6, vignette=0.35, saturation=1.05),
             ("fantasy", "fairy_tale", "animal_adventure"), ("fantasy", "night", "cool"),
             ("Nunito", "Andika"), ("Cinzel Decorative",), ("fadeblack", "dissolve", "zoomin", "hblur"),
             "cinematic", ("lydian", "dorian"), ("strings", "harp", "celesta", "pad"), "magical", "medium",
             {"box": False, "position": "bottom"}, moods=("wonder", "brave")),
    StyleDef("indian_traditional", "Traditional Indian illustration",
             Rendering(shading="flat", outline_px=4, texture="paper", border="madhubani", saturation=1.0),
             ("indian_folktale", "cultural", "moral", "animal_adventure"), ("indian",),
             ("Kalam", "Baloo 2"), ("Kalam",), ("radial", "circleopen", "fade"),
             "storybook", ("raga_bhupali",), ("tanpura", "flute", "tabla", "pluck"), "natural", "medium",
             {"box": True, "position": "bottom"}, cultures=("indian",)),
    StyleDef("storybook_classic", "Classic storybook",
             Rendering(shading="gradient", outline_px=3, texture="grain", border="storybook", vignette=0.25),
             ("fairy_tale", "moral", "bedtime", "friendship"), ("muted", "warm", "pastel"),
             ("Andika", "Nunito"), ("Cinzel Decorative", "Andika"), ("slideleft", "fade"),
             "storybook", ("major", "lydian"), ("strings", "flute", "harp"), "natural", "slow",
             {"box": False, "position": "lower_third"}),
    StyleDef("hybrid_collage", "Hybrid collage animation",
             Rendering(shading="soft3d", outline_px=2, texture="paper", saturation=1.08, cutout_shadow=True),
             ("educational", "funny", "fantasy", "friendship"), ("bright", "cool", "lush"),
             ("Fredoka", "Mali"), ("Fredoka",), ("slidedown", "circleopen", "wiperight", "smoothleft"),
             "dynamic", ("mixolydian", "major", "pentatonic"), ("pluck", "marimba", "bass", "shaker"), "cartoon", "brisk",
             {"box": True, "karaoke": True, "position": "lower_third"}),
]}

CAMERA_WEIGHTS = {
    "gentle": {"static": 2, "push_in": 3, "drift": 3, "pan_left": 1, "pan_right": 1, "pull_out": 1},
    "dynamic": {"push_in": 2, "pan_left": 2, "pan_right": 2, "follow": 2, "shake_gentle": 1, "tilt_up": 1, "pull_out": 1},
    "storybook": {"static": 2, "pan_right": 3, "pan_left": 1, "push_in": 2, "drift": 1},
    "cinematic": {"push_in": 3, "pull_out": 2, "tilt_up": 2, "pan_left": 1, "pan_right": 1, "drift": 1},
}

NARRATOR_VOICES = {
    "warm_storyteller": ["af_heart", "bf_emma"],
    "playful": ["af_bella", "af_nicole"],
    "soothing": ["af_heart", "bf_isabella"],
    "wise_elder": ["bm_george", "bm_fable"],
    "adventurous": ["am_michael", "af_bella"],
}

# Character voices (Kokoro). Picked to be distinct from the narrator and each other.
CHARACTER_VOICES = ["af_bella", "am_puck", "bf_alice", "am_echo", "af_nova", "bm_lewis", "af_sarah", "am_liam",
                    "bf_lily", "am_eric", "af_jessica", "bm_daniel"]

MUSIC_TEMPO = {"slow": (66, 80), "medium": (88, 104), "brisk": (108, 124)}

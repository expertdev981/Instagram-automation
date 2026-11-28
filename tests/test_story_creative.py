from studio.agents.character_designer import CharacterDesignerAgent
from studio.agents.research import ResearchAgent, parse_instruction
from studio.agents.script_director import ScriptDirectorAgent
from studio.agents.story_writer import StoryWriterAgent
from studio.creative.direction import StyleMemory, direct
from studio.schemas import Line, TopicBrief

CANONICAL = ("Create a 60-second animated moral story about honesty for children aged 5-8 "
             "and publish it to Instagram Reels and YouTube Shorts")


def test_parse_canonical_instruction():
    p = parse_instruction(CANONICAL)
    assert p.value == "honesty" and p.age_band == "5-8" and p.duration_s == 60
    assert p.formats == ["reels", "shorts"]


def _brief(value="honesty", culture="universal", pid="p1", genre="moral"):
    return TopicBrief(topic_id=f"t_{pid}", title="x", genre=genre, value=value, moral="m", age_band="5-8", culture=culture,
                      setting="village" if culture == "indian" else "meadow", keywords=["x"], target_duration_s=60,
                      formats=["reels", "shorts"], rationale="test")


def test_offline_story_is_valid_and_safe(make_ctx):
    ctx = make_ctx()
    agent = StoryWriterAgent(ctx)
    for value in ("honesty", "kindness", "courage", "sharing", "patience", "teamwork", "gratitude"):
        brief = _brief(value, pid=value)
        story = agent.offline_story(brief)
        rep = agent.validate(story, brief)
        assert rep.passed, (value, [f.message for f in rep.findings])
        assert 40 <= rep.estimated_duration_s["short"] <= 90


def test_validation_catches_problems(make_ctx):
    ctx = make_ctx()
    agent = StoryWriterAgent(ctx)
    brief = _brief()
    story = agent.offline_story(brief)
    story.scenes[1].lines.append(Line(line_id="s02_lx", speaker="ghost", text="I have a knife."))
    rep = agent.validate(story, brief)
    assert not rep.passed
    checks = {f.check for f in rep.findings}
    assert {"speaker", "lexicon"} <= checks


def test_topic_selection_avoids_recent_values(make_ctx):
    ctx = make_ctx("a1")
    ra = ResearchAgent(ctx)
    seen = []
    for i in range(4):
        ctx.workspace.id = f"a{i}"
        brief = ra.select_topic("make a kids story", {"duration_s": 60, "formats": ["reels"]})
        ra.record_topic(brief)
        seen.append(brief.value)
    assert len(set(seen)) == 4  # no repeated value across consecutive automatic topics


def test_direction_varies_between_productions_but_is_deterministic(make_ctx, settings, db):
    ctx = make_ctx()
    memory = StyleMemory(db)
    styles = []
    for i in range(5):
        story = StoryWriterAgent(ctx).offline_story(_brief(pid=f"v{i}"))
        d = direct(story, f"prod{i}", memory, settings.creative)
        assert d == direct(story, f"prod{i}", memory, settings.creative)  # deterministic re-derivation
        memory.record(f"prod{i}", d)
        styles.append(d.style_id)
    assert all(a != b for a, b in zip(styles, styles[1:])), styles  # never the same style back-to-back
    assert len(set(styles)) >= 3


def test_indian_folktale_gets_culturally_matched_direction(make_ctx, settings, db):
    ctx = make_ctx()
    story = StoryWriterAgent(ctx).offline_story(_brief(culture="indian", genre="indian_folktale"))
    d = direct(story, "ind1", StyleMemory(db), settings.creative)
    assert d.style_id in ("indian_traditional", "paper_cut")
    assert d.music.mode == "raga_bhupali"


def test_bedtime_is_slow_and_gentle(make_ctx, settings, db):
    ctx = make_ctx()
    story = StoryWriterAgent(ctx).offline_story(_brief(genre="bedtime"))
    d = direct(story, "bed1", StyleMemory(db), settings.creative)
    assert d.pacing == "slow" and d.music.mode == "lullaby"
    assert set(d.transitions) <= {"fade", "dissolve", "fadeblack", "fadewhite"}


def test_preferences_block_and_pin(make_ctx, settings, db):
    ctx = make_ctx()
    story = StoryWriterAgent(ctx).offline_story(_brief())
    settings.creative.pinned_style = "clay"
    assert direct(story, "x", StyleMemory(db), settings.creative).style_id == "clay"
    settings.creative.pinned_style = None
    from studio.creative.library import STYLES
    settings.creative.blocked_styles = [s for s in STYLES if s != "soft_pastel"]
    assert direct(story, "y", StyleMemory(db), settings.creative).style_id == "soft_pastel"


def test_storyboard_covers_every_line_once_and_repairs_bad_input(make_ctx, settings, db):
    ctx = make_ctx()
    story = StoryWriterAgent(ctx).offline_story(_brief())
    d = direct(story, "sb", StyleMemory(db), settings.creative)
    director = ScriptDirectorAgent(ctx)
    sb = director.storyboard(story, d)
    for sc in story.scenes:
        ids = [l for s in sb.scenes if s.scene_id == sc.scene_id for sh in s.shots for l in sh.line_ids]
        assert sorted(ids) == sorted(l.line_id for l in sc.lines)
    broken = sb.model_copy(deep=True)
    broken.scenes[0].shots[0].line_ids = ["nonexistent"]
    broken.scenes[0].shots[0].background.kind = "outer space station"
    broken.scenes = broken.scenes[:-1]
    fixed = director.repair(broken, story, d)
    assert [s.scene_id for s in fixed.scenes] == [s.scene_id for s in story.scenes]
    assert all(sh.background.kind != "outer space station" for s in fixed.scenes for sh in s.shots)
    ids = [l for sh in fixed.scenes[0].shots for l in sh.line_ids]
    assert sorted(ids) == sorted(l.line_id for l in story.scenes[0].lines)


def test_character_specs_locked_and_rendering_deterministic(make_ctx, settings, db):
    from studio.render.character import Pose, render_character
    ctx = make_ctx()
    story = StoryWriterAgent(ctx).offline_story(_brief())
    d = direct(story, "ch", StyleMemory(db), settings.creative)
    bible = CharacterDesignerAgent(ctx).design(story, d)
    assert set(bible.hashes) == {c.char_id for c in story.characters}
    assert len({c.voice_id for c in bible.characters}) == len(bible.characters)  # distinct voices
    spec = bible.characters[0]
    a = render_character(spec, Pose(emotion="happy"), 200, "#222222", 2, "flat")
    b = render_character(spec.model_copy(), Pose(emotion="happy"), 200, "#222222", 2, "flat")
    assert a.tobytes() == b.tobytes()
    assert spec.spec_hash == spec.model_copy().spec_hash
    changed = spec.model_copy(update={"colors": {**spec.colors, "outfit": "#000000"}})
    assert changed.spec_hash != spec.spec_hash

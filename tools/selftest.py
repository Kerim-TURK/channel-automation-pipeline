"""Offline self-test of the pipeline's core logic. No API calls, no cost.

    python tools/selftest.py

Every test here pins down a behaviour that once failed in production (the
test name says which). Run it after changing anything in pipeline/core.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import _bootstrap  # noqa: F401
import pipeline_config as cfg
from core import audio_check, briefs, mpt, prompts, seeds, slides, textcheck, thumbinfo, thumbnails
from core import topic_guard as tg
from core import youtube as yt
from core.variety import History, variety_key

RESULTS = []


def test(func):
    try:
        func()
        RESULTS.append((func.__name__, None))
    except Exception as exc:  # noqa: BLE001
        RESULTS.append((func.__name__, f"{type(exc).__name__}: {exc}"))
    return func


def expect(condition, message="expectation failed"):
    if not condition:
        raise AssertionError(message)


# ------------------------------------------------------------------ briefs

@test
def brief_empty_pillar_line_does_not_swallow_next_line():
    folder = tempfile.mkdtemp()
    try:
        path = os.path.join(folder, "001_x.txt")
        briefs.write_brief(path, None, "listicle", "Top 5 things", "Topic: Top 5 things\nbody", count=5)
        data = briefs.read_brief(path)
        expect(data["pillar"] is None, f"pillar parsed as {data['pillar']!r}")
        expect(data["format"] == "listicle" and data["count"] == 5)
    finally:
        shutil.rmtree(folder)


@test
def brief_validation_requires_real_urls():
    good = ("Topic: The Vasa warship 1628\nTopic Profile: Sweden 1628\nConfidence: high\n\nKey facts:\n"
            + "".join(f"- fact {i}\n" for i in range(8))
            + "\nSources consulted:\n- https://a.example/1 - x\n- https://b.example/2 - y\n")
    expect(briefs.validate_brief(good, "single_story", "Topic Profile", 2) is None)
    no_urls = good.replace("https://a.example/1", "Wikipedia").replace("https://b.example/2", "Britannica")
    expect("URL" in (briefs.validate_brief(no_urls, "single_story", "Topic Profile", 2) or ""))
    expect("Topic Profile" in (briefs.validate_brief(good.replace("Topic Profile:", "X:"), "single_story",
                                                     "Topic Profile", 2) or ""))


@test
def brief_named_objects_are_extracted():
    body = "Key facts:\n- a\n\nNamed objects for imagery:\n- Vasa (ship)\n- Vasa Museum\n\nSources consulted:\n- https://x"
    expect(briefs.named_objects(body) == ["Vasa (ship)", "Vasa Museum"], briefs.named_objects(body))


# ------------------------------------------------------------------ seeds

@test
def seeds_drain_tier_one_first():
    pool = [{"hint": f"t1-{i}", "tier": 1} for i in range(3)] + \
           [{"hint": f"t2-{i}", "tier": 2} for i in range(3)] + [{"hint": "untiered"}]
    ledger, picked = [], []
    for _ in range(7):
        seed = seeds.pick_unused_seed(pool, ledger, quiet=True)
        picked.append(seed.get("tier", 2))
        ledger.append({"topic": "whatever the model titled it", "hint": seed["hint"]})
    expect(picked[:3] == [1, 1, 1], picked)
    expect(picked == sorted(picked), f"tiers not non-decreasing: {picked}")
    expect(seeds.pick_unused_seed(pool, ledger, quiet=True) is None)


@test
def seeds_match_hint_to_hint_not_title_to_hint():
    # The original bug: the ledger stored only the model's TITLE and compared
    # it to the pool's HINT - never equal, so nothing was ever marked used.
    pool = [{"hint": "The Great Molasses Flood of 1919", "tier": 1}]
    ledger = [{"topic": "Boston's Deadly Wave of Syrup", "hint": "The Great Molasses Flood of 1919"}]
    expect(seeds.pick_unused_seed(pool, ledger, quiet=True) is None)


@test
def seeds_duplicate_scan_finds_same_subject_twice():
    pool = [{"hint": "The Tunguska explosion over Siberia in 1908"},
            {"hint": "Why the 1908 Siberia Tunguska explosion left no crater"},
            {"hint": "The dancing plague of Strasbourg"}] + \
           [{"hint": f"filler subject number {i} about something else"} for i in range(20)]
    pairs = seeds.find_duplicate_seeds(pool)
    expect(any("Tunguska" in a and "Tunguska" in b for a, b, _ in pairs), pairs)


# ------------------------------------------------------------------ variety

@test
def variety_key_collapses_numbers_and_pronouns():
    expect(variety_key("SIX DAYS LATER") == variety_key("SEVEN DAYS LATER"))
    expect(variety_key("12 YEARS LATER") == variety_key("7 YEARS LATER"))
    expect(variety_key("HIS PACK WAS FOUND") == variety_key("HER PACK WAS FOUND"))
    expect(variety_key("NO ALARM") != variety_key("NO BODY"))


@test
def history_filters_recent_and_falls_back():
    folder = tempfile.mkdtemp()
    try:
        history = History(os.path.join(folder, "h.json"), {"headline": 2})
        history.record({"headline": "SIX DAYS LATER"})
        options = ["SEVEN DAYS LATER", "NO ALARM", "THE LAST IMAGE", "STILL MISSING", "A GARDEN SHED"]
        kept = history.filter(options, "headline", min_left=2)
        expect("SEVEN DAYS LATER" not in kept, kept)
        expect(len(history.filter(options[:2], "headline", min_left=4)) == 2, "fallback to full list")
        expect("SIX DAYS LATER" in history.do_not_repeat_block([("headline", "HEADLINES")]))
    finally:
        shutil.rmtree(folder)


# ------------------------------------------------------------------ text checks

@test
def scenes_never_cut_a_sentence():
    text = " ".join(f"Sentence number {i} has exactly seven words." for i in range(40))
    scenes = textcheck.split_into_scenes(text, 20)
    expect(all(s.endswith(".") for s in scenes))
    expect(" ".join(scenes) == text)
    expect(textcheck.word_count(scenes[-1]) >= 10, "tiny remainder must merge into the previous scene")


@test
def sentence_split_keeps_closing_quotes():
    parts = textcheck.split_sentences('He wrote "stop." Then he left.')
    expect(parts[0].endswith('"'), parts)


@test
def intro_split_counts_break_pauses():
    # 20 sentences of 10 words, each followed by a 2-second break. At 150 wpm
    # words alone reach 30 s after 7.5 sentences; with pauses after ~3.6.
    body = "".join("one two three four five six seven eight nine ten." + '<break time="2s"/>'
                   for _ in range(20))
    intro, rest = textcheck.split_ssml_for_intro("<speak>" + body + "</speak>", 30, 150)
    words = textcheck.word_count(textcheck.strip_ssml(intro))
    expect(intro.startswith("<speak>") and rest.endswith("</speak>"))
    expect(words <= 50, f"pauses ignored: {words} words in a 30 s intro")


@test
def break_density_repair_reaches_floor_within_budget():
    sentences = " ".join(f"Mr. Hill walked to point {i} and stopped there." for i in range(60))
    ssml = "<speak>" + sentences + "</speak>"
    expect(textcheck.break_density(ssml) == 0)
    repaired = textcheck.enforce_break_density(ssml, 25, 100000)
    expect(textcheck.break_density(repaired) >= 24, textcheck.break_density(repaired))
    expect("Mr.<break" not in repaired and "Mr. <break" not in repaired, "break inserted after an abbreviation")
    tight = textcheck.enforce_break_density(ssml, 25, len(ssml) + 60)
    expect(len(tight) <= len(ssml) + 60, "budget exceeded")


@test
def opening_check_uses_measured_shape():
    rules = {"first_min_words": 5, "first_max_words": 22, "question_within": 5}
    good = "The dogs stopped at the edge of the ridge. The trail went on. Why did nobody follow it? They had one hour."
    expect(textcheck.check_opening(good, rules) is None, textcheck.check_opening(good, rules))
    too_long = ("On the cold morning of the eighteenth of October a young man stepped out of his home in a small "
                "canyon town and climbed into his car. He drove. Why? Nobody knows.")
    expect("too long" in (textcheck.check_opening(too_long, rules) or ""))
    expect("question" in (textcheck.check_opening("A real opening sentence here. Two. Three here now.", rules) or ""))


@test
def story_character_ceiling_is_enforced():
    story = "word " * 2400
    expect(textcheck.looks_broken(story, (2300, 2500), max_chars=17500) is None)
    expect("characters" in (textcheck.looks_broken(story + "x" * 20000, (2300, 2500), max_chars=17500) or ""))


# ------------------------------------------------------------------ topic guard (no-API paths)

def _guard(folder):
    return tg.TopicGuard("Selftest Channel", os.path.join(folder, "registry.json"), "history")


@test
def guard_key_token_rules():
    expect(tg.keys_match_by_tokens("daniel-price-1989", "daniel-price-grandcanyon-1989"))
    expect(not tg.keys_match_by_tokens("flight-1380-2018", "flight-1388-2018"))
    expect(not tg.keys_match_by_tokens("daniel-price-1989", "daniel-price-2019"))
    near = tg.near_key_entries({"james-puit-2019"}, [{"id": "x", "hard_keys": ["james-pruitt-2019"]}])
    expect(near and near[0][1]["id"] == "x")


@test
def guard_primary_blocks_primary_but_mention_does_not():
    folder = tempfile.mkdtemp()
    try:
        guard = _guard(folder)
        guard.register_subject({"canonical": "Top 5 disasters", "aliases": [], "is_compilation": True,
                                "hard_keys": ["halifax-explosion-1917"],
                                "items": [{"canonical": "Halifax Explosion", "hard_keys": ["halifax-explosion-1917"]}]})
        parent = guard.entries[0]
        expect(parent["hard_keys"] == [] and parent["member_keys"] == ["halifax-explosion-1917"])
        subject = {"canonical": "Halifax Explosion 1917", "aliases": [], "hard_keys": ["halifax-explosion-1917"],
                   "derived_keys": []}
        verdict = guard.check("Halifax", "text", subject=subject)
        expect(not verdict.blocked, "an item in a countdown must not block its own full episode")
        guard.register_subject(subject)
        again = guard.check("Halifax again", "text", subject=dict(subject))
        expect(again.blocked, "a second full episode must be blocked even though a mention comes first")
        expect(json.load(open(os.path.join(folder, "registry.json")))["next_id"] == 4)
        repeat_countdown = {"canonical": "Five disasters again", "aliases": [], "hard_keys": [],
                            "is_compilation": True, "derived_keys": [],
                            "items": [{"canonical": "Halifax", "hard_keys": ["halifax-explosion-1917"]}]}
        expect(guard.check("Top 5 again", "text", subject=repeat_countdown).blocked,
               "a countdown repeating an earlier countdown's items must be blocked")
    finally:
        shutil.rmtree(folder)


# ------------------------------------------------------------------ scheduling

@test
def publish_slot_never_in_the_past():
    profile = SimpleNamespace(SCHEDULE_TIMEZONE="Europe/Warsaw", SCHEDULE_HOUR=18, SCHEDULE_EVERY_N_DAYS=2,
                              SCHEDULE_START_DATE=None, SCHEDULE_MIN_LEAD_MINUTES=30)
    now = datetime(2026, 9, 26, 12, 0, tzinfo=timezone.utc)
    months_old = now - timedelta(days=120)
    utc, local, warning = yt.compute_publish_slot(months_old, profile, now=now)
    expect(warning is not None, "stale slot not detected")
    expect(local > now, f"slot {local} is not in the future")
    recent = now + timedelta(days=3)
    utc, local, warning = yt.compute_publish_slot(recent, profile, now=now)
    expect(warning is None and local.date() == (recent.astimezone(local.tzinfo).date() + timedelta(days=2)))
    expect(local.hour == 18 and utc.endswith("Z"))


# ------------------------------------------------------------------ audio check

@test
def audio_check_signals():
    clean = "Duration: 00:10:00.00\nsize= time=00:09:59.99 bitrate\n"
    expect(not audio_check.analyse(clean).broken)
    shortfall = "Duration: 00:11:00.00\nsize= time=00:05:00.00 bitrate\n"
    expect(audio_check.analyse(shortfall).broken, "decode shortfall with exit code 0 must be caught")
    trailing = ("Duration: 00:10:00.00\n[silencedetect] silence_start: 300.5\n"
                "size= time=00:10:00.00 bitrate\n")
    expect(audio_check.analyse(trailing).broken, "silence running to the end must be caught")
    pause = ("Duration: 00:10:00.00\n[silencedetect] silence_start: 100\n"
             "[silencedetect] silence_end: 106 | silence_duration: 6\nsize= time=00:10:00.00\n")
    expect(not audio_check.analyse(pause).broken, "a mid-video pause is not a failure")


# ------------------------------------------------------------------ engine arguments

PRESET = {"video_source": "wikimedia-photos", "video_aspect": "16:9", "video_concat_mode": "sequential",
          "video_transition_mode": "FadeInOut", "video_clip_duration": 10, "intro_reveal_seconds": 2.0,
          "opening_cut_seconds": 60, "opening_cut_min_seconds": 2.5, "match_materials_to_script": True,
          "voice_name": "en-US-AndrewNeural-Male", "voice_rate": 1.0, "bgm_type": "", "bgm_volume": 0.15,
          "subtitle_enabled": False, "n_threads": 4}


@test
def cli_args_respect_opening_and_materials():
    opening = mpt.build_cli_args(PRESET, "text", terms="a::b::photo")
    expect("--intro-reveal-seconds" in opening and "--opening-cut-seconds" in opening)
    expect(opening[opening.index("--video-transition-mode") + 1] == "fade-in-out")
    expect(opening[opening.index("--bgm-type") + 1] == "none")
    middle = mpt.build_cli_args(PRESET, "text", terms="x", is_opening=False)
    expect("--intro-reveal-seconds" not in middle, "a mid-video job must not get the reveal pad")
    local = mpt.build_cli_args(PRESET, "text", materials=["a.jpg", "b.jpg"], clip_duration=10)
    expect(local[local.index("--video-source") + 1] == "local" and "--video-terms" not in local)
    expect("--match-materials-to-script" not in local and "--no-match-materials-to-script" not in local)


@test
def final_touch_blur_is_gated_to_the_opening():
    graph = mpt.final_touch_filters(900, {"blur_in_seconds": 2.5, "grain": 4})
    expect("enable='lt(t,2.5)'" in graph and "blend=all_expr" in graph and "noise=alls=4" in graph)
    plain = mpt.final_touch_filters(900, {})
    expect("gblur" not in plain and "fade=t=out:st=896.000" in plain, plain)


# ------------------------------------------------------------------ slides

@test
def slide_boundaries_prefer_long_pauses_in_band():
    # Nearest-to-target would cut at 12.0 (exactly the 12 s target); the
    # longest pause inside the 8-16 s band is at 15.5 and must win.
    opts = dict(slides.DEFAULTS)
    pauses = [(9.0, 0.3, 1), (12.0, 0.3, 2), (15.5, 1.2, 3)]
    pauses += [(float(t), 0.3, 10 + i) for i, t in enumerate(range(18, 120, 3))]
    bounds = slides.choose_boundaries(pauses, 120.0, opts)
    expect(bounds and bounds[0][0] == 15.5, f"first cut {bounds[:1]}")
    previous = 0.0
    for at, _, _ in bounds:
        expect(at - previous >= opts["min_seconds"] - 1e-9, f"slide shorter than minimum at {at}")
        previous = at


# ------------------------------------------------------------------ thumbnails

@test
def thumbnail_rules_and_quality_lock():
    expect(thumbnails.checked_quality() == "low")
    expect(thumbinfo.is_minor("16") and not thumbinfo.is_minor("34") and not thumbinfo.is_minor("unknown"))
    profile = SimpleNamespace(OUTCOME_CLAIMS={"unresolved": [r"\bSOLVED\b"]})
    expect(thumbinfo.outcome_conflict(profile, {"outcome": "unresolved",
                                                "thumbnail_design": {"headline": "CASE SOLVED"}}))
    expect(not thumbinfo.outcome_conflict(profile, {"outcome": "unresolved",
                                                    "thumbnail_design": {"headline": "STILL OPEN?"}}))


@test
def every_default_headline_form_builds_guidance():
    for form in prompts.DEFAULT_HEADLINE_FORMS:
        for tier in (1, 2, None):
            expect(form["name"] in prompts.headline_guidance(form, tier))


# ------------------------------------------------------------------ validator catches a broken profile

@test
def check_channel_catches_a_broken_profile():
    import check_channel
    from core import channel as channel_module
    folder = tempfile.mkdtemp()
    original = cfg.CHANNELS_DIR
    try:
        target = os.path.join(folder, "broken")
        shutil.copytree(os.path.join(original, "example_history"), target,
                        ignore=shutil.ignore_patterns("state", "*.json.bak", "youtube_*", "__pycache__"))
        profile_path = os.path.join(target, "profile.py")
        text = open(profile_path, encoding="utf-8").read()
        text = text.replace('"pillar": "open_questions", "tier": 1', '"pillar": "no_such_pillar", "tier": 1', 1)
        text += "\nSSML_ENABLED = True\nTTS_CHAR_LIMIT = 5000\n"
        text += '\nTHUMBNAIL_STYLES = {"x": "no headline here {mystery_field}"}\n'
        open(profile_path, "w", encoding="utf-8").write(text)
        cfg.CHANNELS_DIR = folder
        channel_module.cfg.CHANNELS_DIR = folder
        import io
        import contextlib
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            ok = check_channel.check_channel("broken")
        output = buffer.getvalue()
        expect(not ok, "broken profile passed")
        for needle in ("unknown pillar", "over the story ceiling", "mystery_field", "never places"):
            expect(needle in output, f"validator missed: {needle}")
    finally:
        cfg.CHANNELS_DIR = original
        shutil.rmtree(folder)


# ------------------------------------------------------------------ tools

@test
def registry_audit_finds_certain_clashes():
    import topic_registry
    folder = tempfile.mkdtemp()
    try:
        guard = _guard(folder)
        entries = [
            {"id": "a", "canonical": "Vasa sinking", "hard_keys": ["vasa-ship-sinking-1628"]},
            {"id": "b", "canonical": "Vasa again", "hard_keys": ["vasa-ship-sinking-1628"]},
            {"id": "c", "canonical": "Price", "hard_keys": ["daniel-price-1989"]},
            {"id": "d", "canonical": "Price canyon", "hard_keys": ["daniel-price-grandcanyon-1989"]},
            {"id": "e", "canonical": "Flight 1380", "hard_keys": ["flight-1380-2018"]},
            {"id": "f", "canonical": "Flight 1388", "hard_keys": ["flight-1388-2018"]},
            {"id": "g", "canonical": "Seeded repeat", "hard_keys": ["other-1900"], "duplicate_of": "e"},
        ]
        guard._data["entries"] = entries
        found, _ = topic_registry.find_certain(guard, entries)
        pairs = {tuple(sorted((a["id"], b["id"]))) for a, b, _ in found}
        expect(("a", "b") in pairs and ("c", "d") in pairs and ("e", "g") in pairs, pairs)
        expect(("e", "f") not in pairs, "two different flight numbers reported as one subject")
    finally:
        shutil.rmtree(folder)


@test
def registry_seed_marks_repeats_and_resumes():
    import contextlib
    import io
    import topic_registry
    folder = tempfile.mkdtemp()
    try:
        guard = _guard(folder)
        subjects = {"Vasa": ["vasa-ship-sinking-1628"], "The Vasa, again": ["vasa-ship-sinking-1628"],
                    "Tunguska": ["tunguska-event-1908"]}
        guard.identify = lambda title, text, force=None: {
            "canonical": title, "aliases": [], "hard_keys": subjects[title], "derived_keys": [],
            "is_compilation": False, "items": []}
        with contextlib.redirect_stdout(io.StringIO()):
            seeder = topic_registry.Seeder(guard)
            for title in subjects:
                seeder.add(title, title, "title:" + title)
            again = topic_registry.Seeder(guard)
            for title in subjects:
                again.add(title, title, "title:" + title)
        expect(len(guard.entries) == 3 and seeder.added == 3, guard.entries)
        expect(guard.entries[1].get("duplicate_of") == guard.entries[0]["id"], "repeat not marked")
        expect(again.added == 0 and again.skipped == 3, "a re-run must skip registered sources")
    finally:
        shutil.rmtree(folder)


@test
def bgm_mix_cycles_small_pool_without_back_to_back_variants():
    import random
    import build_bgm_mixes as bgm
    tracks = [{"name": f"{name}.mp3", "family": bgm.family_of(name), "seg_len": 150.0}
              for name in ("Static Dread (1)", "Static Dread (2)", "Low Hum", "Night Rain")]
    for seed in range(50):
        for opener in tracks:
            others = [t for t in tracks if t is not opener]
            segments = bgm.build_segments(opener, others, random.Random(seed))
            total = sum(s["seg_len"] for s in segments) - bgm.CROSSFADE * (len(segments) - 1)
            expect(total >= bgm.TARGET_SECONDS, f"mix too short: {total}")
            expect(segments[0] is opener, "mix must open with its own track")
            expect(all(a["family"] != b["family"] for a, b in zip(segments, segments[1:])),
                   f"seed {seed}: " + " > ".join(s["name"] for s in segments))


@test
def new_channel_copies_no_state_or_secrets():
    import contextlib
    import io
    import new_channel
    folder = tempfile.mkdtemp()
    original = cfg.CHANNELS_DIR
    argv = sys.argv
    try:
        source = os.path.join(folder, "source")
        shutil.copytree(os.path.join(original, "example_history"), source,
                        ignore=shutil.ignore_patterns("state", "youtube_*", "__pycache__"))
        os.makedirs(os.path.join(source, "state"))
        for leftover in ("state/topic_registry.json", "youtube_token.json", "youtube_client_secret.json"):
            open(os.path.join(source, leftover), "w").write("{}")
        cfg.CHANNELS_DIR = folder
        sys.argv = ["new_channel.py", "fresh", "--from", "source", "--name", "Fresh Channel"]
        with contextlib.redirect_stdout(io.StringIO()):
            new_channel.main()
        target = os.path.join(folder, "fresh")
        expect(sorted(os.listdir(target)) == ["profile.py", "settings.json", "state"], os.listdir(target))
        expect(os.listdir(os.path.join(target, "state")) == [], "state was copied")
        expect("CHANNEL_NAME = 'Fresh Channel'" in open(os.path.join(target, "profile.py"), encoding="utf-8").read())
    finally:
        cfg.CHANNELS_DIR = original
        sys.argv = argv
        shutil.rmtree(folder)


def main():
    width = max(len(name) for name, _ in RESULTS)
    failed = 0
    for name, error in RESULTS:
        print(f"  {'ok  ' if error is None else 'FAIL'}  {name.ljust(width)}  {error or ''}")
        failed += error is not None
    print(f"\n{len(RESULTS) - failed}/{len(RESULTS)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

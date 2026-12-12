"""Offline check of a channel - run it after every profile edit and before the
first paid run. Makes NO API calls and costs nothing.

    python tools/check_channel.py                 (every channel)
    python tools/check_channel.py --channel my_channel

What it catches, and why each check exists (all of these reached production
at least once on the original channels):
  * a required setting missing or empty
  * pillar keys used by seeds that do not exist
  * two seeds describing the same subject (three such pairs were found in one
    pool, all added while writing new pillars without scanning the old ones)
  * a prompt that cannot be built - a placeholder the code does not fill is a
    KeyError that py_compile never sees ({used_terms} vs used_terms_block=
    crashed every video of one freshly cloned channel)
  * text left over from another channel in a cloned profile
  * a story length that cannot fit the TTS provider's character ceiling (the
    "SSML too long" loop that failed 100% of one channel's batch)
  * settings.json values the engine will reject, a visual mode the profile
    cannot support, background tracks that do not exist
  * image quality not locked to "low"
"""

import argparse
import json
import os
import re

import _bootstrap  # noqa: F401
import pipeline_config as cfg
from core import prompts, seeds
from core.channel import Channel, list_channels
from core.visuals import mode_for, scene_words

VALID_SOURCES = {"pexels", "pixabay", "coverr", "stock-fallback", "local",
                 "pexels-photos", "pixabay-photos", "wikimedia-photos"}
VALID_TRANSITIONS = {None, "", "None", "Shuffle", "FadeIn", "FadeOut", "FadeInOut", "SlideIn", "SlideOut"}
CHARS_PER_WORD = {"en": 6.0, "tr": 7.8}


class Report:
    def __init__(self, name):
        self.name, self.errors, self.warnings, self.notes = name, [], [], []

    def error(self, text):
        self.errors.append(text)

    def warn(self, text):
        self.warnings.append(text)

    def note(self, text):
        self.notes.append(text)

    def show(self):
        print("\n" + "=" * 72)
        print(f"CHANNEL: {self.name}")
        print("=" * 72)
        for text in self.notes:
            print(f"  info   {text}")
        for text in self.warnings:
            print(f"  WARN   {text}")
        for text in self.errors:
            print(f"  ERROR  {text}")
        verdict = "FAIL" if self.errors else ("OK with warnings" if self.warnings else "OK")
        print(f"\n  => {verdict}: {len(self.errors)} errors, {len(self.warnings)} warnings")
        return not self.errors


def check_identity(profile, r):
    for name in ("CHANNEL_NAME", "AUDIENCE", "CHANNEL_BLURB", "HOUSE_VOICE", "TOPIC_DOMAIN"):
        if not str(getattr(profile, name, "")).strip():
            r.error(f"{name} is empty")
    if not profile.PILLARS:
        r.error("PILLARS is empty")
    for key, pillar in profile.PILLARS.items():
        for field in ("label", "angle", "tone_register"):
            if not pillar.get(field):
                r.error(f"pillar {key!r} has no {field!r}")


def check_seeds(profile, r):
    pillar_keys = set(profile.PILLARS)
    hints = [s.get("hint") for s in profile.SEED_TOPICS]
    if len(hints) != len(set(hints)):
        r.error("SEED_TOPICS contains the same hint twice")
    for seed in profile.SEED_TOPICS:
        if seed.get("pillar") not in pillar_keys:
            r.error(f"seed uses unknown pillar {seed.get('pillar')!r}: {seed.get('hint', '')[:60]}")
        if seed.get("tier", 2) not in (1, 2, 3):
            r.warn(f"seed tier should be 1, 2 or 3: {seed.get('hint', '')[:60]}")
    tier1 = sum(1 for s in profile.SEED_TOPICS if s.get("tier") == 1)
    r.note(f"seeds: {len(profile.SEED_TOPICS)} single-story ({tier1} tier 1), "
           f"{len(profile.LISTICLE_SEEDS)} countdown themes")
    if tier1 < 8:
        r.warn(f"only {tier1} tier-1 seeds - a new channel should open on at least 8-12 subjects people search for")
    for listicle in profile.LISTICLE_SEEDS:
        if not listicle.get("count"):
            r.error(f"listicle seed without a count: {listicle.get('hint', '')[:60]}")
    for a, b, shared in seeds.find_duplicate_seeds(profile.SEED_TOPICS + profile.LISTICLE_SEEDS):
        r.warn(f"possible duplicate seeds (shared: {', '.join(shared)}):\n           - {a}\n           - {b}")


def check_prompts(profile, r):
    """Build every prompt with dummy values - any KeyError/IndexError is a
    placeholder mismatch that would crash the first real run."""
    pillar = next(iter(profile.PILLARS.values()))
    picks = {"topic_hook": "hook", "cold_open": "cold open", "stance": "stance",
             "entry_beat": "a beat", "cadence": "cadence"}
    builders = {
        "research (seeded)": lambda: prompts.research_prompt(profile, "seeded", topic_hint="x", pillar=pillar),
        "research (open)": lambda: prompts.research_prompt(profile, "open", pillar=pillar, used_topics="- x",
                                                           category_label="y"),
        "research (listicle)": lambda: prompts.research_prompt(profile, "listicle", topic_hint="x", count=5,
                                                               used_topics="- x"),
        "story": lambda: prompts.story_prompt(profile, "brief", "tone", picks, "early", "ending", series="S"),
        "countdown": lambda: prompts.listicle_prompt(profile, "brief", 5, "early", "ending"),
        "ssml": lambda: prompts.ssml_prompt("text", 19000),
        "title": lambda: prompts.title_prompt(profile, "text"),
        "thumbnail info": lambda: prompts.thumbnail_info_prompt(
            profile, "text", prompts.headline_guidance(prompts.DEFAULT_HEADLINE_FORMS[0], 1),
            "recent", True, profile.SERIES_POOL),
        "description": lambda: prompts.description_prompt(profile, "title", "text"),
    }
    for name, build in builders.items():
        try:
            text = build()
            leftover = re.findall(r"(?<!\{)\{[a-z_]+\}(?!\})", text)
            if leftover:
                r.error(f"{name} prompt has unfilled placeholders: {sorted(set(leftover))}")
        except Exception as exc:
            r.error(f"{name} prompt cannot be built: {type(exc).__name__}: {exc}")
    for text_list, label in ((profile.CTA_EARLY, "CTA_EARLY"), (profile.CTA_ENDING, "CTA_ENDING")):
        for line in text_list:
            names = set(re.findall(r"\{([a-z_]+)\}", line)) - {"subject"}
            if names:
                r.error(f"{label} line uses unknown placeholders {names}: {line[:60]}")
    if not profile.CTA_EARLY or not profile.CTA_ENDING:
        r.warn("CTA_EARLY / CTA_ENDING empty - a generic English line will be used")
    for style in profile.COLD_OPEN_STYLES:
        if not {"name", "instructions"} <= set(style):
            r.error(f"COLD_OPEN_STYLES entry needs name + instructions: {style}")


def check_language(profile, r):
    if (profile.LANGUAGE or "en").startswith("en"):
        return
    # Cloned-from-English leftovers: a Turkish channel once read an English CTA
    # aloud mid-narration because the prompt says "insert this exact sentence".
    for line in profile.CTA_EARLY + profile.CTA_ENDING:
        ascii_ratio = sum(1 for c in line if c.isascii() and c.isalpha()) / max(1, sum(c.isalpha() for c in line))
        english = len(re.findall(r"\b(the|and|subscribe|you|this|channel)\b", line.lower()))
        if english >= 3 and ascii_ratio > 0.97:
            r.error(f"CTA looks English on a {profile.LANGUAGE_NAME} channel: {line[:70]}")
    r.note(f"narration language: {profile.LANGUAGE_NAME}")


def check_length_budget(profile, r):
    low, high = profile.TARGET_WORDS
    per_word = CHARS_PER_WORD.get((profile.LANGUAGE or "en")[:2], 6.5)
    minutes = (low + high) / 2 / float(profile.WORDS_PER_MINUTE)
    r.note(f"target {low}-{high} words at {profile.WORDS_PER_MINUTE} wpm = ~{minutes:.1f} min of narration")
    if profile.TTS_CHAR_LIMIT:
        limit = int(profile.TTS_CHAR_LIMIT)
        story_max = (limit - 2500) if profile.SSML_ENABLED else (limit - 200)
        expected = high * per_word
        if expected > story_max:
            r.error(f"{high} words x ~{per_word} chars/word = ~{expected:,.0f} chars, over the story ceiling "
                    f"{story_max:,} for a {limit:,}-char TTS limit. Lower TARGET_WORDS or change voice provider.")
        elif expected > story_max * 0.92:
            r.warn(f"~{expected:,.0f} chars is within 8% of the {story_max:,} ceiling - some stories will be retried")
    if profile.SSML_ENABLED and not profile.TTS_CHAR_LIMIT:
        r.warn("SSML_ENABLED without TTS_CHAR_LIMIT - set the provider's per-request limit")


def check_settings(channel, profile, r):
    try:
        preset = channel.preset()
    except SystemExit as exc:
        r.error(str(exc))
        return
    source = preset.get("video_source")
    if source not in VALID_SOURCES:
        r.error(f"settings.json video_source {source!r} is not one of {sorted(VALID_SOURCES)}")
    if preset.get("video_transition_mode") not in VALID_TRANSITIONS:
        r.error(f"video_transition_mode {preset.get('video_transition_mode')!r} is not valid")
    try:
        mode = mode_for(channel, preset)
        r.note(f"visual mode: {mode}; {scene_words(profile, preset)} words of narration per picture")
    except SystemExit as exc:
        r.error(str(exc))
        mode = None
    voice = str(preset.get("voice_name", ""))
    provider = voice.split(":")[0] if ":" in voice else "edge"
    r.note(f"voice: {voice} ({provider})")
    if provider == "edge" and profile.SSML_ENABLED:
        r.warn("Edge voices ignore <break> tags - SSML_ENABLED=True only costs an extra AI call per script")
    if provider == "speechify" and not profile.SSML_ENABLED:
        r.warn("Speechify reads <break> tags - SSML_ENABLED=False loses the pacing step")
    if provider == "speechify" and profile.TTS_CHAR_LIMIT != 20000:
        r.warn("Speechify's per-request limit is 20,000 characters - set TTS_CHAR_LIMIT = 20000")
    if provider == "speechify" and not (profile.LANGUAGE or "en").startswith("en"):
        r.error("Speechify's non-English voices mispronounce badly (measured on all 44 tr-TR voices) - "
                "use ElevenLabs, Gemini TTS or an Edge voice for this language")
    if mode == "slides" and provider != "elevenlabs":
        r.error("slides mode needs an ElevenLabs voice (timestamps)")
    if mode == "library" and preset.get("video_clip_duration", 0) < 60:
        r.warn("library mode plays clips at full length only if video_clip_duration exceeds your longest clip")
    if mode == "pool" and not profile.KEYWORD_POOL:
        r.error("pool mode needs KEYWORD_POOL")
    if preset.get("bgm_type") == "custom":
        songs = os.path.join(cfg.MPT_DIR, "resource", "songs")
        tracks = profile.BGM_POOL or [preset.get("bgm_file")]
        missing = [t for t in tracks if t and not os.path.exists(os.path.join(songs, t))]
        if missing:
            r.error(f"background tracks not found in {songs}: {missing}")
    if preset.get("subtitle_enabled"):
        font = os.path.join(cfg.MPT_DIR, "resource", "fonts", preset.get("font_name", ""))
        if not os.path.exists(font):
            r.error(f"subtitle font not found: {font}")


def check_thumbnails(profile, r):
    if not profile.THUMBNAIL_DESIGN_FIELDS:
        r.warn("THUMBNAIL_DESIGN_FIELDS empty - a single generic 'scene' field is used")
    if not profile.THUMBNAIL_STYLES:
        r.error("THUMBNAIL_STYLES is empty - step 4 cannot draw thumbnails")
    fields = set(profile.THUMBNAIL_DESIGN_FIELDS) | {"headline", "accent_instruction"}
    for name, template in profile.THUMBNAIL_STYLES.items():
        used = set(re.findall(r"\{([a-z_]+)\}", template))
        unknown = used - fields
        if unknown:
            r.error(f"thumbnail style {name!r} uses {sorted(unknown)} which are not design fields")
        if "{headline}" not in template:
            r.error(f"thumbnail style {name!r} never places {{headline}}")
    if cfg.IMAGE_QUALITY != "low":
        r.error(f"pipeline_config.IMAGE_QUALITY is {cfg.IMAGE_QUALITY!r} - locked to 'low'")
    logo = profile.CHANNEL_LOGO or {}
    if logo.get("path") and not os.path.exists(logo["path"]):
        r.error(f"CHANNEL_LOGO path not found: {logo['path']}")


def check_upload(profile, r):
    if not profile.PLAYLIST_TITLE:
        r.warn("PLAYLIST_TITLE empty - uploads will not be filed in a playlist")
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(profile.SCHEDULE_TIMEZONE)
    except Exception:
        r.error(f"SCHEDULE_TIMEZONE {profile.SCHEDULE_TIMEZONE!r} is not a valid time zone")
    if not 0 <= int(profile.SCHEDULE_HOUR) <= 23:
        r.error("SCHEDULE_HOUR must be 0-23")
    if str(profile.CATEGORY_ID) not in {"1", "2", "10", "15", "17", "19", "20", "22", "23", "24", "25", "26", "27", "28"}:
        r.warn(f"CATEGORY_ID {profile.CATEGORY_ID!r} is unusual - 27 Education, 24 Entertainment, 28 Science & Tech")


def check_secrets(channel, r):
    for path in (channel.paths.client_secret, channel.paths.token):
        if os.path.exists(path):
            r.note(f"present (secret, never share): {os.path.basename(path)}")
    if not os.path.exists(channel.paths.client_secret):
        r.note("no youtube_client_secret.json yet - needed for step 4 only (SETUP.md section 5)")


def check_channel(key):
    channel = Channel(key)
    profile = channel.profile
    r = Report(f"{channel.name} ({key})")
    for check in (check_identity, check_seeds, check_prompts, check_language,
                  check_length_budget, check_thumbnails, check_upload):
        try:
            check(profile, r)
        except Exception as exc:
            r.error(f"{check.__name__} crashed: {type(exc).__name__}: {exc}")
    check_settings(channel, profile, r)
    check_secrets(channel, r)
    return r.show()


def main():
    parser = argparse.ArgumentParser(description="Offline channel check (no API calls)")
    parser.add_argument("--channel")
    args = parser.parse_args()
    keys = [args.channel] if args.channel else list_channels()
    if not keys:
        raise SystemExit("No channels found.")
    ok = all([check_channel(k) for k in keys])
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()

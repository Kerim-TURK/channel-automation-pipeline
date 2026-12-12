"""Loads one channel: its profile (all content decisions), its render preset
(settings.json) and every folder/state-file path the steps use.

Layout on disk:

    channels/<key>/profile.py                 what the channel says and looks like
    channels/<key>/settings.json              MoneyPrinterTurbo render preset
    channels/<key>/youtube_client_secret.json OAuth client (you download it)  SECRET
    channels/<key>/youtube_token.json         cached login (created on first upload) SECRET
    channels/<key>/state/                     ledgers and histories (safe to inspect)

    <WORK_ROOT>/<Channel Name>/briefs/        step 1 output, step 2 input
    <WORK_ROOT>/<Channel Name>/scripts/       step 2 output, step 3 input
    <WORK_ROOT>/<Channel Name>/videos/<n>/    step 3 output, step 4 input
"""

import argparse
import importlib.util
import json
import os
import sys

import pipeline_config as cfg


# Optional profile settings and what they fall back to. A profile only has to
# define what it wants to change; tools/check_channel.py lists anything
# important that is missing.
PROFILE_DEFAULTS = {
    # identity / language
    "LANGUAGE": "en",
    "LANGUAGE_NAME": "English",
    "WORK_FOLDER": None,
    # research
    "RELIABLE_DOMAINS": [],
    "SOURCE_RELIABILITY_RULE": "",
    "HARD_CONTENT_RULES": "",
    "BRIEF_PROFILE_LABEL": "Topic Profile",
    "BRIEF_PROFILE_HINT": "the era or date range, the place, and the people or objects at the centre of it",
    "IMAGERY_SECTION": True,
    "BRIEF_LANGUAGE_RULE": "",
    "CATEGORIES": {},
    "LISTICLE_CHANCE": 0.0,
    "LISTICLE_SEEDS": [],
    "MIN_SOURCE_URLS": 2,
    "RESEARCH_MAX_TOKENS": 12000,
    "OPEN_DISCOVERY_WHEN_SEEDS_RUN_OUT": True,
    # script
    "PARAGRAPH_RULE": (
        "the opening paragraph may run short, 60 to 100 words, so the hook lands "
        "fast; every paragraph after that runs 110 to 160 words; never split a "
        "sentence across a paragraph break"
    ),
    "DEFAULT_TONE_REGISTER": (
        "calm, precise and quietly compelling - confident and unhurried, never "
        "sensationalist, with the tension coming from the real details"
    ),
    "CTA_SUBJECT_DEFAULT": "real stories like this one",
    "CTA_EARLY_AFTER": "opening",
    "TRUTH_REGISTERS": "",
    "PRECISION_RULES": "",
    "EXTRA_RULES": [],
    "STRUCTURE_ORDER": (
        "what this is and why it matters; the people, place and situation before "
        "the event; the event itself in the order it actually happened; what was "
        "found out afterwards and what it overturned; what remains uncertain; and "
        "where things stand today"
    ),
    "CHANNEL_TOPIC_HOOKS": [],
    "COLD_OPEN_STYLES": [],
    "NARRATOR_STANCES": [],
    "ENTRY_BEATS": [],
    "OPENING_CADENCES": [],
    "WORLDBUILDING_PHRASES": [],
    "WORLDBUILDING_MAX": 3,
    "THEMES": [],
    "REFLECTIVE_LINES": [],
    "CONVERSATIONAL_ASIDES": [],
    "CTA_EARLY": [],
    "CTA_ENDING": [],
    "CTA_ENDING_QUESTION": True,
    "BANNED_PHRASES_EXTRA": [],
    "META_WORDS_BANNED": [],
    "TTS_NOTES": "",
    "TTS_CHAR_LIMIT": 20000,
    "SSML_ENABLED": True,
    "MIN_BREAKS_PER_1000_WORDS": 25,
    "OPENING_CHECK": {"first_min_words": 5, "first_max_words": 22, "question_within": None},
    "OPENING_HISTORY_AVOID_LAST": {"topic_hook": 8, "cold_open": 3, "stance": 5, "cadence": 5},
    "SERIES_POOL": [],
    "OUTCOME_ENDINGS": True,
    "SKIP_MINOR_SUBJECTS": True,
    # titles
    "TITLE_RULES": "",
    "JARGON_GUARD": False,
    "JARGON_EXAMPLES_UNFAMILIAR": "",
    "JARGON_EXAMPLES_FAMILIAR": "",
    "JARGON_EXPLAINER_WORDS": [],
    # thumbnails
    "THUMBNAIL_DESIGN_FIELDS": {},
    "THUMBNAIL_HEADLINE_FORMS": [],
    "QUESTION_HEADLINE_CHANCE": 0.4,
    "THUMBNAIL_STYLES": {},
    "THUMBNAIL_STYLE_AVOID_LAST": 2,
    "THUMBNAIL_ACCENT_COLOR": "bright crimson red",
    "THUMBNAIL_SIZE": "1536x1024",
    "THUMBNAIL_HISTORY_AVOID_LAST": {"headline": 20, "headline_form": 4},
    "THUMBNAIL_RULES_EXTRA": [],
    "CHANNEL_LOGO": None,
    "OUTCOME_CLAIMS": {},
    # visuals
    "WORDS_PER_MINUTE": 150,
    "SCENE_SECONDS": None,
    "WIKIMEDIA_GUIDE": "",
    "STOCK_ANCHOR_WORDS": [],
    "STOCK_WORLD_NOTES": "",
    "VIDEO_SHARE": "one in four",
    "KEYWORD_POOL": {},
    "POOL_SAMPLE_SIZES": {},
    "ABSTRACT_PHRASES": [],
    "PERSON_WORDS": [
        "man", "woman", "people", "person", "scientist", "engineer", "team",
        "crowd", "worker", "researcher", "businessman", "girl", "boy",
    ],
    "LOCAL_LIBRARY": None,
    "BGM_POOL": [],
    "AI_INTRO": {"enabled": False},
    "SLIDES": {"enabled": False},
    "FINAL_TOUCH": {},
    # upload
    "CATEGORY_ID": "27",
    "BASE_TAGS": [],
    "CHANNEL_HASHTAGS": "",
    "PLAYLIST_TITLE": "",
    "PLAYLIST_DESCRIPTION": "",
    "DESCRIPTION_BOILERPLATE": "",
    "DESCRIPTION_FOOTER": "",
    "DESCRIPTION_RULES": "",
    "SCHEDULE_TIMEZONE": "UTC",
    "SCHEDULE_HOUR": 18,
    "SCHEDULE_EVERY_N_DAYS": 1,
    "SCHEDULE_START_DATE": None,
    "SCHEDULE_MIN_LEAD_MINUTES": 30,
    "MADE_FOR_KIDS": False,
    "CONTAINS_SYNTHETIC_MEDIA": True,
    "HAS_PAID_PRODUCT_PLACEMENT": False,
}

# Must exist in every profile - there is no sensible default for these.
PROFILE_REQUIRED = (
    "CHANNEL_NAME", "AUDIENCE", "CHANNEL_BLURB", "HOUSE_VOICE", "TOPIC_DOMAIN",
    "PILLARS", "SEED_TOPICS", "TARGET_WORDS",
)


def list_channels():
    if not os.path.isdir(cfg.CHANNELS_DIR):
        return []
    keys = []
    for name in sorted(os.listdir(cfg.CHANNELS_DIR)):
        if name.startswith((".", "_")):
            continue
        if os.path.isfile(os.path.join(cfg.CHANNELS_DIR, name, "profile.py")):
            keys.append(name)
    return keys


def load_profile(key):
    path = os.path.join(cfg.CHANNELS_DIR, key, "profile.py")
    if not os.path.isfile(path):
        raise SystemExit(f"No profile at {path}")
    spec = importlib.util.spec_from_file_location(f"channel_profile_{key}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    missing = [name for name in PROFILE_REQUIRED if not hasattr(module, name)]
    if missing:
        raise SystemExit(f"{path} is missing required settings: {', '.join(missing)}")
    for name, default in PROFILE_DEFAULTS.items():
        if not hasattr(module, name):
            setattr(module, name, default)
    return module


class Paths:
    pass


class Channel:
    def __init__(self, key):
        self.key = key
        self.folder = os.path.join(cfg.CHANNELS_DIR, key)
        self.profile = load_profile(key)
        self.name = self.profile.CHANNEL_NAME
        self.settings_path = os.path.join(self.folder, "settings.json")

        work = self.profile.WORK_FOLDER or os.path.join(cfg.WORK_ROOT, self.name)
        p = Paths()
        p.work = work
        p.briefs = os.path.join(work, "briefs")
        p.briefs_done = os.path.join(p.briefs, "completed")
        p.briefs_duplicate = os.path.join(p.briefs, "duplicate_topic")
        p.briefs_skipped = os.path.join(p.briefs, "skipped")
        p.scripts = os.path.join(work, "scripts")
        p.scripts_done = os.path.join(p.scripts, "sent_to_render")
        p.scripts_failed = os.path.join(p.scripts, "failed")
        p.thumbnail_info = os.path.join(p.scripts, "thumbnail_info")
        p.videos = os.path.join(work, "videos")
        p.uploaded = os.path.join(p.videos, "Uploaded to YouTube")
        p.audio_broken = os.path.join(p.videos, "audio_broken")
        p.mpt_logs = os.path.join(p.videos, "_mpt_full_logs")
        p.slide_cache = os.path.join(p.videos, "_slide_cache")

        state = os.path.join(self.folder, "state")
        p.state = state
        p.used_topics = os.path.join(state, "used_topics.json")
        p.topic_registry = os.path.join(state, "topic_registry.json")
        p.duplicate_log = os.path.join(p.briefs, "duplicate_log.txt")
        p.failed_log_briefs = os.path.join(p.briefs, "failed_log.txt")
        p.thumbnail_history = os.path.join(state, "thumbnail_history.json")
        p.style_history = os.path.join(state, "thumbnail_style_history.json")
        p.opening_history = os.path.join(state, "opening_history.json")
        p.series_registry = os.path.join(state, "series_registry.json")
        p.usage_log = os.path.join(state, "usage_log.csv")
        p.client_secret = os.path.join(self.folder, "youtube_client_secret.json")
        p.token = os.path.join(self.folder, "youtube_token.json")
        p.analytics_token = os.path.join(self.folder, "analytics_token.json")
        p.analytics_snapshot = os.path.join(state, "analytics_snapshot.json")
        self.paths = p

    def ensure_folders(self):
        p = self.paths
        for folder in (p.briefs, p.briefs_done, p.scripts, p.scripts_done,
                       p.scripts_failed, p.thumbnail_info, p.videos, p.state):
            os.makedirs(folder, exist_ok=True)

    def preset(self):
        """The MoneyPrinterTurbo render preset (the "params" block of settings.json)."""
        if not os.path.isfile(self.settings_path):
            raise SystemExit(f"Render settings not found: {self.settings_path}")
        with open(self.settings_path, "r", encoding="utf-8") as handle:
            return json.load(handle)["params"]

    def __repr__(self):
        return f"<Channel {self.key}: {self.name}>"


def add_channel_argument(parser):
    parser.add_argument("--channel", help="channel folder name under channels/ "
                        f"(available: {', '.join(list_channels()) or 'none yet'})")


def resolve_channel(key=None):
    """--channel value -> Channel. With no value: DEFAULT_CHANNEL, else the only
    channel that exists, else an interactive pick."""
    available = list_channels()
    if not available:
        raise SystemExit(f"No channels found in {cfg.CHANNELS_DIR}. "
                         "Create one with: python tools/new_channel.py")
    key = key or cfg.DEFAULT_CHANNEL
    if key:
        if key not in available:
            raise SystemExit(f"Unknown channel {key!r}. Available: {', '.join(available)}")
        return Channel(key)
    if len(available) == 1:
        return Channel(available[0])
    if not sys.stdin or not sys.stdin.isatty():
        raise SystemExit("Several channels exist - pass --channel <name>. "
                         f"Available: {', '.join(available)}")
    print("\nWhich channel?")
    for index, name in enumerate(available, 1):
        print(f"  {index}) {name}")
    while True:
        raw = input("\nChoice: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(available):
            return Channel(available[int(raw) - 1])
        if raw in available:
            return Channel(raw)
        print("Invalid choice.")


def base_parser(description):
    parser = argparse.ArgumentParser(description=description)
    add_channel_argument(parser)
    return parser

"""
Machine-level settings: where the engine lives, where working files go, which
AI models exist, and which API keys are available.

Everything about a CHANNEL (its niche, voice, prompts, schedule, thumbnail
style) lives in channels/<channel_key>/profile.py instead - one folder per
channel. This file is about the MACHINE and is shared by every channel you
run from this repo.

Nothing in here is a secret. Real API keys are read from environment
variables; never paste a key into this file.
"""

import os

# ============================================================
# 1. FOLDERS
# ============================================================

PIPELINE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(PIPELINE_DIR)
CHANNELS_DIR = os.path.join(REPO_ROOT, "channels")

# Root for every channel's working files (research briefs, scripts, rendered
# videos). Each channel gets its own subfolder, named after CHANNEL_NAME,
# unless its profile sets WORK_FOLDER explicitly. Rendered videos are big -
# put this on a disk with room. The environment variable wins if set.
WORK_ROOT = os.environ.get("CHANNEL_WORK_ROOT") or os.path.join(REPO_ROOT, "workspace")

# Which channel to use when a script is run without --channel. None means:
# use the only channel folder if there is exactly one, otherwise ask.
DEFAULT_CHANNEL = os.environ.get("CHANNEL_KEY") or None

# ============================================================
# 2. MONEYPRINTERTURBO ENGINE
#
# Default: this repo's own engine/ folder, run with a Python that has the
# engine's requirements installed, and ffmpeg on PATH.
#
# If you use a "Portable Windows" MoneyPrinterTurbo build (bundled Python +
# ffmpeg), copy this repo's engine/ files over its MoneyPrinterTurbo folder
# and uncomment the block below. See SETUP.md step 2.3.
# ============================================================

MPT_DIR = os.path.join(REPO_ROOT, "engine")
MPT_PYTHON = "python"     # interpreter that has engine/requirements.txt installed
FFMPEG_BINARY = os.environ.get("FFMPEG_BINARY") or "ffmpeg"  # on PATH unless the variable is set

# _MPT_PORTABLE_ROOT = r"C:\mpt-portable"
# MPT_DIR = os.path.join(_MPT_PORTABLE_ROOT, "MoneyPrinterTurbo")
# MPT_PYTHON = os.path.join(_MPT_PORTABLE_ROOT, "lib", "python", "python.exe")
# FFMPEG_BINARY = os.path.join(
#     _MPT_PORTABLE_ROOT, "lib", "ffmpeg", "ffmpeg-7.0-essentials_build", "ffmpeg.exe"
# )

CLI_PATH = os.path.join(MPT_DIR, "cli.py")
MPT_CONFIG_TOML = os.path.join(MPT_DIR, "config.toml")

# ============================================================
# 3. API KEYS (environment variables only)
#    Windows:  setx OPENAI_API_KEY "sk-..."   then open a NEW terminal.
# ============================================================

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
XAI_API_KEY = os.environ.get("XAI_API_KEY")

# ============================================================
# 4. MODEL MENU
#
# Shown by step 1 (research) and step 2 (scripts). Model ids go stale - when
# a run suddenly fails with "model not found", update the id here; nothing
# else in the pipeline cares which model you use.
#
# "reasoning": True for models that accept a reasoning-effort setting. The
# pipeline sends reasoning_effort="none" on short outputs (titles, JSON) for
# those models: a reasoning model given a small token budget can spend all
# of it thinking and return nothing (measured: 6 of 7 short calls failed that
# way before the fix). Never set True on a model that rejects the parameter.
# "free_tier": True for models with a usable free quota; the research step
# tries these first when RESEARCH_TRY_FREE_FIRST is on.
# ============================================================

MODEL_OPTIONS = {
    "1": {"provider": "openai", "model": "gpt-5.6-sol", "name": "GPT-5.6 Sol",
          "description": "OpenAI flagship - best long-form quality, highest cost",
          "reasoning": True, "free_tier": False},
    "2": {"provider": "openai", "model": "gpt-5.6-terra", "name": "GPT-5.6 Terra",
          "description": "OpenAI - quality / cost balance",
          "reasoning": True, "free_tier": False},
    "3": {"provider": "openai", "model": "gpt-5.6-luna", "name": "GPT-5.6 Luna",
          "description": "OpenAI - fast and cheap, good for big batches",
          "reasoning": True, "free_tier": False},
    "4": {"provider": "gemini", "model": "gemini-3.1-pro-preview", "name": "Gemini 3.1 Pro",
          "description": "Google - strong long-context writing",
          "reasoning": False, "free_tier": True},
    "5": {"provider": "gemini", "model": "gemini-flash-latest", "name": "Gemini Flash (latest)",
          "description": "Google - fast; rolling alias so it does not go stale",
          "reasoning": False, "free_tier": True},
    "6": {"provider": "gemini", "model": "gemini-3.1-flash-lite", "name": "Gemini 3.1 Flash Lite",
          "description": "Google - cheapest, high volume",
          "reasoning": False, "free_tier": True},
    "7": {"provider": "xai", "model": "grok-4.6", "name": "Grok 4.6",
          "description": "xAI - its web-search request shape is unverified here (research may error)",
          "reasoning": True, "free_tier": False},
}

# "0) Auto" for research: free Gemini first (cheapest first), paid OpenAI last.
AUTO_CHAIN_KEYS = ["5", "6", "4", "3"]

# When you pick a model BY HAND for research, still try the free models first
# and only then your pick, then the other paid ones. Set False to use exactly
# the model you picked and nothing else.
RESEARCH_TRY_FREE_FIRST = True
PAID_FALLBACK_KEYS = ["3", "2", "1"]

# Cheap, fast, non-reasoning model for the many small utility calls: topic
# de-duplication, per-scene image search terms, title jargon check, fallback
# titles/descriptions at upload time. Needs OPENAI_API_KEY; without it those
# calls fall back to the model you picked for the run.
CHEAP_MODEL = "gpt-4o-mini"

# Reasoning effort for the two BIG calls (story, SSML). None = provider
# default. An open question on the original channels: a long-running cost
# spike matched "cost per request up, request count flat", and these two
# calls never set an effort. Whether "low" keeps story quality has not been
# measured - test on a few scripts before changing it.
STORY_REASONING_EFFORT = None

# ============================================================
# 5. IMAGE GENERATION - thumbnails, AI intro stills, slides
# ============================================================

IMAGE_MODEL = "gpt-image-2"

# LOCKED. Measured at 1536x1024: low ~$0.005/image, medium ~$0.04, high
# ~$0.11+. Thumbnails looked fine at low, and when a thumbnail looks "simple"
# the cause has always been the composition in the prompt, not this setting.
# The pipeline refuses any other value unless you edit core/thumbnails.py on
# purpose.
IMAGE_QUALITY = "low"

# ============================================================
# 6. RUN BEHAVIOUR
# ============================================================

# Stop a batch after this many files fail in a row - it almost always means
# a systemic problem (bad key, retired model id, quota) rather than bad luck.
CONSECUTIVE_FAILURE_LIMIT_TEXT = 3
CONSECUTIVE_FAILURE_LIMIT_RENDER = 2

# Log every AI call's token usage to channels/<key>/state/usage_log.csv so
# "why did this cost so much" is answerable from your own disk.
LOG_TOKEN_USAGE = True

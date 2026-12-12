# Guidance for Claude Code working in this repo

A multi-channel YouTube documentary pipeline (see `README.md`). It is used
to run one or more real channels, so treat every paid call and every upload
as real.

## Where things live

- `pipeline/core/` - the shared mechanics. Change them only for a bug or a
  genuinely new capability; every channel runs through them. Comments name
  the production failure behind most lines - read before deleting.
- `channels/<key>/profile.py` - ALL content decisions for one channel
  (audience, pillars, seeds, script voice, titles, thumbnails, visuals,
  schedule). Channel-specific wording belongs here, never in `core/`.
  Defaults for optional settings: `PROFILE_DEFAULTS` in `core/channel.py`.
- `channels/<key>/settings.json` - the engine render preset (`params`).
- `channels/<key>/state/` - the channel's memory (topic registry, ledgers,
  histories, usage log). Never copy it to another channel; never ship it.
- `pipeline/pipeline_config.py` - machine settings only.
- `engine/` - MoneyPrinterTurbo 1.3.5 with local changes (NOTICE.md). Treat
  as an external dependency: touch it for setup problems or a real engine
  feature, not for refactors. The pipeline calls it through `cli.py` only.

## Rules

1. **No paid calls or uploads without the user's explicit go-ahead.** Steps
   1-4, `run_all_channels.py`, `topic_registry.py seed/audit --deep`,
   `fetch_analytics.py` and anything generating images cost money or touch
   a live channel. Prefer the smallest possible run (one topic, one video)
   and say beforehand what it will cost and do.
2. **Offline checks first, always:** `python tools/selftest.py` after
   changing `core/`; `python tools/check_channel.py --channel <key>` after
   changing a profile or settings file. Both are free.
3. **Thumbnail / image quality stays `"low"`.** `core/thumbnails.py`
   refuses other values on purpose. Do not change it without the user asking
   for it explicitly and more than once.
4. **Secrets never go into tracked files**: API keys are environment
   variables; `engine/config.toml` and every channel's
   `youtube_client_secret.json`, `youtube_token.json`,
   `analytics_token.json` stay local. `build_release.py` excludes them and
   scans the package for key-shaped strings.
5. **New behaviour gets a profile switch** with a default that keeps
   existing channels unchanged (add it to `PROFILE_DEFAULTS`, check it in
   `tools/check_channel.py` if a wrong value would cost a paid run).
6. **A fix in `core/` reaches every channel** - that is the point of this
   layout. The channels this was built from were copies of each other, and a
   fix made in one repeatedly never reached the others.
7. Orchestration passes command-line flags between steps, never answers
   piped into prompts (answers shift silently when a step gains a question).

## Proving a change

- Prompt/script changes: the only real proof is a generated script read end
  to end. Render proof for TTS/subtitle/audio changes is a real rendered
  video with the sound checked to the end - not a diff.
- Topic-guard changes: add a case to `tools/selftest.py` (the registry is
  plain JSON; the no-API paths are testable offline).
- Engine argument changes: `core/mpt.build_cli_args` output must parse with
  the engine's own `cli.parse_args` (no render needed).

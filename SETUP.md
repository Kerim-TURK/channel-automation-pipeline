# Setup Guide

Follow this front to back. Every step ends with a **Check** - something on
your own screen that proves the step worked. Do not move on until it
passes: a problem caught at step 2 takes two minutes; the same problem found
at step 5 looks like "nothing works".

Time: 60-90 minutes, most of it downloads and account sign-ups. You do not
need to know Python; you need to be comfortable with a terminal and a text
editor.

---

## 0. What you are setting up

```
pipeline/     the four steps (research -> script -> video -> upload) and their shared core
channels/     one folder per channel: profile.py (content) + settings.json (render preset)
tools/        helpers: new channel, validator, self-test, parallel runner, and more
engine/       MoneyPrinterTurbo (the renderer) with local modifications
```

Two kinds of settings, never mixed:

| File | Scope | Holds |
|---|---|---|
| `pipeline/pipeline_config.py` | the machine | engine location, work folder, model menu, key names |
| `channels/<key>/profile.py` | one channel | audience, pillars, seed topics, script voice, titles, thumbnails, visuals, schedule |
| `channels/<key>/settings.json` | one channel | voice, picture source, clip length, music, subtitles |
| `engine/config.toml` | the machine | stock-media and TTS keys (**secret**) |

### What this is not

- **Not a money button.** It removes production labour. It does not choose a
  niche, give you taste, or find an audience - those decide whether a
  channel works. Read `docs/PLAYBOOK.md` before you pick a niche.
- **Not free to run.** Every video makes paid AI calls (see 1.2).
- **Not a re-upload machine.** Step 1 researches from scratch with live web
  search, on purpose. Rewriting other creators' videos is a different, much
  riskier thing, and YouTube's inauthentic-content rules aim squarely at it.
- **Not hands-off.** Read what it wrote before it goes out.

---

## 1. Before you start

### 1.1 What you need

| Thing | Why | Notes |
|---|---|---|
| Windows 10/11 | built and run there | macOS/Linux work with a manual engine install |
| ~30 GB free disk | engine, clip cache, renders | a 15-minute video is 300-600 MB |
| Python 3.11+ | the pipeline | the engine itself needs exactly 3.11 - the portable build brings its own |
| One AI provider | research + scripts | OpenAI, Google Gemini or xAI. Gemini has a usable free tier; OpenAI powers the cheap utility model and thumbnails |
| Pexels + Pixabay keys | stock pictures | free, two minutes each |
| A Google account per channel | upload | only for step 4 |

Optional: a paid voice (Speechify, ElevenLabs). The default is a free
Microsoft Edge voice, so you can run everything before paying for narration.

### 1.2 What it costs

Per video: one research call with web search, one big script call (the
largest cost by far), one SSML call if your voice uses pause markup, several
cheap utility calls, one low-quality thumbnail image (about half a cent),
and narration (free on Edge).

Do not trust any number printed here - prices move every quarter. Make one
video, open your provider dashboards, and divide. Every AI call is also
logged to `channels/<key>/state/usage_log.csv`, so "why did this cost so
much" is answerable from your own disk.

---

## 2. Install

### 2.1 Unpack

Short path, no spaces: `C:\channel-pipeline\`. Long paths with spaces cause
hard-to-read failures when the engine calls ffmpeg.

**Check:** `pipeline\`, `channels\`, `tools\` and `engine\` sit side by side.

### 2.2 Python and the pipeline's packages

Install Python from python.org and tick **Add Python to PATH**. In a new
terminal:

```bash
python --version
python -m pip install -r pipeline/requirements.txt
python tools/selftest.py
```

**Check:** the self-test ends with `28/28 passed` (it is offline - no keys,
no cost).

### 2.3 Get the engine rendering on its own

The one step that can genuinely fight you. Do it before anything else.

**Route A - portable build (Windows, recommended).** Download a "Portable
Windows" release of MoneyPrinterTurbo v1.3.5 from its GitHub releases page and
unpack it (e.g. `C:\mpt-portable\`). Copy everything from this repository's
`engine\` folder over its `MoneyPrinterTurbo\` folder, overwriting - that is
what brings Wikimedia pictures, Speechify, the opening effects and the
parallel-render fix. Then in `pipeline\pipeline_config.py` uncomment the
portable block and set `_MPT_PORTABLE_ROOT`.

**Route B - manual.** Follow `engine\README.md`: Python 3.11, ffmpeg on
PATH, `python -m pip install -r engine/requirements.txt`. Leave
`pipeline_config.py` at its defaults (`MPT_DIR` = this `engine\` folder).

**Check (both):** start the engine's web interface (`start.bat`, or
`webui.bat`), type any subject and render one short video by hand. You get a
playable `.mp4`. If not, the problem is in the engine install - its own
README and issue tracker are the place; nothing of this pipeline has run yet.

### 2.4 Engine keys (`engine/config.toml`)

Copy `engine\config.example.toml` to `engine\config.toml` and fill in:

```toml
pexels_api_keys = ["..."]
pixabay_api_keys = ["..."]
```

Optional: `coverr_api_keys`, and the `[speechify]` or `[elevenlabs]`
`api_key` if you use those voices. The picture source in this file does
not matter - every channel sends its own from `settings.json`.

> `config.toml` holds real keys. It never leaves your machine: not in git,
> not in a zip for a friend, not in a forum post. `build_release.py` leaves it
> out automatically.

**Check:** `engine\config.toml` exists with at least one media key.

### 2.5 AI keys - environment variables only

```bash
setx OPENAI_API_KEY "..."
setx GEMINI_API_KEY "..."
setx XAI_API_KEY "..."
```

Only the ones you use. `setx` affects **new** terminals only - close this one.

**Check:** in a new terminal
`python -c "import os; print(bool(os.environ.get('GEMINI_API_KEY')))"` prints
`True` for each key you set.

### 2.6 Where the working files go

Briefs, scripts and videos land in `<WORK_ROOT>\<Channel Name>\`. By default
that is `workspace\` inside this folder. Videos are big - to put them on
another disk, set once:

```bash
setx CHANNEL_WORK_ROOT "D:\ChannelFiles"
```

On the portable route also check `FFMPEG_BINARY` (the portable block sets it;
or `setx FFMPEG_BINARY "C:\path\to\ffmpeg.exe"`).

**Check:**

```bash
python -c "import sys; sys.path.insert(0,'pipeline'); import pipeline_config as c, os; print(os.path.isfile(c.CLI_PATH), c.WORK_ROOT)"
```

prints `True` and the folder you expect.

---

## 3. Make your channel

```bash
python tools/new_channel.py my_channel --name "My Channel"
```

This copies the example's `profile.py` and `settings.json` - and nothing
else: no memory, no credentials. Now the part that decides whether the
channel is worth watching. Give it hours, not minutes.

**`channels/my_channel/profile.py`** - rewrite every content block. The file
is in nine numbered sections with comments explaining each setting. The ones
that matter most:

1. **Identity** - `AUDIENCE`, `CHANNEL_BLURB`, `HOUSE_VOICE`, `TOPIC_DOMAIN`.
   Specific beats general: "forensic reconstructions of maritime disasters
   for people who want to know what actually failed" steers every prompt;
   "history channel" steers nothing.
2. **Research** - `PILLARS` (the recurring *shapes* of story, each with its
   own tone), `RELIABLE_DOMAINS`, `HARD_CONTENT_RULES`.
3. **Seed topics** - 20-40 real, specific subjects, tier 1 = your strongest.
   The pipeline drains tier 1 first. The validator flags two seeds that are
   the same subject.
4. **Script** - `TARGET_WORDS`, `WORDS_PER_MINUTE` (measure them, see 7),
   `PRECISION_RULES` for your niche, the opening pools, CTAs.
5. **Voice limits** - `SSML_ENABLED` and `TTS_CHAR_LIMIT` must match the
   voice in `settings.json` (Edge: SSML off, no limit; Speechify: SSML on,
   20,000; ElevenLabs: see the comment).
6. **Titles**, 7. **Thumbnails** - your rules and 2-3 styles.
8. **Visuals** - depends on the picture source (below).
9. **Upload** - tags, playlist name, description footer, schedule.

**`channels/my_channel/settings.json`** - the render preset:

| Setting | What to know |
|---|---|
| `video_source` | `wikimedia-photos` (real named things: events, ships, artworks), `stock-fallback` (stock video; with a `KEYWORD_POOL` the AI can only pick from your list), `local` (your own approved clips, `LOCAL_LIBRARY`) |
| `voice_name` | Edge `en-US-AndrewNeural-Male` (free), `speechify:<id>:<Name>`, `elevenlabs:<id>:<Name>` |
| `video_clip_duration` | seconds per picture; scenes are sized from it and the measured speech rate |
| `intro_reveal_seconds` | blur-to-sharp silent opening; `opening_cut_seconds` = fast cuts in the opening |
| `bgm_type` / `bgm_volume` | `""` = no music. For music: `tools/build_bgm_mixes.py`, then `"custom"`; keep volume near 0.15 |

For a non-English channel set `LANGUAGE` / `LANGUAGE_NAME` in the profile and
pick a voice that really speaks that language - test it on a real paragraph
first. (Measured: some "multilingual" premium voices read Turkish with the
wrong vowels on every line; the free Edge voice was correct.)

**Check:**

```bash
python tools/check_channel.py --channel my_channel
```

ends with `OK: 0 errors`. It is offline and catches most mistakes that would
otherwise cost a paid run: unknown pillars, duplicate seeds, a script
budget over the voice's character limit, placeholders the prompts never
fill, leftover example text, missing files.

---

## 4. Your first video

Run the steps one by one the first time.

```bash
python pipeline/1_research_topics.py --channel my_channel --count 1
```

**Check:** a brief in `<WORK_ROOT>\My Channel\briefs\` with real facts and a
`Sources consulted:` list of real URLs.

```bash
python pipeline/2_generate_script_from_brief.py --channel my_channel --count 1
```

**Check:** a `.docx` in `scripts\` and its THUMBNAIL INFO doc in
`scripts\thumbnail_info\`. **Read the script end to end.** This is the most
informative thing you will do all setup. If the writing is wrong for your
channel, the fix is the profile, not the code.

```bash
python pipeline/3_generate_video_from_script.py --channel my_channel --count 1
```

The slow one - minutes to an hour depending on length and CPU; the first run
also fills caches.

**Check:** `videos\1\` holds a playable `.mp4`, the script copy, the
THUMBNAIL INFO doc and `render_info.json`. **Watch the whole video once.**
Specifically check the sound runs to the very end.

---

## 5. YouTube upload (per channel)

One-time, about 15 minutes, **for each channel** (each has its own Google
account and its own credentials):

1. [console.cloud.google.com](https://console.cloud.google.com/) - create a
   project, enable **YouTube Data API v3** (and **YouTube Analytics API** if
   you want the analytics tool).
2. OAuth consent screen: fill it in, add your Google account as a test user.
   Then **publish it to "In production"** - in "Testing" mode Google expires
   the login every 7 days. (The pipeline recovers by asking again in the
   browser, but an unattended overnight run cannot click that.)
3. Credentials - **OAuth client ID**, type **Desktop app**. Download the JSON
   and save it as `channels\my_channel\youtube_client_secret.json`.
4. On YouTube: verify the channel (phone) - unverified channels cannot
   upload videos over 15 minutes or set custom thumbnails.

In `profile.py`, section 9: `SCHEDULE_TIMEZONE` (e.g. `"Europe/Warsaw"`),
`SCHEDULE_HOUR`, `SCHEDULE_EVERY_N_DAYS`, optional `SCHEDULE_START_DATE`,
`PLAYLIST_TITLE`.

```bash
python pipeline/4_upload_to_youtube.py --channel my_channel --count 1
```

The first run opens the browser for consent and prints which YouTube
channel the login uploads to - check it is the right one.

**Check:** in YouTube Studio the video is **private, scheduled** at your
slot, with its thumbnail, in the playlist. Look at it there before trusting
the next run.

How it schedules: the next slot comes from the channel's real latest video
on YouTube (published or scheduled), never from a local counter, and never
lands in the past - YouTube does not reject a past `publishAt`, it publishes
immediately.

**Quota:** a new Google project gets 10,000 units a day; an upload costs
about 1,600 - roughly six uploads a day. Step 4 stops cleanly on the quota
error; it resets at midnight Pacific time.

> `youtube_client_secret.json`, `youtube_token.json` and
> `analytics_token.json` are upload/read access to that channel. Never share
> them.

---

## 6. Running it every day

```bash
python pipeline/0_run_pipeline.py --channel my_channel
```

asks every question first, then runs the four steps unattended. With every
flag given it asks nothing - suitable for Windows Task Scheduler:

```bash
python pipeline/0_run_pipeline.py --channel my_channel --research-model 0 --research-count 1 --script-model 2 --count 1 --upload --no-shutdown
```

Model `0` = automatic: free Gemini first, paid OpenAI only when the free
quota is used up. Several channels in parallel, one log each in `logs\`:

```bash
python tools/run_all_channels.py --script-model 2 --count 1
```

A healthy rhythm: research and script a few days ahead, **read the
scripts**, render and schedule overnight.

---

## 7. Measure, then improve

| Tool | When |
|---|---|
| `tools/measure_speech_rate.py --channel k --minutes 15` | after the first 2-3 videos, and after any voice change: prints the real words-per-minute and suggests `WORDS_PER_MINUTE` / `TARGET_WORDS` |
| `tools/fetch_analytics.py --channel k` | weekly: view percentage per video, traffic sources; saves a snapshot for before/after comparisons of a prompt change |
| `tools/topic_registry.py audit --channel k` | now and then: two entries that are the same subject |
| `tools/topic_registry.py seed --channel k --youtube` | once, if the channel already had videos before this pipeline |
| `tools/scan_audio.py --channel k` | after an engine change: re-checks every produced video's sound |
| `tools/collect_stock_clips.py --channel k` | to review the stock footage used - the path to your own clip library |
| `tools/build_bgm_mixes.py` | to turn music tracks into 20-minute mixes |

The API does not give impressions or click-through rate for a normal channel
- those are only in YouTube Studio. The view percentage it does give judges
the script, which is what you change most.

---

## 8. Troubleshooting

**`python` is not recognized** - Python is not on PATH; reinstall with the
box ticked, or use `py -3.11`.

**"API key not found" although you set it** - `setx` only reaches new
terminals.

**Step 3 fails at once with a path or ffmpeg error** - check `CLI_PATH`,
`MPT_PYTHON`, `FFMPEG_BINARY` in `pipeline_config.py` (2.6). Second suspect:
a long path with spaces.

**Pictures are generic** - on `wikimedia-photos` that means Commons had
nothing for the named thing; make topics more specific (named ships,
flights, artworks, people). On stock: stock libraries cannot show specific
real things ("Venus" returns an Icelandic lava field) - describe what stock
really contains, or move to your own clip library.

**The video is much shorter than the script** - the voice provider cut the
narration short. Re-run first (it is usually intermittent); the engine's
Speechify path already checks and retries a truncated stream.

**Sound stops mid-video** - step 4's audio check quarantines such files into
`videos\audio_broken\` instead of uploading them. Check the raw narration
in the engine's `storage\tasks\<task id>\audio.mp3` (the id is in the
folder's `render_info.json`) before blaming the voice provider - in every
case investigated so far the voice file was fine and the damage came later.

**Research keeps failing validation** - the brief must list real source
URLs; a model without working web search cannot. Use model 0 (automatic) or
a Gemini/OpenAI model.

**A topic was wrongly blocked as a duplicate** - see the reason in
`briefs\duplicate_log.txt`, then
`python tools/topic_registry.py remove --channel k <id>` and move the brief
back from `briefs\duplicate_topic\`.

**Upload fails at the Google consent screen** - your account is not a test
user, or the consent screen is not configured (section 5). If it worked
before, delete the channel's `youtube_token.json` and run again.

**A run costs far more than expected** - open `state\usage_log.csv`. The
script model dominates; check you are not researching topics you never
render.

---

## 9. Cost control

1. Set a **hard monthly cap** in every provider dashboard - a cap, not an
   alert.
2. Cheap model for research, better model for scripts.
3. Test a prompt change on one or two videos, not twenty.
4. Do not research topics you will not render.
5. Thumbnail quality is locked to `low` on purpose (about 20x cheaper than
   high, and it was never the reason a thumbnail looked weak).

## 10. Keeping it working

- **Model names retire.** "Model not found" means update the id in
  `pipeline_config.py`; nothing else cares which model you use.
- **Platform rules tighten.** Channels survive them when a person makes real
  editorial choices and the automation does the labour.
- **Engine updates.** `engine/` is modified (see NOTICE.md); a newer upstream
  version needs those changes re-applied.
- **Keys leak.** If a folder ever leaves your machine with a key in it,
  rotate the key.

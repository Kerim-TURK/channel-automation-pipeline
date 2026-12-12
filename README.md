# YouTube Channel Automation Pipeline

![Python](https://img.shields.io/badge/python-3.11-3776AB?logo=python&logoColor=white) ![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue) ![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey)

[![39-second overview of the pipeline - click to play](docs/media/overview.jpg)](https://cdn.jsdelivr.net/gh/Kerim-TURK/channel-automation-pipeline@670230da6cba672e04adc1f4052824343ddd2f7d/docs/media/overview.mp4)

*39-second overview (with narration). Click to play.*

An end-to-end pipeline for faceless documentary-style YouTube channels: it
researches a real topic with live web search, writes a narrated script,
renders the video (voice, pictures, music) with a modified
[MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo), makes a
thumbnail, and schedules the upload.

It is distilled from five channels that ran on it in production (history,
aviation and maritime disasters, space missions, art crime, and a
Turkish-language psychology channel). Everything they had in common is in
`pipeline/core/`; everything that made each one *itself* is one file per
channel. Most of the code comments say which real failure a line exists for
- read them before deleting anything.

## How it is different

Most AI video tools turn a prompt into one short clip. This pipeline runs a
whole channel, week after week:

| | Typical AI video tools | This pipeline |
|---|---|---|
| **Output** | One short clip at a time | Long-form episodes (~15 min) for whole channels, several in parallel |
| **Facts** | Whatever the model remembers | Live web research; the brief must cite real source URLs |
| **Repetition** | Nothing stops the same story twice | Topic memory: the same event under a new title is caught and skipped |
| **Script quality** | One prompt, take it or leave it | Code-level checks (length, pauses, clichés, openings) with corrective retries |
| **Publishing** | You download and upload by hand | Audio check, thumbnail, playlist and a private, scheduled upload |
| **Ownership** | Subscription, their servers | Runs on your machine, open source (AGPL-3.0); you pay only the API calls you make |

It is not a prototype: five channels ran on it in production, and the code
comments record the failures that shaped it.

## Demos

First 30 seconds of three real episodes rendered end to end by the pipeline,
each from a different channel profile. The pictures are not only stock footage:
the first one is built entirely from AI-generated images. Click a picture to play (720p, with sound).

| History for sleep | Space history | Wilderness mysteries |
|:---:|:---:|:---:|
| [![How Did Vikings Sleep in a Longhouse](docs/media/demo_vikings.jpg)](https://cdn.jsdelivr.net/gh/Kerim-TURK/channel-automation-pipeline@670230da6cba672e04adc1f4052824343ddd2f7d/docs/media/demo_vikings.mp4) | [![Voyager 2: The Spacecraft That Visited All Four Outer Planets](docs/media/demo_voyager.jpg)](https://cdn.jsdelivr.net/gh/Kerim-TURK/channel-automation-pipeline@670230da6cba672e04adc1f4052824343ddd2f7d/docs/media/demo_voyager.mp4) | [![5 Hardest To Explain Missing Person Cases in National Parks](docs/media/demo_missing411.jpg)](https://cdn.jsdelivr.net/gh/Kerim-TURK/channel-automation-pipeline@670230da6cba672e04adc1f4052824343ddd2f7d/docs/media/demo_missing411.mp4) |
| **AI-generated images** (GPT Image), one per scene, with drifting embers and calm narration | **Stock footage** matched scene by scene to the narration | **Stock footage**, blurred silent reveal into aerial landscapes |

## Layout

```
pipeline/                 the four steps + the orchestrator
  0_run_pipeline.py       runs 1-4 for one channel (all questions up front, or all flags)
  1_research_topics.py    topic -> research brief (live web search, real source URLs)
  2_generate_script_from_brief.py   brief -> narration script + title/thumbnail/description doc
  3_generate_video_from_script.py   script -> finished video (engine render + final polish)
  4_upload_to_youtube.py  video -> private, scheduled YouTube upload + thumbnail + playlist
  pipeline_config.py      MACHINE settings: engine path, work folder, model menu, API key names
  core/                   the shared mechanics (prompts, checks, topic guard, visuals, upload...)

channels/
  example_history/        a complete, working example channel
    profile.py            EVERYTHING that makes the channel itself: audience, pillars, seed
                          topics, voice of the script, titles, thumbnails, visuals, schedule
    settings.json         the engine's render preset: voice, picture source, music, subtitles
    state/                the channel's memory (created on first run; never shared)

tools/                    new channel, validator, self-test, parallel runner, topic registry,
                          music mixes, speech-rate meter, analytics, audio scan, clip review
engine/                   MoneyPrinterTurbo v1.3.5 with local modifications (see NOTICE.md)
docs/PLAYBOOK.md          what was learned running the channels - read before you choose a niche
SETUP.md                  install and first video, step by step, with a check after every step
```

## One channel = one folder

```
python tools/new_channel.py my_channel --name "My Channel"   # copy the example
# rewrite channels/my_channel/profile.py for your niche - all of it
python tools/check_channel.py --channel my_channel            # offline check, no cost
python pipeline/0_run_pipeline.py --channel my_channel
```

Several channels run from the same install and never see each other's
files. `python tools/run_all_channels.py --script-model 2 --count 1` runs
them all in parallel, unattended, with one log per channel.

## What is built in (the short list)

- **Research with real sources**: web-search research that must return real
  source URLs, seed topic pools drained best-first, open discovery after
  that, free Gemini tried first with paid fallbacks.
- **Topic guard**: every subject is identified (canonical name + identity
  keys) and checked against everything the channel ever covered, so the
  same event under a different title is caught. Countdown items never block
  their own full episode later.
- **Scripts that hold attention**: a measured opening shape, the paradox
  first, open loops, a late turn, honest outcome endings, fact density
  rules, banned clichés and meta-words, code-level checks with corrective
  retries, variety memory so openings and headlines do not repeat.
- **Voice-aware limits**: script length and SSML pause density are sized to
  the TTS provider's real limits; pauses are repaired in code, not hoped for.
- **Five picture modes**: Wikimedia Commons (real named things), a curated
  stock pool, free stock terms, your own approved clip library, or AI-generated
  images (GPT Image), one per scene.
- **Safe rendering**: own task ids, salvage of finished videos the engine
  mislabels as failed, full logs, final polish (grade, blur-in, grain, fades).
- **Safe publishing**: audio check before upload (broken files are
  quarantined, never published), private + scheduled uploads with a
  past-slot guard, thumbnails after the upload, playlists by name, synthetic
  media disclosure, quota stop.

## Before you start

- **It costs money to run.** Every video makes paid AI calls. Start with one
  video, then check your provider dashboards. Set spend caps.
- **Read what it writes.** The day nobody reads the scripts before they go
  out is the day the channel becomes whatever the model felt like doing -
  which is exactly what YouTube's inauthentic-content rules target.
- **Secrets stay home**: `engine/config.toml` and every channel's
  `youtube_client_secret.json`, `youtube_token.json` and
  `analytics_token.json`. `build_release.py` leaves all of them out and
  refuses to build if anything key-shaped slips into the package.

Start with **[SETUP.md](SETUP.md)**.

```bash
git clone https://github.com/Kerim-TURK/channel-automation-pipeline.git
cd channel-automation-pipeline
python tools/selftest.py        # offline, free
```

## License

[AGPL-3.0](LICENSE), with one added term: keep the credit
"Based on Channel Automation Pipeline by Kerim TURK" and a link to this repository in any copy,
fork or service built on it. Running it for your own channels needs no permission, and the
videos you make are yours. Want to use it in a closed-source product? A commercial licence is
available - open an issue. Details in [NOTICE.md](NOTICE.md).

Releases up to v1.0.0 were MIT and stay MIT. The `engine/` folder is
[MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) (MIT) with
local modifications; see [NOTICE.md](NOTICE.md). No music and no proprietary
fonts are included.

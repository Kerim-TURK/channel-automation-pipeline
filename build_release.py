"""
Build the shareable ZIP of this pipeline.

Run:  python build_release.py

It never modifies this folder: it copies what should ship into
_build/<package>/, checks the copy for anything that looks like a secret, and
zips it. This script itself does not ship.

What it deliberately leaves out, and why:

  Secrets          engine/config.toml, every channel's YouTube OAuth client,
                   upload token and analytics token. Shipping any of them hands
                   the recipient your API keys or upload access to your channel.
  Channel memory   channels/*/state (topic registry, histories, cost log) - it
                   belongs to that channel, and a new channel must start empty.
  Your channels    Only the channels in SHIP_CHANNELS go out (the worked
                   example). Your real channels' profiles are your editorial
                   work; they stay here even if they live in channels/.
  Working files    workspace/, logs/, engine/storage/ (renders, clip cache).
  Proprietary
  fonts            Microsoft YaHei / STHeiti arrive with upstream
                   MoneyPrinterTurbo; redistributing them is not ours to do.
                   They exist for Chinese subtitles. 128 MB.
  Bundled music    engine/resource/songs/*.mp3 ship with upstream with no clear
                   redistribution licence. The folder ships empty with a README.
  Tests / cruft    engine/test (needs the removed fonts), __pycache__, *.pyc,
                   *.bak*, .git, .github.

After copying, every text file in the staging folder is scanned for
key-shaped strings (OpenAI / Google / xAI keys, OAuth refresh tokens,
client secrets). One hit stops the build - nothing is zipped.
"""

import fnmatch
import os
import re
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE_NAME = "channel-automation-pipeline"
STAGING = os.path.join(HERE, "_build", PACKAGE_NAME)
ZIP_PATH = os.path.join(HERE, "_build", PACKAGE_NAME + ".zip")

# Channel folders that ship. Everything else under channels/ stays home.
SHIP_CHANNELS = {"example_history"}

EXCLUDE_DIR_NAMES = {"__pycache__", ".git", ".github", "_build", ".idea", ".vscode"}

# Relative paths (with everything under them); fnmatch patterns allowed.
EXCLUDE_PATHS = (
    "engine/test",
    "engine/storage",
    "workspace",
    "logs",
    "channels/*/state",
)

EXCLUDE_FILES = (
    "build_release.py",
    "engine/config.toml",
    "engine/config.toml.bak",
    "channels/*/youtube_client_secret.json",
    "channels/*/youtube_token.json",
    "channels/*/analytics_token.json",
    "channels/*/client_secret*.json",
)

EXCLUDE_FILENAMES = {
    "MicrosoftYaHeiBold.ttc", "MicrosoftYaHeiNormal.ttc", "STHeitiLight.ttc", "STHeitiMedium.ttc",
    "UTM Kabel KT.ttf",
}
EXCLUDE_SUFFIXES = (".pyc", ".pyo")

# Everything under these folders is dropped, but the folder itself ships.
EMPTY_BUT_KEEP = ("engine/resource/songs",)

TEXT_SUFFIXES = (".py", ".md", ".txt", ".json", ".toml", ".cfg", ".ini", ".yml", ".yaml", ".bat", ".sh", ".csv")
SECRET_PATTERNS = (
    ("OpenAI key", re.compile(r"sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("xAI key", re.compile(r"xai-[A-Za-z0-9]{20,}")),
    ("OAuth refresh token", re.compile(r"\"refresh_token\"\s*:\s*\"1//")),
    ("OAuth client secret", re.compile(r"GOCSPX-[A-Za-z0-9_-]{10,}")),
)

NOTICE = """Copyright and licence
=====================

Channel Automation Pipeline
Copyright (C) 2026 Kerim TURK - https://github.com/Kerim-TURK/channel-automation-pipeline

This program is free software: you can redistribute it and/or modify it
under the terms of the GNU Affero General Public License as published by the
Free Software Foundation, version 3 (see LICENSE), with the additional term
below.

Additional term (AGPL-3.0 section 7(b)) - attribution
-----------------------------------------------------
Any copy, modified version or network service based on this program must
keep, in its documentation and in its "about" or credits screen (if it has
one), the notice:

    Based on Channel Automation Pipeline by Kerim TURK
    https://github.com/Kerim-TURK/channel-automation-pipeline

Running the pipeline for your own YouTube channels needs no permission, and
the videos it produces are yours; they do not have to carry this notice.

Commercial licence
------------------
If you want to use this code in a closed-source product or service without
the AGPL obligations, a separate commercial licence is available. Open an
issue on the repository to get in touch.

Earlier releases
----------------
Releases up to and including v1.0.0 were published under the MIT License and
stay available under it.


Third-Party Notices
===================

MoneyPrinterTurbo
-----------------
The `engine/` folder is MoneyPrinterTurbo v1.3.5 by Harry, used under the MIT
License, with local modifications:

  - Wikimedia Commons photo source ("wikimedia-photos"): searches a real
    proper noun first, keeps only commercially usable licences, falls back
    to stock photos, and turns photos into slow pan/zoom clips
  - "stock-fallback" source: Pexels -> Pixabay -> Coverr, photo search for
    Pexels and Pixabay
  - a memory of recently used stock assets (material_recent_use.py) so
    consecutive videos do not reuse the same clips
  - scene-matched materials (each search term covers its own stretch of
    narration)
  - Speechify TTS (voice list, SSML, long-text handling, a decode check that
    retries a silently truncated audio stream); Gemini TTS long-text
    splitting with matched joins
  - a blurred silent opening reveal and a fast-cut opening
  - a per-render temporary audio folder (concurrent renders no longer cut
    each other's sound off)
  - SSML tags stripped from subtitle text
  - command-line flags for all of the above, plus --task-id
  - WebUI: Speechify and stock-fallback options; Latin default font

    https://github.com/harry0703/MoneyPrinterTurbo

The MIT License text as distributed with that project is included at
`engine/LICENSE`. The copyright notice is reproduced as required:

    Copyright (c) 2024 Harry

    Permission is hereby granted, free of charge, to any person obtaining a
    copy of this software and associated documentation files (the
    "Software"), to deal in the Software without restriction, including
    without limitation the rights to use, copy, modify, merge, publish,
    distribute, sublicense, and/or sell copies of the Software, and to
    permit persons to whom the Software is furnished to do so, subject to
    the following conditions:

    The above copyright notice and this permission notice shall be included
    in all copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
    OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
    MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
    IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
    CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
    TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
    SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

Fonts
-----
`engine/resource/fonts/` ships Be Vietnam Pro and Charm (SIL Open Font
License 1.1). The CJK fonts that arrive with upstream MoneyPrinterTurbo
(Microsoft YaHei, STHeiti) are proprietary and are NOT redistributed. For
Chinese, Japanese or Korean subtitles, add a CJK font you are licensed to use.

Background music
----------------
No music ships. `engine/resource/songs/` is empty by design - see the
README.txt inside it.

Services you supply yourself
----------------------------
The pipeline calls external services you sign up for and pay for directly:
AI text and image providers (OpenAI, Google Gemini, xAI), stock media
(Pexels, Pixabay, Coverr, Wikimedia Commons), optional paid TTS (Speechify,
ElevenLabs) and the YouTube Data API. Their terms are between you and them.
"""

SONGS_README = """Put background music here - only music you are allowed to use in
monetised YouTube videos (YouTube Audio Library, Epidemic Sound, Artlist,
Uppbeat, your own).

No music ships with this package: the tracks that come with upstream
MoneyPrinterTurbo have no clear redistribution licence.

Do not use a single 3-minute track - the engine loops it with an audible seam
every few minutes. Build 20-minute mixes instead:

    python tools/build_bgm_mixes.py --channel <key> --source-dir <folder with your tracks>

It writes the mixes into this folder and prints a BGM_POOL block for the
channel's profile.py. Then set "bgm_type": "custom" in the channel's
settings.json.
"""


def rel_of(path):
    return os.path.relpath(path, HERE).replace(os.sep, "/")


def matches(rel, patterns):
    for pattern in patterns:
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(rel, pattern + "/*"):
            return True
    return False


def is_excluded(rel, name, is_dir=False):
    parts = rel.split("/")
    if len(parts) >= 2 and parts[0] == "channels" and parts[1] not in SHIP_CHANNELS:
        return True
    if matches(rel, EXCLUDE_PATHS):
        return True
    if is_dir:
        return name in EXCLUDE_DIR_NAMES
    if matches(rel, EXCLUDE_FILES) or name in EXCLUDE_FILENAMES:
        return True
    if name.endswith(EXCLUDE_SUFFIXES) or ".bak" in name:
        return True
    return any(rel.startswith(prefix + "/") for prefix in EMPTY_BUT_KEEP)


def scan_for_secrets(root):
    hits = []
    for folder, _, files in os.walk(root):
        for name in files:
            if not name.lower().endswith(TEXT_SUFFIXES):
                continue
            path = os.path.join(folder, name)
            try:
                text = open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(text):
                    hits.append((os.path.relpath(path, root), label))
    return hits


def build():
    if os.path.isdir(os.path.join(HERE, "_build")):
        shutil.rmtree(os.path.join(HERE, "_build"))
    os.makedirs(STAGING)

    copied = skipped = 0
    for root, dirs, files in os.walk(HERE):
        dirs[:] = [d for d in dirs if not is_excluded(rel_of(os.path.join(root, d)), d, is_dir=True)]
        for name in files:
            src = os.path.join(root, name)
            rel = rel_of(src)
            if is_excluded(rel, name):
                skipped += 1
                continue
            dst = os.path.join(STAGING, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1

    for rel in EMPTY_BUT_KEEP:
        os.makedirs(os.path.join(STAGING, rel), exist_ok=True)
    for key in SHIP_CHANNELS:
        os.makedirs(os.path.join(STAGING, "channels", key, "state"), exist_ok=True)
    with open(os.path.join(STAGING, "NOTICE.md"), "w", encoding="utf-8") as handle:
        handle.write(NOTICE)
    with open(os.path.join(STAGING, "engine", "resource", "songs", "README.txt"), "w", encoding="utf-8") as handle:
        handle.write(SONGS_README)

    hits = scan_for_secrets(STAGING)
    if hits:
        print("BUILD STOPPED - something that looks like a secret is in the package:")
        for path, label in hits:
            print(f"  {label}: {path}")
        print(f"Nothing was zipped. Staging left for inspection: {STAGING}")
        sys.exit(1)

    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for root, dirs, files in os.walk(STAGING):
            if not files and not dirs:  # keep empty folders (songs/, state/)
                archive.write(root, os.path.join(PACKAGE_NAME, os.path.relpath(root, STAGING)) + "/")
            for name in files:
                full = os.path.join(root, name)
                archive.write(full, os.path.join(PACKAGE_NAME, os.path.relpath(full, STAGING)))

    print("copied %d files, skipped %d" % (copied, skipped))
    print("secret scan: clean")
    print("zip: %s (%.1f MB)" % (ZIP_PATH, os.path.getsize(ZIP_PATH) / 1048576))
    return STAGING, ZIP_PATH


if __name__ == "__main__":
    build()

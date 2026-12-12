Copyright and licence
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

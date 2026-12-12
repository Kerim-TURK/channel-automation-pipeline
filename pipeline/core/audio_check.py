"""Last check before upload: does the finished video's audio survive to the end?

The bug this guards against: narration AND background music dying at the same
instant partway through a video, with ffmpeg still exiting 0 and the file
still "valid". The root cause turned out to be concurrent renders writing to
the SAME temporary audio file (fixed in the engine: video.py
_get_temp_audio_dir now uses a per-render folder) - but a check that costs a
few seconds is cheap insurance against the next unknown cause, and it caught
real broken files that would otherwise have been published.

One linear decode pass, audio only, two independent signals:
  1. trailing silence: a silent stretch of >= 5 s that runs to the very end
     (natural pauses and the ~3 s music fade-out stay under the threshold);
  2. decode shortfall: ffmpeg's last "time=" progress vs the container's
     declared Duration. On a corrupt AAC packet ffmpeg can stop decoding
     entirely and STILL exit 0 - clean files differ by ~0.01 s, broken ones by
     minutes, so 3 s separates them easily. Exit code alone does NOT catch it.

If audio ever cuts out again, check the raw engine audio first
(storage/tasks/<id>/audio.mp3) before blaming the TTS provider - in every case
investigated, the TTS file decoded perfectly and the damage was downstream.
"""

import os
import re
import subprocess

from core.util import move_unique

SILENCE_NOISE_FLOOR_DB = -50
MIN_SILENCE_SECONDS = 5.0
END_EPSILON_SECONDS = 1.5
DECODE_SHORTFALL_SECONDS = 3.0

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d\d):(\d\d(?:\.\d+)?)")
_SILENCE_START_RE = re.compile(r"silence_start:\s*(-?[\d.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*(-?[\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)")
_PROGRESS_RE = re.compile(r"time=(\d+):(\d\d):(\d\d(?:\.\d+)?)")


class AudioCheckResult(object):
    def __init__(self, broken, reason, duration=None):
        self.broken = broken
        self.reason = reason
        self.duration = duration

    def __repr__(self):
        return "AudioCheckResult(broken=%r, reason=%r)" % (self.broken, self.reason)


def _seconds(match):
    h, m, s = match
    return int(h) * 3600 + int(m) * 60 + float(s)


def analyse(stderr_text, returncode=0):
    """Pure function over ffmpeg's stderr - separated so it can be tested."""
    duration_match = _DURATION_RE.search(stderr_text)
    duration = _seconds(duration_match.groups()) if duration_match else None
    if returncode != 0:
        return AudioCheckResult(True, "ffmpeg could not decode the audio (exit code %s)" % returncode, duration)
    progress = _PROGRESS_RE.findall(stderr_text)
    last = _seconds(progress[-1]) if progress else None
    if duration is not None and last is not None and duration - last > DECODE_SHORTFALL_SECONDS:
        return AudioCheckResult(True, "decoding stopped at %.1fs of a declared %.1fs - the audio stream "
                                      "ends early (corrupt packet)" % (last, duration), duration)
    events = []
    for line in stderr_text.splitlines():
        start = _SILENCE_START_RE.search(line)
        if start:
            events.append({"start": float(start.group(1)), "end": None, "length": None})
            continue
        end = _SILENCE_END_RE.search(line)
        if end and events and events[-1]["end"] is None:
            events[-1]["end"], events[-1]["length"] = float(end.group(1)), float(end.group(2))
    if not events:
        return AudioCheckResult(False, "no silent stretches", duration)
    tail = events[-1]
    if tail["end"] is None:
        remaining = (duration - tail["start"]) if duration is not None else None
        if remaining is None or remaining >= MIN_SILENCE_SECONDS:
            return AudioCheckResult(True, "silent from %.1fs to the end" % tail["start"], duration)
        return AudioCheckResult(False, "final silence below the threshold", duration)
    if (duration is not None and duration - tail["end"] <= END_EPSILON_SECONDS
            and tail["length"] >= MIN_SILENCE_SECONDS):
        return AudioCheckResult(True, "silent from %.1fs to the end (%.1fs)" % (tail["start"], tail["length"]), duration)
    return AudioCheckResult(False, "pauses present but none runs to the end", duration)


def check_video_audio(video_path, ffmpeg_binary, timeout=1800):
    if not os.path.exists(video_path):
        return AudioCheckResult(False, "file not found: %s" % video_path)
    command = [ffmpeg_binary, "-v", "info", "-i", video_path, "-vn", "-map", "0:a:0",
               "-af", "silencedetect=noise=%sdB:d=%s" % (SILENCE_NOISE_FLOOR_DB, MIN_SILENCE_SECONDS),
               "-f", "null", "-"]
    try:
        process = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired:
        return AudioCheckResult(True, "ffmpeg timed out (file may be corrupt or stuck)")
    except FileNotFoundError:
        return AudioCheckResult(False, "ffmpeg not found (%s) - check skipped" % ffmpeg_binary)
    return analyse(process.stderr.decode("utf-8", errors="replace"), process.returncode)


def quarantine(video_folder, quarantine_root, reason):
    """Moves the WHOLE video folder aside so nothing of it gets uploaded."""
    destination = move_unique(video_folder, quarantine_root)
    try:
        with open(os.path.join(destination, "AUDIO_BROKEN_REASON.txt"), "w", encoding="utf-8") as handle:
            handle.write(reason + "\n")
    except OSError:
        pass
    return destination

"""Build ~20-minute crossfaded background-music mixes from a folder of tracks.

    python tools/build_bgm_mixes.py --channel my_channel --source-dir "D:/music/my channel"
    python tools/build_bgm_mixes.py --source-dir tracks --output-dir out --prefix DARK

WHY MIXES: the engine picks ONE music file and hard-loops it for the whole
video. On a 15-minute video a 3-minute track repeats five times with an
audible seam at every loop point. A 20-minute mix is longer than any video,
so the engine just trims it and the loop never fires.

Mix N always OPENS with track N, so every track is guaranteed to be heard
(the engine trims the mix to the video length, and the opener is always
inside that window). The rest of each mix is a random, non-repeating draw
from the other tracks; two variants of the same piece ("Static Dread (2)",
"Static Dread (3)") are never placed back to back. A small pool (under 20
minutes in total) is cycled instead of failing - a repeat 15 minutes later is
inaudible under narration.

Loudness is MEASURED per track (loudnorm analysis) and applied as a plain
volume shift, which keeps each track's own dynamics - loudnorm's single-pass
compressor flattened the quiet ambient passages.

Output goes to the engine's resource/songs folder by default, because the
engine only accepts music from there (or from storage/bgm). The script prints
a BGM_POOL block to paste into the channel's profile.py; set "bgm_type" to
"custom" in settings.json to use it. Use music you have the rights to.
"""

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys

import _bootstrap  # noqa: F401
import pipeline_config as cfg

TARGET_SECONDS = 20 * 60
CROSSFADE = 4.0            # seconds of overlap between consecutive tracks
MAX_SEGMENT = 360.0        # one long track contributes at most 6 minutes
LOUDNESS_TARGET = -18.0    # LUFS
MAX_GAIN_DB = 12.0
BITRATE = "160k"           # ~24 MB per mix, under the engine's 30 MB upload cap
SAMPLE_RATE = 44100
FADE_IN = 1.5
FADE_OUT = 5.0
SEED = 20260901            # fixed, so a re-run reproduces the same mixes
AUDIO_EXTENSIONS = (".mp3", ".wav", ".m4a", ".flac", ".ogg")

DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)")
VARIANT_SUFFIX_RE = re.compile(r"\s*[\(\[]\d+[\)\]]\s*$|[-_ ](?:v|take|alt)?\d+$", re.IGNORECASE)


def run(args):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")


def probe_duration(path):
    match = DURATION_RE.search(run([cfg.FFMPEG_BINARY, "-hide_banner", "-i", path]).stderr)
    if not match:
        raise RuntimeError("could not read the duration of " + path)
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def measure_gain_db(path, duration):
    """dB needed to reach LOUDNESS_TARGET. Long tracks are sampled from the
    middle five minutes - steady beds, so the sample is representative."""
    args = [cfg.FFMPEG_BINARY, "-hide_banner", "-nostats"]
    if duration > 300:
        args += ["-ss", "%.2f" % (duration / 2 - 150), "-t", "300"]
    args += ["-i", path, "-af", "loudnorm=I=%s:TP=-2:LRA=11:print_format=json" % LOUDNESS_TARGET,
             "-f", "null", "-"]
    stderr = run(args).stderr
    start, end = stderr.rfind("{"), stderr.rfind("}")
    if start == -1 or end == -1:
        print("  ! loudness unreadable, leaving %s at 0 dB" % os.path.basename(path))
        return 0.0
    measured = float(json.loads(stderr[start:end + 1])["input_i"])
    if measured <= -70:  # near-silence reports -inf-like values
        return 0.0
    return max(-MAX_GAIN_DB, min(MAX_GAIN_DB, LOUDNESS_TARGET - measured))


def family_of(stem):
    return VARIANT_SUFFIX_RE.sub("", stem).strip().lower()


def label_of(stem):
    return re.sub(r"[^A-Za-z0-9]+", "-", VARIANT_SUFFIX_RE.sub("", stem)).strip("-") or "track"


def build_segments(opener, others, rng):
    """Opener first, then shuffled draws until the crossfaded total covers
    TARGET_SECONDS. When every track left in the draw is a variant of the one
    just played, a fresh shuffled round is added BEFORE choosing - the first
    version only looked inside the leftovers and, at the end of a round, put
    "Static Dread (2)" straight after "Static Dread (1)"."""
    pool = others[:]
    rng.shuffle(pool)
    segments, total = [opener], opener["seg_len"]
    while total - CROSSFADE * (len(segments) - 1) < TARGET_SECONDS:
        last = segments[-1]

        def fits(track):
            return track["family"] != last["family"] and track["name"] != last["name"]

        if not any(fits(t) for t in pool):
            refill = (others or [opener])[:]
            rng.shuffle(refill)
            pool += refill
        index = next((i for i, t in enumerate(pool) if fits(t)), 0)  # 0: nothing can fit
        chosen = pool.pop(index)
        segments.append(chosen)
        total += chosen["seg_len"]
    return segments


def render_mix(segments, out_path, rng):
    args = [cfg.FFMPEG_BINARY, "-y", "-hide_banner", "-nostats", "-loglevel", "error"]
    for segment in segments:
        if segment["duration"] > segment["seg_len"]:
            args += ["-ss", "%.2f" % rng.uniform(0, segment["duration"] - segment["seg_len"])]
        args += ["-t", "%.2f" % segment["seg_len"], "-i", segment["path"]]
    chains = ["[%d:a]volume=%.2fdB,aformat=sample_fmts=fltp:sample_rates=%d:channel_layouts=stereo[a%d]"
              % (i, s["gain_db"], SAMPLE_RATE, i) for i, s in enumerate(segments)]
    current = "[a0]"
    for i in range(1, len(segments)):
        chains.append("%s[a%d]acrossfade=d=%s:c1=tri:c2=tri[x%d]" % (current, i, CROSSFADE, i))
        current = "[x%d]" % i
    chains.append("%satrim=0:%d,asetpts=N/SR/TB,afade=t=in:st=0:d=%s,afade=t=out:st=%s:d=%s,"
                  "alimiter=limit=0.891[out]"
                  % (current, TARGET_SECONDS, FADE_IN, TARGET_SECONDS - FADE_OUT, FADE_OUT))
    args += ["-filter_complex", ";".join(chains), "-map", "[out]", "-c:a", "libmp3lame",
             "-b:a", BITRATE, "-ar", str(SAMPLE_RATE), out_path]
    result = run(args)
    if result.returncode != 0:
        raise RuntimeError("ffmpeg failed for %s:\n%s" % (out_path, result.stderr[-2000:]))


def main():
    parser = argparse.ArgumentParser(description="Build 20-minute background-music mixes")
    parser.add_argument("--source-dir", required=True, help="folder with the source tracks")
    parser.add_argument("--channel", help="channel key - used for the default file prefix")
    parser.add_argument("--output-dir", default=os.path.join(cfg.MPT_DIR, "resource", "songs"),
                        help="default: the engine's resource/songs folder")
    parser.add_argument("--prefix", help="output name prefix (default: <CHANNEL>-MIX)")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()

    if not (os.path.isfile(cfg.FFMPEG_BINARY) or shutil.which(cfg.FFMPEG_BINARY)):
        sys.exit("ffmpeg not found: %s (set FFMPEG_BINARY in pipeline/pipeline_config.py)" % cfg.FFMPEG_BINARY)
    names = sorted(n for n in os.listdir(args.source_dir) if n.lower().endswith(AUDIO_EXTENSIONS))
    if not names:
        sys.exit("no audio tracks in " + args.source_dir)
    prefix = args.prefix or ("%s-MIX" % args.channel.upper() if args.channel else "MIX")

    print("%d source tracks\n" % len(names))
    tracks = []
    for name in names:
        path = os.path.join(args.source_dir, name)
        duration = probe_duration(path)
        stem = os.path.splitext(name)[0]
        tracks.append({"name": name, "path": path, "family": family_of(stem), "label": label_of(stem),
                       "duration": duration, "seg_len": min(duration, MAX_SEGMENT),
                       "gain_db": measure_gain_db(path, duration)})
        print("  %-46s %6.2f min  gain %+.1f dB" % (name, duration / 60, tracks[-1]["gain_db"]))

    os.makedirs(args.output_dir, exist_ok=True)
    rng = random.Random(args.seed)
    manifest = []
    print("\nrendering %d mixes of %d min into %s\n" % (len(tracks), TARGET_SECONDS // 60, args.output_dir))
    for index, opener in enumerate(tracks, start=1):
        segments = build_segments(opener, [t for t in tracks if t is not opener], rng)
        out_name = "%s-%02d_%s.mp3" % (prefix, index, opener["label"])
        out_path = os.path.join(args.output_dir, out_name)
        render_mix(segments, out_path, rng)
        manifest.append({"mix": out_name, "opens_with": opener["name"], "order": [s["name"] for s in segments]})
        print("  [%02d/%d] %s  (%.1f MB, %d tracks)" % (index, len(tracks), out_name,
                                                     os.path.getsize(out_path) / 1048576, len(segments)))

    manifest_path = os.path.join(args.output_dir, "_%s-manifest.json" % prefix)
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, ensure_ascii=False)
    print("\nmanifest: " + manifest_path)
    print("\nPaste into the channel's profile.py (and set \"bgm_type\": \"custom\" in settings.json):\n")
    print("BGM_POOL = [")
    for i in range(0, len(manifest), 2):
        print("    %s," % ", ".join('"%s"' % m["mix"] for m in manifest[i:i + 2]))
    print("]")


if __name__ == "__main__":
    main()

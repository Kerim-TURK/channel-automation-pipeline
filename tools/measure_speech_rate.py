"""Measure how fast the channel's voice ACTUALLY speaks, from finished videos.

    python tools/measure_speech_rate.py --channel my_channel
    python tools/measure_speech_rate.py --channel my_channel --minutes 15 --last 5

Two profile values depend on it:
  WORDS_PER_MINUTE  - how many words of narration each picture covers (a
                      picture every 10 s at 150 wpm = 25 words). If it is
                      wrong, pictures drift out of step with the story.
  TARGET_WORDS      - how long the video comes out.
Both were hand-kept constants on the original channels and drifted out of
sync twice (a voice change, then SSML pauses). Measure after the first two or
three videos, and again whenever you change the voice, its speed or the pause
settings. Pauses count: the rate measured here includes them, which is what
both uses need.

Reads each video folder's render_info.json (word count written by step 3),
falling back to the script copy in the folder; the talking time is the video
length minus the silent reveal at the start and the fade-out at the end.
"""

import glob
import os
import statistics

import _bootstrap  # noqa: F401
from core import docx_io, mpt
from core.channel import base_parser, resolve_channel
from core.textcheck import strip_ssml, word_count
from core.util import load_json, setup_console

END_PAD_SECONDS = 1.5


def finished_video(folder):
    videos = sorted(glob.glob(os.path.join(folder, "*.mp4")))
    finished = [v for v in videos if " - raw" not in os.path.basename(v)]
    return (finished or videos or [None])[0]


def folders_newest_first(channel):
    found = []
    for root in (channel.paths.videos, channel.paths.uploaded):
        if os.path.isdir(root):
            found += [os.path.join(root, n) for n in os.listdir(root)
                      if n.isdigit() and os.path.isdir(os.path.join(root, n))]
    return sorted(found, key=lambda p: int(os.path.basename(p)), reverse=True)


def measure(folder, lead_seconds):
    video = finished_video(folder)
    if not video:
        return None
    words = (load_json(os.path.join(folder, "render_info.json"), {}) or {}).get("words")
    if not words:
        script = docx_io.find_script_doc(folder)
        if not script:
            return None
        words = word_count(strip_ssml(docx_io.read_narration(script)[1]))
    duration = mpt.probe_media(video)[0]
    if not duration or not words:
        return None
    talking = max(duration - lead_seconds - END_PAD_SECONDS, 1.0)
    return {"folder": os.path.basename(folder), "words": words, "minutes": duration / 60.0,
            "wpm": words / (talking / 60.0)}


def main():
    setup_console()
    parser = base_parser("Measure the real narration speed")
    parser.add_argument("--last", type=int, default=10, help="how many recent videos (default 10)")
    parser.add_argument("--minutes", type=float, help="target video length, for a TARGET_WORDS suggestion")
    args = parser.parse_args()
    channel = resolve_channel(args.channel)
    profile = channel.profile
    lead = float(channel.preset().get("intro_reveal_seconds") or 0)

    rows = []
    for folder in folders_newest_first(channel):
        row = measure(folder, lead)
        if row:
            rows.append(row)
        if len(rows) >= args.last:
            break
    if not rows:
        raise SystemExit("No finished video folders with a script found yet - render one first.")

    for row in rows:
        print(f"  folder {row['folder']:>4}: {row['words']:>5} words  {row['minutes']:5.1f} min  -> {row['wpm']:.0f} wpm")
    wpm = statistics.median(r["wpm"] for r in rows)
    low, high = profile.TARGET_WORDS
    print(f"\nMeasured: {wpm:.0f} words per minute (median of {len(rows)})")
    print(f"Profile : WORDS_PER_MINUTE = {profile.WORDS_PER_MINUTE}")
    print(f"          TARGET_WORDS = ({low}, {high}) -> {low / wpm:.1f} to {high / wpm:.1f} minutes at the measured speed")
    print("\nSuggested:")
    print(f"  WORDS_PER_MINUTE = {round(wpm)}")
    if args.minutes:
        target = args.minutes * wpm
        print(f"  TARGET_WORDS = ({int(round(target * 0.96, -1))}, {int(round(target * 1.04, -1))})"
              f"   # ~{args.minutes:g} minutes")


if __name__ == "__main__":
    main()

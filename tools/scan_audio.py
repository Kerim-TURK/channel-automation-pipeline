"""Retro scan: check the audio of EVERY video a channel has produced - waiting
for upload AND already archived in "Uploaded to YouTube".

    python tools/scan_audio.py --channel my_channel
    python tools/scan_audio.py --channel my_channel --dry-run     (report only)

Step 4 already checks each video right before upload. This tool is for the
day you learn about a new failure mode (or change the engine) and want to
know what is ALREADY out there. It decodes the audio stream only (-vn), so a
15-minute video takes seconds, not minutes.

Broken videos move to videos/audio_broken (nothing is deleted). At the end
you get two lists:
  1. never uploaded - quarantined, nothing else to do;
  2. LIVE ON YOUTUBE - the URLs you should take down or replace by hand.
"""

import glob
import json
import os

import _bootstrap  # noqa: F401
import pipeline_config as cfg
from core import audio_check
from core.channel import base_parser, resolve_channel
from core.util import load_json, save_json, setup_console


def find_video(folder):
    videos = sorted(glob.glob(os.path.join(folder, "*.mp4")))
    finished = [v for v in videos if " - raw" not in os.path.basename(v)]
    return (finished or videos or [None])[0]


def video_folders(channel):
    """Numbered folders in videos/ and in the uploaded archive."""
    found = []
    for root in (channel.paths.videos, channel.paths.uploaded):
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root), key=lambda n: (not n.isdigit(), int(n) if n.isdigit() else 0, n)):
            path = os.path.join(root, name)
            if os.path.isdir(path) and name[:1].isdigit():
                found.append(path)
    return found


def main():
    setup_console()
    parser = base_parser("Check the audio of every produced video")
    parser.add_argument("--dry-run", action="store_true", help="report only, move nothing")
    args = parser.parse_args()
    channel = resolve_channel(args.channel)

    results, checked = [], 0
    for folder in video_folders(channel):
        video = find_video(folder)
        if not video:
            continue
        checked += 1
        label = os.path.relpath(folder, channel.paths.videos)
        print(f"  [{label}] {os.path.basename(video)} ... ", end="", flush=True)
        result = audio_check.check_video_audio(video, cfg.FFMPEG_BINARY)
        if not result.broken:
            print("OK")
            continue
        print(f"BROKEN -> {result.reason}")
        uploaded = load_json(os.path.join(folder, "uploaded.json"), None)
        destination = None
        if not args.dry_run:
            destination = audio_check.quarantine(folder, channel.paths.audio_broken, result.reason)
            print(f"    -> quarantined: {destination}")
        results.append({"folder": label, "quarantined_to": destination, "reason": result.reason,
                        "uploaded": uploaded})

    print("\n" + "=" * 70)
    print(f"Checked: {checked}   Broken: {len(results)}")
    if not results:
        return
    offline = [r for r in results if not r["uploaded"]]
    live = [r for r in results if r["uploaded"]]
    if offline:
        print(f"\nNever uploaded ({len(offline)}):")
        for r in offline:
            print(f"  {r['folder']}  ({r['reason']})")
    if live:
        print(f"\nLIVE ON YOUTUBE - take down or replace by hand ({len(live)}):")
        for r in live:
            print(f"  {r['uploaded'].get('title', '?')}\n      {r['uploaded'].get('url', '?')}\n      {r['reason']}")
    report = os.path.join(channel.paths.state, "broken_audio_report.json")
    save_json(report, results)
    print(f"\nFull report: {report}")


if __name__ == "__main__":
    main()

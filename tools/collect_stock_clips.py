"""Gather every stock clip the engine used for this channel into one folder,
named by the search term that pulled it - for reviewing by hand.

    python tools/collect_stock_clips.py --channel my_channel
    python tools/collect_stock_clips.py --channel my_channel --target "D:/review"

WHY: the engine's clip cache (storage/cache_videos) is shared by every
channel, can grow to tens of gigabytes, and its file names are content
hashes - useless for browsing. This walks the channel's own renders (the task
ids step 3 writes into each video folder's render_info.json; with --voice,
every render that used that voice), and links each clip under
"<search-term>__<asset id>.mp4". Sorted by name, the folder groups clips by
keyword, which is how you judge whether a term earns its place.

THE PATH TO LIBRARY MODE: delete what you do not like here, keep the rest,
and point the profile's LOCAL_LIBRARY at the folder (video_source "local").
The channel then only ever shows footage you approved.

Hard links, not copies: no extra disk space on the same drive, and deleting
a link never touches the cache. Re-runnable: existing links are left alone.
"""

import csv
import glob
import json
import os
import re
import shutil

import _bootstrap  # noqa: F401
import pipeline_config as cfg
from core.channel import base_parser, resolve_channel
from core.util import load_json, setup_console

STORAGE = os.path.join(cfg.MPT_DIR, "storage")


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "unknown").lower()).strip("-") or "unknown"


def channel_task_ids(channel):
    ids = set()
    for root in (channel.paths.videos, channel.paths.uploaded):
        for info in glob.glob(os.path.join(root, "*", "render_info.json")):
            task_id = (load_json(info, {}) or {}).get("task_id")
            if task_id:
                ids.add(task_id)
    return ids


def collect(task_ids, voice):
    clips, tasks = {}, 0
    for task_dir in glob.glob(os.path.join(STORAGE, "tasks", "*")):
        if task_ids is not None and os.path.basename(task_dir) not in task_ids:
            continue
        try:
            with open(os.path.join(task_dir, "script.json"), "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if voice and (data.get("params") or {}).get("voice_name") != voice:
            continue
        tasks += 1
        for source in data.get("material_sources") or []:
            local = source.get("local_file")
            if local and local not in clips:
                clips[local] = source
    return tasks, clips


def main():
    setup_console()
    parser = base_parser("Collect the stock clips a channel has used, for review")
    parser.add_argument("--target", help="output folder (default: <work folder>/clip_review)")
    parser.add_argument("--voice", help="instead of render_info.json task ids: every render with this voice_name")
    args = parser.parse_args()
    channel = resolve_channel(args.channel)
    target = args.target or os.path.join(channel.paths.work, "clip_review")

    task_ids = None if args.voice else channel_task_ids(channel)
    if task_ids is not None and not task_ids:
        raise SystemExit("No render_info.json with a task id in this channel's video folders yet.\n"
                         "Older renders: use --voice \"<the voice_name from settings.json>\".")
    tasks, clips = collect(task_ids, args.voice)
    os.makedirs(target, exist_ok=True)
    cache = os.path.join(STORAGE, "cache_videos")
    linked = existing = missing = 0
    rows, used_names = [], set()
    for local, meta in sorted(clips.items(), key=lambda kv: (kv[1].get("search_term") or "", kv[0])):
        source = os.path.join(cache, local)
        if not os.path.exists(source):
            missing += 1
            continue
        asset = meta.get("asset_id") or os.path.splitext(local)[0][-8:]
        name = f"{slug(meta.get('search_term'))}__{asset}.mp4"
        if name in used_names:
            name = f"{slug(meta.get('search_term'))}__{asset}_{os.path.splitext(local)[0][-6:]}.mp4"
        used_names.add(name)
        destination = os.path.join(target, name)
        if os.path.exists(destination):
            existing += 1
        else:
            try:
                os.link(source, destination)
            except OSError:
                shutil.copy2(source, destination)  # different drive: a real copy
            linked += 1
        rows.append({"file": name, "term": meta.get("search_term", ""), "provider": meta.get("provider", ""),
                     "seconds": meta.get("duration", ""), "source_page": meta.get("source_page", ""),
                     "cache_file": local})

    with open(os.path.join(target, "_index.csv"), "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["file", "term", "provider", "seconds", "source_page", "cache_file"])
        writer.writeheader()
        writer.writerows(rows)
    terms = {}
    for row in rows:
        terms[row["term"]] = terms.get(row["term"], 0) + 1
    print(f"Renders scanned        : {tasks}")
    print(f"New clips linked       : {linked}")
    print(f"Already there          : {existing}")
    print(f"Gone from the cache    : {missing}")
    print(f"Clips in the folder    : {len(rows)} ({len(terms)} different terms)")
    print(f"Folder                 : {target}")
    print("\nTerms that brought the most clips:")
    for term, count in sorted(terms.items(), key=lambda kv: -kv[1])[:15]:
        print(f"  {count:3d}  {term}")


if __name__ == "__main__":
    main()

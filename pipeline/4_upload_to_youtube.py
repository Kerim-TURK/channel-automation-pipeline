"""Step 4 - UPLOAD: publish finished videos as PRIVATE + SCHEDULED.

    python 4_upload_to_youtube.py
    python 4_upload_to_youtube.py --channel my_channel --count 2
    python 4_upload_to_youtube.py --folder 7        (just videos/7)

Per video folder:
  1. audio check - a video whose sound dies before the end is moved to
     videos/audio_broken and NEVER uploaded
  2. title + description from the THUMBNAIL INFO doc (AI fallback if missing)
  3. publish slot computed from the channel's real latest video on YouTube
  4. upload (private + publishAt; YouTube flips it public on time)
  5. thumbnail - AFTER the upload, so a thumbnail problem can never cost the upload
  6. playlist, series links, uploaded.json, topic-registry link, archive move
The first run opens a browser for Google consent (once per channel).
"""

import glob
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pipeline_config as cfg
from core import ai, audio_check, docx_io, prompts, thumbnails, titles, youtube as yt
from core.channel import base_parser, resolve_channel
from core.topic_guard import build_guard
from core.util import ask_count_or_all, banner, load_json, move_unique, save_json, setup_console
from googleapiclient.errors import HttpError


def find_video(folder):
    videos = sorted(glob.glob(os.path.join(folder, "*.mp4")))
    if len(videos) == 1:
        return videos[0]
    finished = [v for v in videos if " - raw" not in os.path.basename(v)]
    return finished[0] if len(finished) == 1 else None


def pending_folders(channel):
    root = channel.paths.videos
    if not os.path.isdir(root):
        return []
    folders = sorted((int(n), os.path.join(root, n)) for n in os.listdir(root)
                     if n.isdigit() and os.path.isdir(os.path.join(root, n)))
    return [f for _, f in folders
            if not os.path.exists(os.path.join(f, "uploaded.json")) and find_video(f)]


def series_links(channel, series):
    registry = load_json(channel.paths.series_registry, {})
    siblings = (registry.get(series) or [])[-3:]
    if not siblings:
        return ""
    lines = "\n".join(f"- {s['title']}: {s['url']}" for s in reversed(siblings))
    return f"\n\nMore from the \"{series}\" series:\n{lines}"


def record_series(channel, series, video_id, title, url):
    registry = load_json(channel.paths.series_registry, {})
    registry.setdefault(series, []).append({"video_id": video_id, "title": title, "url": url,
                                            "uploaded_at": datetime.now(timezone.utc).isoformat()})
    save_json(channel.paths.series_registry, registry)


def process_folder(channel, youtube, folder, playlist_id, guard):
    profile = channel.profile
    name = os.path.basename(folder)
    video = find_video(folder)
    if not video:
        print(f"[{name}] skipped - no single finished .mp4")
        return "skipped"
    print(f"\n[{name}] {os.path.basename(video)}")

    check = audio_check.check_video_audio(video, cfg.FFMPEG_BINARY)
    if check.broken:
        destination = audio_check.quarantine(folder, channel.paths.audio_broken, check.reason)
        print(f"[{name}] AUDIO BROKEN: {check.reason}\n[{name}] moved to {destination} - NOT uploaded")
        return "audio_broken"

    title = description = design = series = None
    info_doc = docx_io.find_info_doc(folder)
    if info_doc:
        sections = docx_io.parse_sections(info_doc)
        title = sections.get("Chosen Video Title") or None
        description = sections.get("YouTube Description (ready to paste)") or None
        design = docx_io.parse_design(sections)
        series = (sections.get("Series") or "").strip() or None
    script_doc = docx_io.find_script_doc(folder)
    if not title or not description:
        if not script_doc:
            print(f"[{name}] skipped - no THUMBNAIL INFO and no script to build a title from")
            return "skipped"
        heading, body = docx_io.read_narration(script_doc)
        title = title or heading or titles.generate_title(profile, body, cheap=True)
        if not description:
            print(f"[{name}] writing a description (fallback)...")
            description = ai.clean_fences(ai.call_cheap(prompts.description_prompt(profile, title, body),
                                                        500, "DESCRIPTION")).strip().strip('"')
            if profile.DESCRIPTION_FOOTER:
                description += "\n\n" + profile.DESCRIPTION_FOOTER.strip()
    if series:
        description += series_links(channel, series)
    print(f"[{name}] Title: {title}")

    publish_at, local = yt.next_publish_slot(youtube, profile)
    print(f"[{name}] Scheduled for {local}")
    video_id = yt.upload(youtube, video, title, description, list(profile.BASE_TAGS), publish_at, profile)
    url = f"https://youtu.be/{video_id}"

    if design:
        try:
            thumb = thumbnails.make_thumbnail(channel, design, folder)
            if yt.set_thumbnail(youtube, video_id, thumb):
                print(f"[{name}] Thumbnail set.")
        except Exception as exc:
            print(f"[{name}] WARNING: thumbnail not made: {exc} (YouTube will pick a frame)")
    else:
        print(f"[{name}] WARNING: no Thumbnail Design section - make this thumbnail by hand.")

    if playlist_id:
        try:
            yt.add_to_playlist(youtube, playlist_id, video_id)
        except HttpError as exc:
            print(f"[{name}] WARNING: not added to the playlist: {exc}")

    with open(os.path.join(folder, "uploaded.json"), "w", encoding="utf-8") as handle:
        json.dump({"video_id": video_id, "url": url, "title": title, "publish_at": publish_at,
                   "uploaded_at": datetime.now(timezone.utc).isoformat()}, handle, ensure_ascii=False, indent=2)
    if script_doc:
        guard.link_output(os.path.basename(script_doc), video_folder=name, youtube_url=url)
    if series:
        record_series(channel, series, video_id, title, url)
    archived = move_unique(folder, channel.paths.uploaded)
    print(f"[{name}] Uploaded -> {url}\n[{name}] archived to {archived}")
    return "uploaded"


def main():
    setup_console()
    parser = base_parser("Step 4: upload finished videos to YouTube (private + scheduled)")
    parser.add_argument("--count", help="how many videos ('all' = every ready folder)")
    parser.add_argument("--folder", help="upload only this numbered folder under videos/")
    args = parser.parse_args()

    channel = resolve_channel(args.channel)
    channel.ensure_folders()
    ai.set_usage_log(channel.paths.usage_log)
    banner(f"{channel.name.upper()} - STEP 4: UPLOAD")

    if args.folder:
        folder = os.path.join(channel.paths.videos, args.folder)
        if not os.path.isdir(folder) or os.path.exists(os.path.join(folder, "uploaded.json")):
            raise SystemExit(f"Not an upload-ready folder: {folder}")
        pending = [folder]
    else:
        pending = pending_folders(channel)
        if not pending:
            print("Nothing to upload.")
            return
        print(f"Ready: {[os.path.basename(f) for f in pending]}")
        if args.count:
            limit = len(pending) if args.count == "all" else min(int(args.count), len(pending))
        else:
            limit = ask_count_or_all(f"How many to upload? (Enter = all {len(pending)}): ", len(pending))
        pending = pending[:limit]

    youtube = yt.get_service(channel.paths.client_secret, channel.paths.token)
    print(f"This login uploads to: \"{yt.channel_title(youtube) or 'NO CHANNEL FOUND'}\"")
    playlist_id = yt.find_or_create_playlist(youtube, channel.profile.PLAYLIST_TITLE,
                                             channel.profile.PLAYLIST_DESCRIPTION, channel.profile.LANGUAGE)
    guard = build_guard(channel, verbose=False)

    uploaded = 0
    for folder in pending:
        try:
            if process_folder(channel, youtube, folder, playlist_id, guard) == "uploaded":
                uploaded += 1
        except HttpError as exc:
            if yt.is_quota_error(exc):
                print("\nDaily YouTube API quota reached - the rest can go tomorrow "
                      "(the quota resets at midnight Pacific time).")
                break
            print(f"[{os.path.basename(folder)}] YouTube API error: {exc}")
        except Exception as exc:
            print(f"[{os.path.basename(folder)}] error: {exc}")
    banner("DONE")
    print(f"Uploaded: {uploaded}")


if __name__ == "__main__":
    main()

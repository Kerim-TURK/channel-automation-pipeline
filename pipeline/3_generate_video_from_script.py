"""Step 3 - VIDEO: render every script in scripts/ into a numbered video folder.

    python 3_generate_video_from_script.py
    python 3_generate_video_from_script.py --channel my_channel --count 2 --shutdown

Per script:
  * one background track picked for the whole video (shared by every job)
  * pictures by the channel's visual mode (archive / pool / stock / library /
    slides - see core/visuals.py)
  * optional AI-generated opening stills (AI_INTRO): rendered as a separate
    short job and joined, because the opening is the moment that decides
    whether a viewer stays
  * final touch: colour grade, optional blur-to-sharp opening, optional film
    grain, fades, optional ringing-ears audio intro
  * the SSML-free script copy and the THUMBNAIL INFO doc move into the video
    folder, ready for step 4 (if the info doc is missing, it is rebuilt from
    the narration so the video can still be uploaded)
A script that fails moves to scripts/failed/ with a .error.txt beside it, so
the batch moves on instead of retrying the same broken file forever.
"""

import glob
import os
import re
import shutil
import sys
import tempfile
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pipeline_config as cfg
from core import ai, docx_io, mpt, prompts, slides, thumbinfo, visuals
from core.channel import base_parser, resolve_channel
from core.textcheck import split_text_for_intro, strip_ssml, word_count
from core.util import (ask_count_or_all, ask_yes_no, banner, move_unique, now_iso, remove_quietly, save_json,
                       setup_console, shutdown_computer)

NUMERIC_PREFIX = re.compile(r"^\d+ - ")


def pending_scripts(channel):
    return sorted(p for p in glob.glob(os.path.join(channel.paths.scripts, "*.docx"))
                  if not os.path.basename(p).startswith("~$"))


def slug_for(script_path):
    stem = os.path.splitext(os.path.basename(script_path))[0]
    return NUMERIC_PREFIX.sub("", stem).strip() or stem


def fail(channel, script_path, message):
    print(f"\nFAILED: {message}\n")
    destination = move_unique(script_path, channel.paths.scripts_failed)
    with open(destination + ".error.txt", "w", encoding="utf-8") as handle:
        handle.write(str(message))
    info = docx_io.info_path_for_script(channel.paths.thumbnail_info, script_path)
    if os.path.exists(info):
        move_unique(info, channel.paths.scripts_failed)
    print(f"    moved to {destination}")


def ai_intro_images(channel, context, folder):
    from openai import OpenAI
    from core.thumbnails import checked_quality
    intro = channel.profile.AI_INTRO
    client = OpenAI(api_key=cfg.OPENAI_API_KEY)
    count = int(intro.get("images", 3))
    paths = []
    for index in range(1, count + 1):
        prompt = prompts.AI_INTRO_IMAGE_TEMPLATE.format(
            style=intro.get("style", "Photorealistic, restrained lighting, the visual language of a serious documentary."),
            case_context=context, index=index, count=count)
        print(f"    AI intro still {index}/{count}...")
        result = client.images.generate(model=cfg.IMAGE_MODEL, prompt=prompt,
                                        size=intro.get("size", "1280x720"),
                                        quality=checked_quality(), output_format="jpeg", n=1)
        import base64
        path = os.path.join(folder, f"ai_intro_{index}.jpg")
        with open(path, "wb") as handle:
            handle.write(base64.b64decode(result.data[0].b64_json))
        paths.append(path)
    return paths


def render_with_engine(channel, preset, text, named, model, temp_folder):
    """Returns (video_paths, task_id)."""
    profile = channel.profile
    intro = profile.AI_INTRO or {}
    if intro.get("enabled") and word_count(strip_ssml(text)) >= int(intro.get("min_words", 400)):
        seconds = int(intro.get("images", 3)) * int(intro.get("seconds_per_image", 10))
        intro_text, rest_text = split_text_for_intro(text, seconds, profile.WORDS_PER_MINUTE)
        if intro_text:
            print(f"AI intro: the first ~{seconds}s use generated stills, the rest the normal visuals.")
            images = ai_intro_images(channel, " ".join(strip_ssml(text).split()[:60]), temp_folder)
            intro_args = mpt.build_cli_args(preset, intro_text, materials=images, is_opening=True,
                                            clip_duration=int(intro.get("seconds_per_image", 10)))
            intro_videos, _ = mpt.run_job(intro_args, "AI INTRO", channel.paths.mpt_logs)
            terms, materials = visuals.materials_for(channel, preset, rest_text, model, named)
            main_args = mpt.build_cli_args(preset, rest_text, terms, materials, is_opening=False)
            main_videos, task_id = mpt.run_job(main_args, "MAIN (after intro)", channel.paths.mpt_logs)
            joined = os.path.join(os.path.dirname(main_videos[0]), "combined-with-intro.mp4")
            mpt.concat_two(intro_videos[0], main_videos[0], joined)
            remove_quietly(intro_videos[0], "intro part")
            remove_quietly(main_videos[0], "main part")
            return [joined], task_id
    terms, materials = visuals.materials_for(channel, preset, text, model, named)
    args = mpt.build_cli_args(preset, text, terms, materials, is_opening=True)
    return mpt.run_job(args, "MAIN", channel.paths.mpt_logs)


def process_script(channel, base_preset, script_path, model):
    profile = channel.profile
    slug = slug_for(script_path)
    print(f"\nScript: {os.path.basename(script_path)}")
    info_source = docx_io.info_path_for_script(channel.paths.thumbnail_info, script_path)
    named = docx_io.named_objects_from(docx_io.parse_sections(info_source)) if os.path.exists(info_source) else []
    slide_folder = None
    temp_folder = tempfile.mkdtemp(prefix="pipeline_")
    try:
        _, text = docx_io.read_narration(script_path)
        if not text.strip():
            raise RuntimeError("the script is empty")
        print(f"Script length: {len(text):,} characters")
        preset = visuals.pick_bgm(profile, base_preset)

        if visuals.mode_for(channel, preset) == "slides":
            # Named after the script, not random, so a retry finds (and does not
            # pay again for) whatever the failed attempt already generated.
            slide_folder = os.path.join(channel.paths.slide_cache, slug)
            video = slides.render(channel, preset, text, slide_folder, model)
            staged = os.path.join(temp_folder, f"slides-{uuid.uuid4().hex[:8]}.mp4")
            shutil.move(video, staged)
            videos, task_id = [staged], "slides"
        else:
            videos, task_id = render_with_engine(channel, preset, text, named, model, temp_folder)

        folder = mpt.next_numbered_folder(channel.paths.videos, channel.paths.uploaded)
        raw = mpt.move_into_folder(videos, folder, slug)
        print("\nFinal touch...")
        finals = mpt.polish_all(raw, slug, profile.FINAL_TOUCH or {})
        # Which engine task made this folder: its storage/tasks/<id> holds the
        # raw narration audio (first thing to check if sound ever cuts out)
        # and the list of stock clips used (tools/collect_stock_clips.py).
        save_json(os.path.join(folder, "render_info.json"), {
            "task_id": task_id, "script": os.path.basename(script_path),
            "visual_mode": visuals.mode_for(channel, preset), "bgm_file": preset.get("bgm_file") or None,
            "words": word_count(strip_ssml(text)), "rendered_at": now_iso()})

        done_script = move_unique(script_path, channel.paths.scripts_done)
        docx_io.save_clean_copy(done_script, folder)
        if os.path.exists(info_source):
            shutil.move(info_source, os.path.join(folder, f"{slug}{docx_io.INFO_SUFFIX}"))
        else:
            # No companion doc (hand-made script, or an older one). Build it from
            # the narration so the video can still be uploaded with a title,
            # description and thumbnail.
            try:
                print("    No THUMBNAIL INFO found - building one from the narration...")
                info = thumbinfo.generate(channel, strip_ssml(text), model, cheap=True)
                title, _ = docx_io.read_narration(done_script)
                docx_io.save_info(info, title or info["title_alternatives"][0],
                                  os.path.join(folder, f"{slug}{docx_io.INFO_SUFFIX}"),
                                  thumbinfo.build_full_description(profile, info))
            except Exception as exc:
                print(f"    WARNING: THUMBNAIL INFO could not be built: {exc}")
        if slide_folder:
            remove_quietly(slide_folder, "slide cache")  # only after success
        print("\n" + "=" * 70)
        print(f"DONE  task {task_id}")
        for path in finals:
            print(f"    -> {path}")
        print(f"Folder: {folder}")
        return True
    except KeyboardInterrupt:
        raise
    except Exception as exc:
        fail(channel, script_path, exc)
        return False
    finally:
        remove_quietly(temp_folder, "temp folder")


def main():
    setup_console()
    parser = base_parser("Step 3: scripts -> rendered videos")
    parser.add_argument("--count", help="how many videos ('all' = every script)")
    parser.add_argument("--model", help="model for the fallback THUMBNAIL INFO only (default: cheap model)")
    parser.add_argument("--shutdown", action="store_true", help="shut the computer down when finished")
    parser.add_argument("--no-shutdown", action="store_true", help="never ask about shutting down")
    args = parser.parse_args()

    channel = resolve_channel(args.channel)
    channel.ensure_folders()
    ai.set_usage_log(channel.paths.usage_log)
    banner(f"{channel.name.upper()} - STEP 3: SCRIPT -> VIDEO")
    preset = channel.preset()
    if not os.path.isfile(cfg.CLI_PATH) and visuals.mode_for(channel, preset) != "slides":
        raise SystemExit(f"Engine not found: {cfg.CLI_PATH} - check MPT_DIR in pipeline_config.py")

    available = len(pending_scripts(channel))
    if not available:
        print(f"\nNo scripts waiting in {channel.paths.scripts}.")
        return
    print(f"Scripts waiting: {available} | visual mode: {visuals.mode_for(channel, preset)}")
    if args.count:
        limit = available if args.count == "all" else min(int(args.count), available)
    else:
        limit = ask_count_or_all(f"\nHow many videos? (Enter = all {available}): ", available)
    if args.shutdown:
        shutdown = True
    elif args.no_shutdown or not sys.stdin.isatty():
        shutdown = False
    else:
        shutdown = ask_yes_no("Shut the computer down when finished? (y/N): ")
    model = ai.model_by_key(args.model) if args.model else None

    ok = failed = streak = 0
    while ok + failed < limit:
        queue = pending_scripts(channel)
        if not queue:
            break
        if process_script(channel, preset, queue[0], model):
            ok += 1
            streak = 0
        else:
            failed += 1
            streak += 1
            if streak >= cfg.CONSECUTIVE_FAILURE_LIMIT_RENDER:
                print(f"\n{streak} failures in a row - usually settings, keys or the engine install. Stopping.")
                break

    banner("DONE")
    print(f"Videos: {ok}   Failed: {failed}")
    if failed:
        print(f"Failed scripts and their error notes: {channel.paths.scripts_failed}")
    if shutdown:
        shutdown_computer()
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()

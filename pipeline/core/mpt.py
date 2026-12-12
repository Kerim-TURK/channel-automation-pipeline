"""Running MoneyPrinterTurbo (the engine) and polishing what it produces.

Lessons baked in:
  * Our OWN --task-id. The engine sometimes writes a complete, valid video and
    still exits non-zero (a clip's close() raising while the context stack
    unwinds). Two finished 12- and 14-minute videos were thrown away that way,
    and the two "failures" then tripped the consecutive-failure stop. With a
    known task id we look in storage/tasks/<id> and salvage a finished video
    whose length matches its own narration.
  * The FULL engine log goes to videos/_mpt_full_logs/<task_id>.log. Printing
    only the last few thousand characters meant the TTS provider's request id
    (logged at the very start) was never recoverable after an incident.
  * PYTHONIOENCODING=utf-8 for the engine process. cli.py prints its result
    JSON at the end; with a non-English script the Windows console codec
    cannot encode it and cli.py exited 1 AFTER producing a perfect video.
  * --intro-reveal-seconds only on the job that actually opens the video.
    Sending it to a job that starts mid-video (after an AI intro) inserts a
    silent pad in the middle; NOT sending it when there is no intro job
    meant narration started instantly on a video meant to open with a reveal.
"""

import glob
import json
import os
import re
import shutil
import subprocess
import uuid

import pipeline_config as cfg
from core.util import remove_quietly

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)")

TRANSITION_TO_CLI = {
    None: "none", "": "none", "None": "none", "Shuffle": "shuffle",
    "FadeIn": "fade-in", "FadeOut": "fade-out", "FadeInOut": "fade-in-out",
    "SlideIn": "slide-in", "SlideOut": "slide-out",
}

SALVAGE_MIN_BYTES = 1_000_000
SALVAGE_MIN_DURATION_RATIO = 0.95


# ============================================================
# probing
# ============================================================

def probe_media(path):
    """(duration_seconds or None, has_video, has_audio) from `ffmpeg -i` -
    the portable engine build ships no ffprobe."""
    try:
        result = subprocess.run([cfg.FFMPEG_BINARY, "-hide_banner", "-i", path],
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace")
    except Exception:
        return None, False, False
    report = (result.stderr or "") + (result.stdout or "")
    match = DURATION_RE.search(report)
    duration = None
    if match:
        duration = int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))
    has_video = re.search(r"Stream #\d+:\d+.*: Video:", report) is not None
    has_audio = re.search(r"Stream #\d+:\d+.*: Audio:", report) is not None
    return duration, has_video, has_audio


def probe_duration(path):
    duration = probe_media(path)[0]
    if duration is None:
        raise RuntimeError(f"could not read the duration of {path}")
    return duration


# ============================================================
# cli.py arguments
# ============================================================

def build_cli_args(preset, script_text, terms=None, materials=None, is_opening=True,
                   clip_duration=None):
    args = [cfg.MPT_PYTHON, cfg.CLI_PATH, "--video-script", script_text]

    def add(flag, value):
        args.extend([flag, str(value)])

    def add_bool(flag, value):
        args.append(flag if value else flag.replace("--", "--no-", 1))

    source = preset.get("video_source") or "pexels"
    if materials:
        add("--video-source", "local")
        add("--video-materials", ",".join(materials))
    else:
        add("--video-source", source)
        if terms:
            add("--video-terms", terms)
        add_bool("--match-materials-to-script", bool(preset.get("match_materials_to_script")))

    add("--video-aspect", preset.get("video_aspect", "16:9"))
    if preset.get("video_concat_mode"):
        add("--video-concat-mode", preset["video_concat_mode"])
    add("--video-transition-mode", TRANSITION_TO_CLI.get(preset.get("video_transition_mode"), "none"))
    duration = clip_duration or preset.get("video_clip_duration")
    if duration:
        add("--video-clip-duration", int(duration))
    if preset.get("video_count"):
        add("--video-count", int(preset["video_count"]))
    if preset.get("n_threads"):
        add("--n-threads", int(preset["n_threads"]))
    if is_opening and preset.get("intro_reveal_seconds"):
        add("--intro-reveal-seconds", preset["intro_reveal_seconds"])
    if is_opening and preset.get("opening_cut_seconds"):
        add("--opening-cut-seconds", preset["opening_cut_seconds"])
        for key, flag in (("opening_cut_sentences", "--opening-cut-sentences"),
                          ("opening_cut_min_words", "--opening-cut-min-words"),
                          ("opening_cut_min_seconds", "--opening-cut-min-seconds")):
            if preset.get(key):
                add(flag, preset[key])
    if preset.get("video_language"):
        add("--video-language", preset["video_language"])

    add("--voice-name", preset.get("voice_name", "en-US-JennyNeural"))
    if preset.get("voice_volume") is not None:
        add("--voice-volume", preset["voice_volume"])
    if preset.get("voice_rate") is not None:
        add("--voice-rate", preset["voice_rate"])

    add("--bgm-type", preset.get("bgm_type", "") or "none")
    if preset.get("bgm_type") == "custom" and preset.get("bgm_file"):
        add("--bgm-file", preset["bgm_file"])
    if preset.get("bgm_volume") is not None:
        add("--bgm-volume", preset["bgm_volume"])

    subtitles = bool(preset.get("subtitle_enabled", True))
    add_bool("--subtitle-enabled", subtitles)
    if subtitles:
        for key, flag in (("font_name", "--font-name"), ("text_fore_color", "--text-fore-color"),
                          ("stroke_color", "--stroke-color")):
            if preset.get(key):
                add(flag, preset[key])
        if preset.get("font_size"):
            add("--font-size", int(preset["font_size"]))
        if preset.get("stroke_width") is not None:
            add("--stroke-width", preset["stroke_width"])
        position = preset.get("subtitle_position")
        if position:
            add("--subtitle-position", position)
            if position == "custom" and preset.get("custom_position") is not None:
                add("--custom-position", preset["custom_position"])
        background = preset.get("text_background_color")
        if background is False:
            args.append("--no-subtitle-background-enabled")
        elif isinstance(background, str):
            add("--subtitle-background-color", background)
            add_bool("--rounded-subtitle-background", bool(preset.get("rounded_subtitle_background")))
    return args


# ============================================================
# running a job
# ============================================================

def task_dir(task_id):
    return os.path.join(cfg.MPT_DIR, "storage", "tasks", task_id)


def _error_tail(stdout, stderr):
    parts = []
    if stdout and stdout.strip():
        parts.append("----- stdout -----\n" + stdout.strip()[-3000:])
    if stderr and stderr.strip():
        parts.append("----- stderr -----\n" + stderr.strip()[-3000:])
    return "\n\n".join(parts) or "(cli.py produced no output)"


def salvage(task_id, label):
    """Finished final-*.mp4 files in a task folder that are complete: big
    enough, both streams present, and at least 95% of the task's own
    narration length (a render cut short by a crash falls well below that;
    one that only tripped during clean-up does not)."""
    folder = task_dir(task_id)
    candidates = sorted(glob.glob(os.path.join(folder, "final-*.mp4")))
    audio = os.path.join(folder, "audio.mp3")
    narration = probe_media(audio)[0] if os.path.exists(audio) else None
    kept = []
    for path in candidates:
        if os.path.getsize(path) < SALVAGE_MIN_BYTES:
            continue
        duration, has_video, has_audio = probe_media(path)
        if duration is None or not (has_video and has_audio):
            continue
        if narration and duration < narration * SALVAGE_MIN_DURATION_RATIO:
            print(f"    {label} salvage - {os.path.basename(path)} is {duration:.0f}s of "
                  f"{narration:.0f}s narration: cut short, not used")
            continue
        kept.append(path)
    return kept


def run_job(cli_args, label, log_folder):
    """Runs one cli.py job. Returns (video_paths, task_id). Raises on failure."""
    print(f"\n{label} - MoneyPrinterTurbo is rendering (this takes a while)...")
    task_id = str(uuid.uuid4())
    env = os.environ.copy()
    env["FFMPEG_BINARY"] = cfg.FFMPEG_BINARY
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(list(cli_args) + ["--task-id", task_id], cwd=cfg.MPT_DIR, env=env,
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    stdout = ANSI_RE.sub("", result.stdout or "")
    stderr = ANSI_RE.sub("", result.stderr or "")
    if stdout or stderr:
        os.makedirs(log_folder, exist_ok=True)
        with open(os.path.join(log_folder, f"{task_id}.log"), "w", encoding="utf-8") as handle:
            handle.write("=== STDOUT ===\n" + stdout + "\n\n=== STDERR ===\n" + stderr)
    if stderr:
        print(stderr[-3000:])

    if result.returncode != 0:
        print(f"{label} - engine exit code {result.returncode}; checking for a finished video...")
        kept = salvage(task_id, label)
        if not kept:
            raise RuntimeError(f"{label}: engine exit code {result.returncode}\n" + _error_tail(stdout, stderr))
        print(f"{label} - the engine reported an error but the video is complete; using it.")
        return kept, task_id

    lines = [line for line in stdout.strip().splitlines() if line.strip()]
    if not lines:
        raise RuntimeError(f"{label}: cli.py produced no output")
    try:
        output = json.loads(lines[-1])
    except ValueError:
        raise RuntimeError(f"{label}: cli.py output was not JSON:\n{stdout[-1500:]}")
    videos = (output.get("result") or {}).get("videos") or []
    if not videos:
        raise RuntimeError(f"{label}: finished without a video:\n" + json.dumps(output, ensure_ascii=False)[:1500])
    return videos, output.get("task_id") or task_id


def concat_two(first, second, output):
    """Re-encoding concat - the two parts come from separate jobs and are not
    guaranteed identical codec parameters."""
    args = [cfg.FFMPEG_BINARY, "-y", "-i", first, "-i", second, "-filter_complex",
            "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[vout][aout]",
            "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", output]
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0 or not os.path.exists(output):
        raise RuntimeError("could not join the two video parts:\n" + (result.stderr or "")[-1500:])
    return output


# ============================================================
# output folders
# ============================================================

def next_numbered_folder(videos_root, uploaded_root):
    """Next free number, scanning BOTH the active folder and the uploaded
    archive. Step 4 moves "<n>" into the archive under the same number; scanning
    only the active folder reused freed numbers and collided with uploaded ones."""
    numbers = [0]
    for root in (videos_root, uploaded_root):
        if os.path.isdir(root):
            numbers += [int(n) for n in os.listdir(root)
                        if n.isdigit() and os.path.isdir(os.path.join(root, n))]
    folder = os.path.join(videos_root, str(max(numbers) + 1))
    os.makedirs(folder, exist_ok=True)
    return folder


# ============================================================
# final touch - grade, grain, blur-to-sharp opening, fades, optional ring
# ============================================================

def final_touch_filters(duration, options):
    grade = options.get("grade", "eq=saturation=1.15")
    fade_in = float(options.get("fade_in", 1.5))
    fade_out = float(options.get("fade_out", 4.0))
    grain = int(options.get("grain", 0) or 0)
    blur = float(options.get("blur_in_seconds", 0) or 0)
    sigma = float(options.get("blur_sigma", 30))
    chain = [grade] if grade else ["null"]
    if grain:
        # allf=t makes the grain move frame to frame; static grain reads as a dirty lens.
        chain.append(f"noise=alls={grain}:allf=t")
    fade_out_start = max(duration - fade_out, 0)
    fades = f"fade=t=in:st=0:d={fade_in},fade=t=out:st={fade_out_start:.3f}:d={fade_out}"
    if blur <= 0 or duration <= blur + 1:
        return f"[0:v]{','.join(chain)},{fades}[vout]"
    # Blur-to-sharp opening. Two approaches failed first: (1) a sendcmd ramp on
    # gblur - its instants only fire when a frame timestamp lands exactly on
    # them, so at 30 fps the ramp never ran and the WHOLE video stayed blurred;
    # (2) blending the full length - correct, but 28 minutes for a 15-minute
    # video. This version blends a sharp and a blurred copy on a time-based
    # weight (frame-independent) and gates both filters to the opening
    # seconds only: 28 min -> 3.2 min with bit-identical output.
    weight = f"max(0, 1 - T/{blur})"
    gate = f"enable='lt(t,{blur})'"
    return (f"[0:v]{','.join(chain)},split=2[sharp][toblur];"
            f"[toblur]gblur=sigma={sigma}:{gate}[blurred];"
            f"[sharp][blurred]blend=all_expr='A*(1-({weight}))+B*({weight})':{gate},{fades}[vout]")


def ring_audio_filter(options):
    """Optional 'ringing ears' cold open: a high tone over a narration that
    starts muffled and surfaces out of it. The release is a crossfade between
    a low-passed and a clean copy on a SMOOTHSTEP weight - switching the
    low-pass off in one frame jumped 5 dB in 0.2 s and was heard immediately."""
    ring = options.get("ring") or {}
    if not ring.get("enabled"):
        return None, 0
    duck, recover = float(ring.get("duck_seconds", 1.8)), float(ring.get("recover_seconds", 2.2))
    gain, lowpass = float(ring.get("duck_gain", 0.34)), int(ring.get("lowpass_hz", 850))
    x = f"clip((t-{duck})/{recover},0,1)"
    w = f"({x}*{x}*(3-2*{x}))"
    graph = (f"[0:a]asplit=2[a_dry][a_wet];"
             f"[a_dry]volume='{w}':eval=frame[dry];"
             f"[a_wet]lowpass=f={lowpass},volume='(1-{w})*{gain}':eval=frame[wet];"
             f"[dry][wet]amix=inputs=2:duration=longest:normalize=0[voice];"
             f"[1:a]volume='{float(ring.get('gain', 0.42))}*exp(-t*{float(ring.get('decay', 0.95))})':eval=frame[ring];"
             f"[voice][ring]amix=inputs=2:duration=first:normalize=0[aout]")
    return graph, duck + recover + 3


def apply_final_touch(video_path, output_path, options):
    """Polished copy next to the raw render; returns its path or None. A
    failure here never fails the video - the raw render is kept instead."""
    try:
        duration = probe_duration(video_path)
        graph = final_touch_filters(duration, options)
        audio_graph, ring_len = ring_audio_filter(options)
        args = [cfg.FFMPEG_BINARY, "-y", "-i", video_path]
        if audio_graph:
            hz = int((options.get("ring") or {}).get("hz", 4200))
            args += ["-f", "lavfi", "-i", f"sine=frequency={hz}:duration={ring_len}"]
            graph = graph + ";" + audio_graph
        args += ["-filter_complex", graph, "-map", "[vout]"]
        args += (["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"] if audio_graph
                 else ["-map", "0:a", "-c:a", "copy"])
        args += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
        if options.get("grain"):
            # Grain is the worst possible input for a video codec. Measured on
            # a 6-minute render: strength 11 at crf 19 -> 4.4 GB; strength 4 at
            # crf 22 with -tune grain -> 387 MB. Keep grain at 4 or below.
            args += ["-crf", str(options.get("grain_crf", 22)), "-tune", "grain"]
        else:
            args += ["-crf", "19"]
        args += ["-movflags", "+faststart", output_path]
        result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0 or not os.path.exists(output_path):
            print("    WARNING: final touch failed:\n" + (result.stderr or "")[-800:])
            return None
        return output_path
    except Exception as exc:
        print(f"    WARNING: final touch failed: {exc}")
        return None


def move_into_folder(paths, folder, slug):
    moved = []
    for index, path in enumerate(paths, 1):
        if not os.path.exists(path):
            print(f"    WARNING: expected video not found: {path}")
            continue
        suffix = f" - raw ({index}).mp4" if len(paths) > 1 else " - raw.mp4"
        destination = os.path.join(folder, slug + suffix)
        shutil.move(path, destination)
        moved.append(destination)
    return moved


def polish_all(raw_paths, slug, options):
    finals = []
    for index, raw in enumerate(raw_paths, 1):
        name = f"{slug} ({index}).mp4" if len(raw_paths) > 1 else f"{slug}.mp4"
        polished = apply_final_touch(raw, os.path.join(os.path.dirname(raw), name), options)
        if polished:
            remove_quietly(raw, "raw render")
            finals.append(polished)
        else:
            finals.append(raw)
    return finals

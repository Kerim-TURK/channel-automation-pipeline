"""OPTIONAL "slides" mode: one generated still per narration beat, with the
picture changing inside the narrator's real pauses - assembled with ffmpeg,
without MoneyPrinterTurbo.

Turn on with SLIDES = {"enabled": True, ...} in the profile and an ElevenLabs
voice ("elevenlabs:<voice_id>:<name>") in settings.json. Needs numpy.

Order matters: the narration is rendered FIRST, because where the sentences
really end decides how many slides there are and what each shows. The
ElevenLabs with-timestamps endpoint returns when every character is spoken;
cuts land in the MIDDLE of a sentence pause (on the full stop clips the
word, on the next word the picture arrives late). Among pauses that leave a
sensible slide length, the LONGEST wins, not the nearest - measured, nearest
skipped a natural break at 18.2 s for one at 25.7 s. Extra silence is spliced
into the AUDIO at each cut (never by holding the picture, which would let the
narrator talk across the change).

Costs measured on gpt-image-2 at 1536x1024, quality low: ~$0.005 per slide,
~$0.14 per 5-minute episode. Work in progress is cached per script, so a run
that fails on slide 20 does not pay for slides 1-19 again on the retry - the
cache is deleted only after a SUCCESSFUL render. (The original version wiped
it in a finally block, i.e. also on failure, which silently defeated the
resume it was built for.)
"""

import base64
import collections
import hashlib
import io
import json
import os
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pipeline_config as cfg
from core import ai, prompts
from core.mpt import probe_duration
from core.textcheck import split_into_scenes, strip_ssml

DEFAULTS = {
    "seconds": 12, "min_seconds": 8.0, "max_seconds": 16.0, "extra_pause": 0.75,
    "look": ("Authentic-looking period photograph, 35mm film, fine grain, soft focus "
             "falloff at the edges, gentle vignette, plain documentary framing. No text, "
             "no captions, no watermark, no identifiable faces."),
    "grayscale": False, "zoom": 0.10, "supersample": 2,
    "images_per_minute": 5, "workers": 2, "retries": 6, "prompt_batch": 12,
    "intro_black_seconds": 3.0, "intro_gap_seconds": 2.0, "projector_intro": False,
    "whirr": None, "click": None, "whirr_volume": 0.85, "click_volume": 0.30,
    "bgm_volume": 0.18, "bgm_seek": 45, "stability": 0.5, "similarity": 0.75,
    "grain": 4, "crf": "22", "chars_per_second": 15.2,
}


def options(profile):
    merged = dict(DEFAULTS)
    merged.update(profile.SLIDES or {})
    return merged


def elevenlabs_config():
    """api_key and model_id from the engine's config.toml [elevenlabs] section -
    one place to change the key or switch between v3 and multilingual v2."""
    try:
        text = io.open(cfg.MPT_CONFIG_TOML, encoding="utf-8").read()
        block = re.search(r"\[elevenlabs\][^\[]*", text).group(0)
        key = re.search(r'api_key\s*=\s*"([^"]*)"', block).group(1).strip()
        model = re.search(r'model_id\s*=\s*"([^"]*)"', block)
        return key, (model.group(1).strip() if model else "") or "eleven_multilingual_v2"
    except Exception:
        return "", "eleven_multilingual_v2"


def narrate_with_timestamps(text, voice_id, out_path, opts):
    import requests
    key, model = elevenlabs_config()
    if not key:
        raise RuntimeError("ElevenLabs api_key is empty in the engine's config.toml")
    cache = out_path + "." + hashlib.sha1(text.encode("utf-8")).hexdigest()[:12] + ".json"
    if os.path.exists(out_path) and os.path.exists(cache):
        print("  Narration taken from cache (same text)")
        return out_path, json.load(io.open(cache, encoding="utf-8"))
    print(f"  Narration via ElevenLabs ({model})...")
    response = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps",
        headers={"xi-api-key": key, "content-type": "application/json"},
        json={"text": text, "model_id": model,
              "voice_settings": {"stability": opts["stability"],
                                 "similarity_boost": opts["similarity"]}},
        timeout=600)
    if response.status_code != 200:
        raise RuntimeError(f"ElevenLabs {response.status_code}: {response.text[:300]}")
    payload = response.json()
    with open(out_path, "wb") as handle:
        handle.write(base64.b64decode(payload["audio_base64"]))
    alignment = payload.get("alignment") or payload.get("normalized_alignment")
    if not alignment:
        raise RuntimeError("ElevenLabs returned no timestamps")
    json.dump(alignment, io.open(cache, "w", encoding="utf-8"))
    return out_path, alignment


def sentence_pauses(alignment):
    """(cut_time, pause_length, char_index) for every sentence end; the cut
    sits in the middle of the pause."""
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    text = "".join(chars)
    pauses = []
    for match in re.finditer(r"[.!?]", text):
        i = match.start()
        following = i + 1
        while following < len(text) and text[following].isspace():
            following += 1
        if following >= len(text):
            continue
        gap = max(starts[following] - ends[i], 0.0)
        pauses.append((ends[i] + gap / 2.0, gap, following))
    return pauses


def choose_boundaries(pauses, duration, opts):
    low, high, target = opts["min_seconds"], opts["max_seconds"], opts["seconds"]
    boundaries, previous = [], 0.0
    while True:
        band = [(gap, at, idx) for at, gap, idx in pauses
                if low <= at - previous <= high and duration - at >= low / 2]
        if band:
            gap, at, idx = max(band)
        else:
            beyond = [(abs(at - (previous + target)), at, gap, idx) for at, gap, idx in pauses
                      if at - previous >= low and duration - at >= low / 2]
            if not beyond:
                break
            _, at, gap, idx = min(beyond)
        boundaries.append((at, gap, idx))
        previous = at
    if boundaries and duration - boundaries[-1][0] < low:
        boundaries.pop()  # a stub at the end reads as a mistake, not a choice
    return boundaries


def slide_texts(alignment, boundaries):
    text = "".join(alignment["characters"])
    cuts = [0] + [idx for _, _, idx in boundaries] + [len(text)]
    return [text[cuts[i]:cuts[i + 1]].strip() for i in range(len(cuts) - 1)]


def widen_pauses(audio_path, boundaries, duration, out_path, extra):
    if not boundaries or extra <= 0:
        return audio_path, boundaries, duration
    import numpy as np
    raw = subprocess.run([cfg.FFMPEG_BINARY, "-v", "error", "-i", audio_path, "-ac", "1",
                          "-ar", "44100", "-f", "s16le", "-"], capture_output=True).stdout
    samples = np.frombuffer(raw, dtype=np.int16)
    silence = np.zeros(int(44100 * extra), dtype=np.int16)
    pieces, moved, previous = [], [], 0
    for index, (at, gap, idx) in enumerate(boundaries):
        cut = int(at * 44100)
        pieces += [samples[previous:cut], silence]
        previous = cut
        moved.append((at + extra * index + extra / 2.0, gap + extra, idx))
    pieces.append(samples[previous:])
    process = subprocess.Popen([cfg.FFMPEG_BINARY, "-y", "-loglevel", "error", "-f", "s16le",
                                "-ar", "44100", "-ac", "1", "-i", "pipe:0", out_path],
                               stdin=subprocess.PIPE)
    process.communicate(np.concatenate(pieces).tobytes())
    if process.returncode != 0:
        raise RuntimeError("could not write the widened narration")
    return out_path, moved, duration + extra * len(boundaries)


class _Pacer:
    """Starts a request only when the rolling per-minute rate allows it. A
    fixed sleep is wrong both ways: calls take variable time, so it either
    wastes minutes or overshoots the limit."""

    def __init__(self, per_minute):
        self._limit = max(1, per_minute)
        self._starts = collections.deque()
        self._lock = threading.Lock()

    def wait(self):
        while True:
            with self._lock:
                now = time.monotonic()
                while self._starts and now - self._starts[0] >= 60.0:
                    self._starts.popleft()
                if len(self._starts) < self._limit:
                    self._starts.append(now)
                    return
                delay = 60.0 - (now - self._starts[0]) + 0.1
            time.sleep(delay)


def slide_prompts(context, texts, opts, fallback_model=None):
    results = {}
    batch = int(opts["prompt_batch"])
    for start in range(0, len(texts), batch):
        chunk = texts[start:start + batch]
        numbered = "\n".join(f"{start + 1 + i}. {t}" for i, t in enumerate(chunk))
        prompt = prompts.SLIDE_PROMPTS_TEMPLATE.format(
            slide_seconds=opts["seconds"], case_context=context, numbered_scenes=numbered)
        for attempt in range(1, 4):
            if all((start + 1 + i) in results for i in range(len(chunk))):
                break
            try:
                parsed = json.loads(ai.clean_fences(ai.call_cheap(
                    prompt, 4000, f"slide prompts {start + 1}", fallback_model=fallback_model)))
            except Exception as exc:
                print(f"    slide prompts: unusable reply (attempt {attempt}/3): {exc}")
                continue
            for key, value in (parsed.items() if isinstance(parsed, dict) else []):
                try:
                    number = int(str(key).strip())
                except ValueError:
                    continue
                if start < number <= start + len(chunk) and len(str(value).strip()) >= 20:
                    results[number] = str(value).strip()
    out = []
    for number in range(1, len(texts) + 1):
        text = results.get(number) or "An empty room with a single chair by the wall, lit from one window"
        out.append(f"{text} {opts['look']}")
    return out


def generate_images(image_prompts, folder, opts):
    from openai import OpenAI
    from core.thumbnails import checked_quality
    if not cfg.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not set (needed for slide images)")
    os.makedirs(folder, exist_ok=True)
    client = OpenAI(api_key=cfg.OPENAI_API_KEY)
    pacer = _Pacer(int(opts["images_per_minute"]))
    paths, failures = [None] * len(image_prompts), []

    def render(index, prompt):
        path = os.path.join(folder, f"slide_{index + 1:03d}.jpg")
        if os.path.exists(path) and os.path.getsize(path) > 10_000:
            return index, path, None  # resumed run - never pay twice
        last = None
        for attempt in range(1, int(opts["retries"]) + 1):
            pacer.wait()
            try:
                result = client.images.generate(model=cfg.IMAGE_MODEL, prompt=prompt,
                                                size="1536x1024", quality=checked_quality(),
                                                output_format="jpeg", n=1)
                with open(path, "wb") as handle:
                    handle.write(base64.b64decode(result.data[0].b64_json))
                return index, path, None
            except Exception as exc:
                last = exc
                message = str(exc)
                if "rate_limit" in message or "429" in message:
                    match = re.search(r"try again in (\d+(?:\.\d+)?)s", message)
                    time.sleep(float(match.group(1)) + 2.0 if match else 15.0 * attempt)
                    continue
                break
        return index, None, last

    print(f"  Generating {len(image_prompts)} slides ({opts['workers']} in parallel)...")
    with ThreadPoolExecutor(max_workers=int(opts["workers"])) as pool:
        futures = [pool.submit(render, i, p) for i, p in enumerate(image_prompts)]
        for future in as_completed(futures):
            index, path, error = future.result()
            if error:
                failures.append((index + 1, error))
            else:
                paths[index] = path
    if failures:
        # One missing slide leaves a hole in the timeline; stop here, the
        # cache keeps everything already paid for.
        raise RuntimeError(f"{len(failures)} slides failed: " + ", ".join(str(n) for n, _ in failures))
    print(f"  {len(paths)} slides ready (~${len(paths) * 0.005:.2f})")
    return paths


def _camera(seconds, opts):
    frames = max(1, int(seconds * 25))
    s = int(opts["supersample"])
    w, h = 1920 * s, 1080 * s
    # Supersampled, because crop/zoompan move in whole pixels and a slow
    # move steps visibly at output resolution.
    return (f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"zoompan=z='1+{opts['zoom']}*on/{frames}':d=1:"
            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=25")


def assemble(images, audio_path, boundaries, duration, bgm_path, out_path, opts):
    black, gap_intro = float(opts["intro_black_seconds"]), float(opts["intro_gap_seconds"])
    lead = black + gap_intro
    gray = ",format=gray" if opts["grayscale"] else ""
    cuts = [0.0] + [at for at, _, _ in boundaries] + [duration]
    gaps = [0.0] + [gap for _, gap, _ in boundaries] + [0.0]
    count = len(cuts) - 1
    inputs = ["-f", "lavfi", "-t", str(black), "-i", "color=c=black:s=1920x1080:r=25"]
    chains = [f"[0:v]setsar=1{gray}[v0]"]
    labels = ["[v0]"]
    for i in range(count):
        length = cuts[i + 1] - cuts[i] + (lead if i == 0 else 0) + 1.0
        inputs += ["-loop", "1", "-t", f"{length:.3f}", "-i", images[i]]
        chains.append(f"[{i + 1}:v]{_camera(length, opts)}{gray},setsar=1[v{i + 1}]")
        labels.append(f"[v{i + 1}]")
    offset, previous = black - 0.6, labels[0]
    for i in range(1, len(labels)):
        gap = gaps[i - 1] if i > 1 else 0.6
        fade = min(0.6, max(0.25, gap * 0.8))  # each cross-fade fits inside its own pause
        chains.append(f"{previous}{labels[i]}xfade=transition=fade:duration={fade:.2f}:offset={offset:.3f}[x{i}]")
        previous = f"[x{i}]"
        if i < len(labels) - 1:
            offset = lead + cuts[i] - fade / 2.0
    finish = []
    if opts["projector_intro"]:
        finish.append(f"eq=brightness='if(lt(t,3.6),0.40*abs(sin(10*t))*(1-t/3.6),0)+0.012*sin(9*t)':eval=frame")
    if opts["grain"]:
        finish.append(f"noise=alls={int(opts['grain'])}:allf=t")
    finish += ["vignette=PI/4.2", "format=yuv420p"]
    chains.append(f"{previous}{','.join(finish)}[v]")

    total = lead + duration + 1.5
    audio_inputs, audio, mix = count + 1, [], []
    inputs += ["-i", audio_path]
    voice_in = audio_inputs
    audio.append(f"[{voice_in}:a]adelay={int(lead * 1000)}|{int(lead * 1000)}[speech]")
    mix.append("[speech]")
    next_in = voice_in + 1
    if opts.get("whirr") and os.path.exists(opts["whirr"]):
        inputs += ["-i", opts["whirr"]]
        audio.append(f"[{next_in}:a]volume={opts['whirr_volume']}[whirr]")
        mix.append("[whirr]")
        next_in += 1
    if opts.get("click") and os.path.exists(opts["click"]):
        inputs += ["-i", opts["click"]]
        times = [black - 0.6] + [lead + at for at, _, _ in boundaries]
        audio.append(f"[{next_in}:a]asplit={len(times)}" + "".join(f"[k{i}]" for i in range(len(times))))
        for i, at in enumerate(times):
            audio.append(f"[k{i}]adelay={int(at * 1000)}|{int(at * 1000)},volume={opts['click_volume']}[c{i}]")
            mix.append(f"[c{i}]")
        next_in += 1
    if bgm_path:
        inputs += ["-ss", str(opts["bgm_seek"]), "-i", bgm_path]
        audio.append(f"[{next_in}:a]volume={opts['bgm_volume']},atrim=0:{total - black:.2f},"
                     f"asetpts=PTS-STARTPTS,adelay={int(black * 1000)}|{int(black * 1000)},"
                     f"afade=t=in:st={black}:d=1.2,afade=t=out:st={total - 2.0:.2f}:d=2.0[music]")
        mix.append("[music]")
    audio.append("".join(mix) + f"amix=inputs={len(mix)}:duration=longest:normalize=0[a]")
    command = ([cfg.FFMPEG_BINARY, "-y", "-loglevel", "error"] + inputs
               + ["-filter_complex", ";".join(chains + audio), "-map", "[v]", "-map", "[a]",
                  "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "medium",
                  "-crf", str(opts["crf"]), "-tune", "grain" if opts["grain"] else "film",
                  "-pix_fmt", "yuv420p", "-r", "25", "-c:a", "aac", "-b:a", "192k", out_path])
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        print((result.stderr or "")[-2000:])
        raise RuntimeError("slide assembly failed")
    return out_path, total


def render(channel, preset, script_text, work_folder, fallback_model=None):
    """Whole episode into work_folder/slides-final.mp4. Returns that path."""
    opts = options(channel.profile)
    plain = strip_ssml(script_text)
    voice = str(preset.get("voice_name", ""))
    if not voice.startswith("elevenlabs:"):
        raise RuntimeError(f"slides mode needs an ElevenLabs voice; settings.json has {voice!r}")
    voice_id = voice.split(":")[1]
    os.makedirs(work_folder, exist_ok=True)
    audio, alignment = narrate_with_timestamps(plain, voice_id,
                                               os.path.join(work_folder, "narration.mp3"), opts)
    spoken = probe_duration(audio)
    boundaries = choose_boundaries(sentence_pauses(alignment), spoken, opts)
    texts = slide_texts(alignment, boundaries)
    print(f"  Narration {spoken:.1f}s, {len(texts)} slides")
    image_prompts = slide_prompts(" ".join(plain.split()[:60]), texts, opts, fallback_model)
    images = generate_images(image_prompts, os.path.join(work_folder, "slides"), opts)
    audio, boundaries, spoken = widen_pauses(audio, boundaries, spoken,
                                             os.path.join(work_folder, "narration_wide.wav"),
                                             float(opts["extra_pause"]))
    bgm = None
    if preset.get("bgm_type") == "custom" and preset.get("bgm_file"):
        candidate = os.path.join(cfg.MPT_DIR, "resource", "songs", preset["bgm_file"])
        bgm = candidate if os.path.exists(candidate) else None
    output, total = assemble(images, audio, boundaries, spoken, bgm,
                             os.path.join(work_folder, "slides-final.mp4"), opts)
    print(f"  Slide video ready: {total:.1f}s")
    return output


def estimate_scene_words(profile):
    """Words per slide for planning, from the MEASURED speaking rate."""
    opts = options(profile)
    chars_per_word = 5.8 if (profile.LANGUAGE or "en").startswith("en") else 7.0
    return max(8, round(opts["seconds"] * opts["chars_per_second"] / chars_per_word))


def plan_scenes(profile, script_text):
    return split_into_scenes(strip_ssml(script_text), estimate_scene_words(profile))

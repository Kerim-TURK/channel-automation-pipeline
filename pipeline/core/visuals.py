"""Choosing the pictures. Four modes, picked from the channel's settings.json
("video_source") and profile:

  archive   video_source "wikimedia-photos". Per scene the AI writes a real
            proper noun for Wikimedia Commons plus an English stock fallback.
            Best for niches built on NAMED things (events, vessels, artworks,
            missions) - Commons indexes exactly those.
  pool      video_source "stock-fallback" + a KEYWORD_POOL in the profile. The
            AI matches each scene to a clip from YOUR curated term list by ID,
            so it cannot wander outside it - that is a data-type guarantee,
            not a prompt rule. Best for atmosphere channels on stock video.
  stock     any other stock source without a pool: the AI writes free English
            stock terms per scene.
  library   video_source "local" + LOCAL_LIBRARY in the profile: a random draw
            from a folder of clips YOU approved by hand. The end state of a
            channel that got tired of stock surprises.

(A fifth, "slides", bypasses the engine entirely - see core/slides.py.)

Hard-won rules implemented here:
  * Scenes are sized from the clip duration and the MEASURED narration speed,
    not a hand-kept constant (a hand-kept pair drifted out of sync twice).
  * Terms are requested in batches keyed by scene number; missing scenes are
    retried, then filled locally - never fail a video over a few stragglers.
  * Each batch sees every term already used, or batches converge on the same
    phrase (one video showed the same stock photo seven times).
  * Stock libraries cannot show specific real things: "Venus" returns a green
    Icelandic lava field with a road. Pool/stock terms describe what stock
    really contains; real names go only to Commons.
"""

import json
import os
import random
import re
import shutil

import pipeline_config as cfg
from core import ai, prompts
from core.textcheck import split_into_scenes, strip_ssml
from core.mpt import probe_media

BATCH_SIZE = 30


def mode_for(channel, preset):
    profile = channel.profile
    source = str(preset.get("video_source", "") or "").lower()
    if (profile.SLIDES or {}).get("enabled"):
        return "slides"
    if source == "local":
        if not profile.LOCAL_LIBRARY:
            raise SystemExit("settings.json says video_source 'local' but the profile has no LOCAL_LIBRARY.")
        return "library"
    if source == "wikimedia-photos":
        return "archive"
    if source == "stock-fallback" and profile.KEYWORD_POOL:
        return "pool"
    return "stock"


def scene_words(profile, preset):
    """Words of narration per picture = clip seconds x measured words/second."""
    seconds = profile.SCENE_SECONDS or preset.get("video_clip_duration") or 12
    return max(8, round(float(seconds) * float(profile.WORDS_PER_MINUTE) / 60.0))


def case_context(plain_text, words=60):
    return " ".join(plain_text.split()[:words])


def _flat_pool(profile):
    terms, category_of = [], {}
    for category, items in (profile.KEYWORD_POOL or {}).items():
        for term in items:
            if term not in category_of:
                terms.append(term)
                category_of[term] = category
    return terms, category_of


def _clean_term(text):
    return re.sub(r"\s+", " ", str(text or "").replace("::", " ").replace(",", " ")).strip()


def looks_like_proper_noun(query):
    """Cheap backstop: a real Commons query almost always contains a capitalised
    word ("Oseberg ship", "Venera 13"); a concept phrase the model wrote anyway
    comes out lowercase ("warrior grave artifact") and would match thousands of
    unrelated files - so it is dropped and the scene falls back to stock."""
    return any(word[:1].isupper() for word in (query or "").split())


def _warnings(profile, term):
    lowered = term.lower()
    hit = next((p for p in profile.ABSTRACT_PHRASES if p in lowered), None)
    if hit:
        print(f"      [WARN] {term!r} contains an unphotographable abstraction ({hit!r})")
    words = set(lowered.split())
    person = next((w for w in profile.PERSON_WORDS if w in words), None)
    if person:
        print(f"      [WARN] {term!r} is built around a person ({person!r}) - expect modern posed stock")


def _used_block(used):
    if not used:
        return "(first batch - nothing used yet)"
    return ("ALREADY USED earlier in this video - every one is burned; do not reuse any of "
            "them or a trivial rewording:\n" + "\n".join(f"- {t}" for t in used))


def _ask_batches(scenes, build_prompt, parse_entry, label, fallback_model, used_of=lambda v: v):
    """Runs batches of scenes through the model, 3 attempts each, keeping
    whatever valid entries each attempt returns. Returns {scene_no: value}."""
    results = {}
    used = []
    for start in range(0, len(scenes), BATCH_SIZE):
        batch = scenes[start:start + BATCH_SIZE]
        first, last = start + 1, start + len(batch)
        numbered = "\n".join(f"{first + i}. {scene}" for i, scene in enumerate(batch))
        for attempt in range(1, 4):
            if all(n in results for n in range(first, last + 1)):
                break
            prompt = build_prompt(first, last, len(batch), numbered, _used_block(used))
            try:
                raw = ai.call_cheap(prompt, 4000, f"{label} {first}-{last}", fallback_model=fallback_model)
                parsed = json.loads(ai.clean_fences(raw))
            except Exception as exc:
                print(f"    [{label} {first}-{last}] unusable reply (attempt {attempt}/3): {exc}")
                continue
            if not isinstance(parsed, dict):
                continue
            for key, entry in parsed.items():
                try:
                    number = int(str(key).strip())
                except ValueError:
                    continue
                if first <= number <= last and number not in results:
                    value = parse_entry(entry)
                    if value is not None:
                        results[number] = value
        for number in range(first, last + 1):
            if number in results:
                term = used_of(results[number])
                if term and term not in used:
                    used.append(term)
    return results


# ------------------------------------------------------------
# archive mode
# ------------------------------------------------------------

def terms_archive(channel, script_text, preset, fallback_model=None, named=None):
    profile = channel.profile
    plain = strip_ssml(script_text)
    scenes = split_into_scenes(plain, scene_words(profile, preset))
    flat, _ = _flat_pool(profile)
    vocabulary = ", ".join(flat) or "(none given)"
    anchors = ", ".join(profile.STOCK_ANCHOR_WORDS) or "a word that names this channel's world"
    named_line = ""
    if named:
        named_line = ("\nReal named things in this video, catalogued as archives name them - use "
                      "these exact names in wikimedia_query wherever a scene touches them: "
                      + "; ".join(named) + "\n")
    guide = profile.WIKIMEDIA_GUIDE or (
        "Name something real whenever the scene has a real referent; leave it empty when in doubt.")

    def build(first, last, count, numbered, used_block):
        return prompts.ARCHIVE_TERMS_TEMPLATE.format(
            case_context=case_context(plain), named_objects=named_line,
            style_vocabulary=vocabulary, wikimedia_guide=guide, anchor_words=anchors,
            stock_world_notes=profile.STOCK_WORLD_NOTES or "", video_share=profile.VIDEO_SHARE,
            used_terms_block=used_block, start_index=first, end_index=last,
            scene_count=count, numbered_scenes=numbered)

    def parse(entry):
        if not isinstance(entry, dict):
            return None
        fallback = _clean_term(entry.get("fallback_query"))
        if not fallback:
            return None
        wiki = _clean_term(entry.get("wikimedia_query"))
        if wiki and not looks_like_proper_noun(wiki):
            wiki = ""
        media = str(entry.get("media_type") or "photo").strip().lower()
        media = media if media in ("photo", "video") else "photo"
        _warnings(profile, fallback)
        return f"{wiki}::{fallback}::{media}"

    results = _ask_batches(scenes, build, parse, "scene terms", fallback_model,
                           used_of=lambda v: v.split("::")[1])
    terms = []
    for number in range(1, len(scenes) + 1):
        if number in results:
            terms.append(results[number])
        elif terms:
            terms.append("::" + terms[-1].split("::")[1] + "::photo")
        else:
            terms.append("::" + (random.choice(flat) if flat else "documentary archive photo") + "::photo")
    _report(terms, archive=True)
    return ", ".join(terms)


# ------------------------------------------------------------
# stock mode (free AI terms)
# ------------------------------------------------------------

def terms_stock(channel, script_text, preset, fallback_model=None):
    profile = channel.profile
    plain = strip_ssml(script_text)
    scenes = split_into_scenes(plain, scene_words(profile, preset))
    flat, _ = _flat_pool(profile)
    anchors = ", ".join(profile.STOCK_ANCHOR_WORDS) or "a word that names this channel's world"

    def build(first, last, count, numbered, used_block):
        return prompts.STOCK_TERMS_TEMPLATE.format(
            case_context=case_context(plain), style_vocabulary=", ".join(flat) or "(none given)",
            stock_world_notes=profile.STOCK_WORLD_NOTES or "", anchor_words=anchors,
            used_terms_block=used_block, start_index=first, end_index=last,
            scene_count=count, numbered_scenes=numbered)

    def parse(entry):
        if isinstance(entry, dict):
            term = _clean_term(entry.get("fallback_query"))
            if term:
                _warnings(profile, term)
                return term
        return None

    results = _ask_batches(scenes, build, parse, "stock terms", fallback_model)
    terms = []
    for number in range(1, len(scenes) + 1):
        terms.append(results.get(number) or (terms[-1] if terms else (random.choice(flat) if flat else "slow drifting clouds")))
    _report(terms, archive=False)
    return ", ".join(terms)


# ------------------------------------------------------------
# pool mode
# ------------------------------------------------------------

def terms_pool_match(channel, script_text, preset, fallback_model=None):
    """Each scene gets a term FROM THE POOL, chosen by the AI by id. Each id
    once per video (the same term returns the same clip). A reply id that is
    not in the available set is simply dropped - that line of code, not the
    prompt, is what keeps the video inside the approved pool."""
    profile = channel.profile
    plain = strip_ssml(script_text)
    scenes = split_into_scenes(plain, scene_words(profile, preset))
    flat, category_of = _flat_pool(profile)
    if not flat:
        raise RuntimeError("pool mode needs KEYWORD_POOL in the profile")
    available = set(range(len(flat)))
    chosen = {}

    for start in range(0, len(scenes), BATCH_SIZE):
        batch = scenes[start:start + BATCH_SIZE]
        first, last = start + 1, start + len(batch)
        numbered = "\n".join(f"{first + i}. {scene}" for i, scene in enumerate(batch))
        for attempt in range(1, 4):
            if all(n in chosen for n in range(first, last + 1)):
                break
            by_category = {}
            for idx in sorted(available):
                by_category.setdefault(category_of[flat[idx]], []).append(f"  {idx}: {flat[idx]}")
            block = "\n".join(f"[{cat}]\n" + "\n".join(lines) for cat, lines in by_category.items())
            prompt = prompts.POOL_PICK_TEMPLATE.format(
                case_context=case_context(plain), available_block=block, start_index=first,
                end_index=last, scene_count=len(batch), numbered_scenes=numbered)
            try:
                parsed = json.loads(ai.clean_fences(ai.call_cheap(
                    prompt, 4000, f"pool pick {first}-{last}", fallback_model=fallback_model)))
            except Exception as exc:
                print(f"    [pool pick {first}-{last}] unusable reply (attempt {attempt}/3): {exc}")
                continue
            for key, entry in (parsed.items() if isinstance(parsed, dict) else []):
                try:
                    number, clip = int(str(key).strip()), int((entry or {}).get("clip_id"))
                except (TypeError, ValueError, AttributeError):
                    continue
                if first <= number <= last and number not in chosen and clip in available:
                    chosen[number] = clip
                    available.discard(clip)

    missing = [n for n in range(1, len(scenes) + 1) if n not in chosen]
    for number in missing:
        neighbour = chosen.get(number - 1, chosen.get(number + 1))
        pick = None
        if neighbour is not None:
            same = sorted(i for i in available if category_of[flat[i]] == category_of[flat[neighbour]])
            pick = random.choice(same) if same else None
        if pick is None:
            pick = random.choice(sorted(available)) if available else random.randrange(len(flat))
        chosen[number] = pick
        available.discard(pick)
    if missing:
        print(f"    [WARN] {len(missing)} scenes got a neighbouring-category fallback: {missing}")
    terms = [flat[chosen[n]] for n in range(1, len(scenes) + 1)]
    print(f"    Scene -> pool term ({len(terms)} scenes, {len(set(terms))} distinct, pool of {len(flat)}):")
    for number, term in enumerate(terms, 1):
        print(f"      {number:3d}: {term}")
    return ", ".join(terms)


def terms_pool_shuffle(profile):
    """No AI: a stratified random sample of the pool (POOL_SAMPLE_SIZES per
    category). Cheaper, but pictures do not follow the narration."""
    picked = []
    for category, items in profile.KEYWORD_POOL.items():
        items = list(items)
        random.shuffle(items)
        picked += items[:profile.POOL_SAMPLE_SIZES.get(category, 3)]
    random.shuffle(picked)
    return ", ".join(picked)


# ------------------------------------------------------------
# library mode
# ------------------------------------------------------------

def pick_local_clips(channel, script_text, preset):
    """Random draw from the approved clip folder, enough to cover the
    narration. Two budgets: total footage (clips play at full length) AND a
    clip COUNT for the opening, where each clip only covers one sentence -
    sizing by duration alone left 11 clips trying to fill 15 opening cuts and
    the opening repeated itself.

    The engine only reads local material from its own storage/local_videos
    folder, and cli.py COPIES anything outside it - gigabytes per render. So
    the library is hard-linked in once (no extra disk on the same volume)."""
    library = channel.profile.LOCAL_LIBRARY
    source = library["folder"]
    if not os.path.isdir(source):
        raise RuntimeError(f"local clip library not found: {source}")
    staging = os.path.join(cfg.MPT_DIR, "storage", "local_videos", channel.key)
    os.makedirs(staging, exist_ok=True)
    clips = []
    for name in sorted(os.listdir(source)):
        if not name.lower().endswith((".mp4", ".mov", ".m4v")):
            continue
        target = os.path.join(staging, name)
        if not os.path.exists(target):
            try:
                os.link(os.path.join(source, name), target)
            except OSError:
                shutil.copy2(os.path.join(source, name), target)
        clips.append(target)
    if not clips:
        raise RuntimeError(f"local clip library is empty: {source}")

    words = len(strip_ssml(script_text).split())
    estimated = words / float(channel.profile.WORDS_PER_MINUTE) * 60
    needed = estimated * float(library.get("safety_factor", 1.6))
    opening = float(preset.get("opening_cut_seconds") or 0)
    opening_clips = int(opening / 3.5) + 2 if opening else 0
    max_clips = int(library.get("max_clips", 120))  # Windows command-line length ceiling
    random.shuffle(clips)
    picked, total = [], 0.0
    for path in clips:
        if (total >= needed and len(picked) >= opening_clips) or len(picked) >= max_clips:
            break
        duration = probe_media(path)[0]
        if duration:
            picked.append(path)
            total += duration
    print(f"    Narration ~{estimated / 60:.1f} min ({words:,} words); "
          f"{len(picked)} clips drawn (~{total / 60:.1f} min of footage)")
    if total < estimated:
        print("    WARNING: the drawn footage is shorter than the narration - the library is too small.")
    return picked


# ------------------------------------------------------------
# dispatch
# ------------------------------------------------------------

def materials_for(channel, preset, script_text, fallback_model=None, named=None):
    """(terms_string or None, local_paths or None) for build_cli_args."""
    mode = mode_for(channel, preset)
    print(f"    Visual mode: {mode}")
    if mode == "library":
        return None, pick_local_clips(channel, script_text, preset)
    if mode == "archive":
        return terms_archive(channel, script_text, preset, fallback_model, named), None
    if mode == "pool":
        if getattr(channel.profile, "POOL_MATCH", True):
            return terms_pool_match(channel, script_text, preset, fallback_model), None
        return terms_pool_shuffle(channel.profile), None
    return terms_stock(channel, script_text, preset, fallback_model), None


def _report(terms, archive):
    fallbacks = [(t.split("::") + ["", "", ""])[1] if archive else t for t in terms]
    unique = len(set(f for f in fallbacks if f))
    line = f"    Variety: {unique} distinct terms across {len(terms)} scenes"
    if archive:
        wiki = sum(1 for t in terms if t.split("::")[0])
        videos = sum(1 for t in terms if t.endswith("::video"))
        line += f" | named Commons queries: {wiki} | video: {videos}, photo: {len(terms) - videos}"
    print(line)
    for term in sorted({f for f in fallbacks if fallbacks.count(f) > 2}):
        print(f"      [WARN] {term!r} repeated {fallbacks.count(term)} times")
    for number, term in enumerate(terms, 1):
        print(f"      {number:3d}: {term}")


def pick_bgm(profile, preset):
    """Background track picked ONCE per video and written into a copy of the
    preset, so an intro job and the main job share it (picking inside each
    job's arguments changed the music at the join)."""
    preset = dict(preset)
    if profile.BGM_POOL and preset.get("bgm_type") == "custom":
        preset["bgm_file"] = random.choice(profile.BGM_POOL)
        print(f"    Background music: {preset['bgm_file']}")
    return preset

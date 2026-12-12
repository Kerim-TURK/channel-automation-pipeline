"""Step 2 - SCRIPT: turn each brief into a narration script (.docx) plus its
THUMBNAIL INFO companion (title options, description, hashtags, thumbnail
design).

    python 2_generate_script_from_brief.py
    python 2_generate_script_from_brief.py --channel my_channel --model 2 --count 3

Per brief:
  1. topic guard (only for hand-written briefs without a Registry: line)
  2. story - single subject or Top-N countdown - validated in code (length,
     TTS character ceiling, opening shape, banned phrases) and retried WITH the
     exact reason when it fails
  3. thumbnail/upload info - validated JSON; a central person under 18 stops
     the video here, before the expensive steps
  4. SSML pacing (only for TTS providers that read <break> tags), with a
     pause-density floor and a code-level repair
  5. title (shared rules + optional jargon guard)
"count" means SUCCESSFUL scripts: a brief that is skipped (duplicate, minor)
or fails is replaced by the next one, so "make 3" still yields 3.
"""

import os
import random
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pipeline_config as cfg
from core import ai, briefs, docx_io, prompts, thumbinfo, titles
from core.channel import base_parser, resolve_channel
from core.textcheck import (banned_hits, break_density, check_opening, clean_ssml_response,
                            enforce_break_density, looks_broken, strip_ssml, word_count)
from core.topic_guard import build_guard, quarantine_duplicate
from core.util import (append_line, ask_count_or_all, banner, clean_filename, move_unique,
                       now_iso, setup_console, unique_path)
from core.variety import History

CONTENT_RETRIES = 3
FORMAT_RETRIES = 3


class _Blank(dict):
    def __missing__(self, key):
        return ""


def tts_budgets(profile):
    """(ssml_budget, story_max_chars). The story must leave room for the SSML
    tags, and SSML can never shorten narration - so an oversized story is
    caught here, at the story step, not in an endless SSML retry loop."""
    limit = profile.TTS_CHAR_LIMIT
    if not limit:
        return None, None
    if profile.SSML_ENABLED:
        budget = int(limit) - 1000
        return budget, budget - 1500
    return None, int(limit) - 200


def pick_opening(channel, history):
    """One entry from each opening pool, avoiding what recent videos used -
    recorded only after the script succeeds."""
    profile = channel.profile
    picks = {}
    if profile.CHANNEL_TOPIC_HOOKS:
        picks["topic_hook"] = history.pick(profile.CHANNEL_TOPIC_HOOKS, "topic_hook", record=False)
    if profile.COLD_OPEN_STYLES:
        style = history.pick(profile.COLD_OPEN_STYLES, "cold_open",
                             key_of=lambda s: s["name"], record=False, min_left=2)
        picks["cold_open"], picks["cold_open_name"] = style["instructions"], style["name"]
    if profile.NARRATOR_STANCES:
        picks["stance"] = history.pick(profile.NARRATOR_STANCES, "stance", record=False)
    if profile.ENTRY_BEATS:
        picks["entry_beat"] = random.choice(profile.ENTRY_BEATS)
    if profile.OPENING_CADENCES:
        picks["cadence"] = history.pick(profile.OPENING_CADENCES, "cadence", record=False)
    return picks


def pick_series(profile, model, brief_body):
    if not profile.SERIES_POOL:
        return None
    prompt = prompts.SERIES_PICK_TEMPLATE.format(options="\n".join(f"- {s}" for s in profile.SERIES_POOL),
                                                 source_text=brief_body[:8000])
    try:
        raw = ai.call_text(model, prompt, 200, "SERIES", reasoning_effort="none").strip().strip('"')
    except Exception as exc:
        print(f"    SERIES - pick failed ({exc}), using the catch-all")
        return profile.SERIES_POOL[0]
    normalise = lambda s: re.sub(r"[^a-z0-9 ]", "", s.lower())
    for option in profile.SERIES_POOL:
        if normalise(option) == normalise(raw):
            return option
    return profile.SERIES_POOL[0]


def ctas(profile, pillar_key):
    pillar = profile.PILLARS.get(pillar_key or "", {})
    subject = pillar.get("cta_subject") or profile.CTA_SUBJECT_DEFAULT
    early = random.choice(profile.CTA_EARLY or ["If stories like this are your thing, subscribe so the next one finds you."])
    ending = random.choice(profile.CTA_ENDING or ["There are more of these coming - subscribing is how you catch the next one."])
    return early.format_map(_Blank(subject=subject)), ending.format_map(_Blank(subject=subject))


def generate_story(channel, model, brief, picks, series):
    profile = channel.profile
    low, high = profile.TARGET_WORDS
    _, story_max = tts_budgets(profile)
    cta_early, cta_ending = ctas(profile, brief["pillar"])
    pillar = profile.PILLARS.get(brief["pillar"] or "")
    tone = pillar["tone_register"] if pillar else profile.DEFAULT_TONE_REGISTER

    if brief["format"] == "listicle":
        base = prompts.listicle_prompt(profile, brief["body"], brief["count"] or 5, cta_early, cta_ending, series)
    else:
        base = prompts.story_prompt(profile, brief["body"], tone, picks, cta_early, cta_ending, series)
    banned = prompts.UNIVERSAL_BANNED_PHRASES + list(profile.BANNED_PHRASES_EXTRA) + list(profile.META_WORDS_BANNED)
    max_tokens = max(6500, int(high * 2.4))

    prompt, last_issue = base, None
    for attempt in range(1, CONTENT_RETRIES + 1):
        story = ai.clean_fences(ai.call_text(model, prompt, max_tokens, f"STORY (try {attempt})",
                                             reasoning_effort=cfg.STORY_REASONING_EFFORT))
        issue = looks_broken(story, (low, high), max_chars=story_max)
        if issue is None and brief["format"] != "listicle":
            issue = check_opening(story, profile.OPENING_CHECK)
        if issue is None:
            hits = banned_hits(story, banned)
            if hits and attempt < CONTENT_RETRIES:
                issue = "it used banned phrases: " + ", ".join(f'"{h}"' for h in hits)
            elif hits:
                print(f"    STORY - WARNING: still contains {hits}; accepted on the last try")
        if issue is None:
            print(f"    Story: {word_count(story):,} words, {len(story):,} characters")
            return story, cta_early, cta_ending
        last_issue = issue
        print(f"    STORY - rejected: {issue}")
        # Every rejection goes back with its exact reason: re-rolling the same
        # prompt reproduced the same failure three times running.
        prompt = base + (f"\n\nYOUR PREVIOUS ATTEMPT WAS REJECTED. Reason: {issue}. Fix exactly that and keep "
                         "everything else. Do not change the subject, and do not cut facts to fix it.")
        time.sleep(5)
    raise RuntimeError(f"no usable story after {CONTENT_RETRIES} tries -> {last_issue}")


def generate_ssml(channel, model, story):
    profile = channel.profile
    budget, _ = tts_budgets(profile)
    budget = budget or 19000
    floor = profile.MIN_BREAKS_PER_1000_WORDS
    base = prompts.ssml_prompt(story, budget)
    prompt, best, best_density, last_error = base, None, -1.0, None
    story_words = word_count(story)
    for attempt in range(1, FORMAT_RETRIES + 1):
        ssml = clean_ssml_response(ai.call_text(model, prompt, max(9000, int(story_words * 3)),
                                                f"SSML (try {attempt})",
                                                reasoning_effort=cfg.STORY_REASONING_EFFORT))
        if not (ssml.startswith("<speak>") and ssml.endswith("</speak>")):
            last_error = "output is not a single <speak>...</speak> block"
        elif len(ssml) > budget:
            last_error = f"{len(ssml):,} characters is over the {budget:,} budget"
            prompt = base + (f"\n\nIMPORTANT: your previous attempt was {len(ssml):,} characters, over the "
                             f"{budget:,} budget. Shorten break DURATIONS rather than removing breaks. "
                             "Do not shorten the narration.")
        elif word_count(strip_ssml(ssml)) < story_words * 0.65:
            last_error = "the SSML lost a large part of the narration"
        else:
            density = break_density(ssml)
            if density >= floor:
                print(f"    SSML: {ssml.count('<break')} breaks ({density:.1f} per 1000 words)")
                return ssml
            if density > best_density:
                best, best_density = ssml, density
            last_error = f"only {density:.1f} breaks per 1000 words (floor {floor})"
            prompt = base + (f"\n\nIMPORTANT: your previous attempt had {density:.1f} breaks per thousand words; "
                             f"the minimum is {floor}. Add short 200-350ms breaths inside long sentences and "
                             "between linked sentences. Do not change a single word.")
        print(f"    SSML - rejected: {last_error}")
        time.sleep(5)
    if best is not None:
        repaired = enforce_break_density(best, floor, budget)
        print(f"    SSML - model stayed at {best_density:.1f}/1000; breaks added in code -> "
              f"{break_density(repaired):.1f}/1000")
        return repaired
    raise RuntimeError(f"no usable SSML -> {last_error}")


def process_brief(channel, model, path, guard, opening_history):
    profile = channel.profile
    brief = briefs.read_brief(path)
    print(f"    Topic: {brief['topic']} | format: {brief['format']} | pillar: {brief['pillar'] or '-'}")

    subject = None
    if not brief["registry_id"]:
        verdict = guard.check(title=brief["topic"], text=brief["body"],
                              force_compilation=(brief["format"] == "listicle"))
        if verdict.blocked:
            quarantine_duplicate(channel, guard, path, verdict)
            return "duplicate"
        subject = verdict.subject

    picks = pick_opening(channel, opening_history) if brief["format"] != "listicle" else {}
    series = pick_series(profile, model, brief["body"]) if brief["format"] != "listicle" else None
    if series:
        print(f"    Series: {series}")
    story, _, _ = generate_story(channel, model, brief, picks, series)

    info = thumbinfo.generate(channel, story, model, tier=brief["tier"])
    if profile.SKIP_MINOR_SUBJECTS and thumbinfo.is_minor(info.get("character_age")):
        move_unique(path, channel.paths.briefs_skipped)
        print(f"    SKIPPED - the central person is a minor (age {info.get('character_age')}); "
              "brief moved to briefs/skipped")
        return "skipped_minor"
    if series:
        info["series"] = series
    info["named_objects"] = briefs.named_objects(brief["body"])

    narration = generate_ssml(channel, model, story) if profile.SSML_ENABLED else story
    title = titles.generate_title(profile, story, model_option=model)
    print(f"    Title: {title}")

    prefix = re.match(r"^(\d+)_", os.path.basename(path))
    base_name = (f"{prefix.group(1)} - " if prefix else "") + clean_filename(title, 120)
    script_path = unique_path(channel.paths.scripts, base_name + ".docx")
    docx_io.save_narration(narration, title, script_path)
    info_path = docx_io.info_path_for_script(channel.paths.thumbnail_info, script_path)
    docx_io.save_info(info, title, info_path, thumbinfo.build_full_description(profile, info))

    opening_history.record({k: picks[k] for k in ("topic_hook", "stance", "cadence") if k in picks})
    if "cold_open_name" in picks:
        opening_history.record({"cold_open": picks["cold_open_name"]})
    output_name = os.path.basename(script_path)
    if subject is not None:
        entry = guard.register_subject(subject, source=os.path.basename(path), output=output_name)
        print(f"    Registry: {entry['id']}")
    else:
        guard.set_output(brief["registry_id"], output_name)
    move_unique(path, channel.paths.briefs_done)
    print(f"    SCRIPT -> {output_name}")
    return "ok"


def main():
    setup_console()
    parser = base_parser("Step 2: briefs -> narration scripts")
    parser.add_argument("--model", help="model menu number")
    parser.add_argument("--count", help="how many successful scripts ('all' = every brief)")
    args = parser.parse_args()

    channel = resolve_channel(args.channel)
    channel.ensure_folders()
    ai.set_usage_log(channel.paths.usage_log)
    banner(f"{channel.name.upper()} - STEP 2: BRIEF -> SCRIPT")

    pending = briefs.list_briefs(channel.paths.briefs)
    if not pending:
        print(f"\nNo briefs waiting in {channel.paths.briefs}. Run step 1 first (or drop in a hand-written brief).")
        return
    print(f"Briefs waiting: {len(pending)}")
    model = ai.resolve_model(args.model, "WHICH MODEL WRITES THE SCRIPTS?")
    if args.count:
        target = len(pending) if args.count == "all" else min(int(args.count), len(pending))
    else:
        target = ask_count_or_all(f"\nHow many scripts? (Enter = all {len(pending)}): ", len(pending))

    guard = build_guard(channel, fallback_model=model)
    opening_history = History(channel.paths.opening_history, channel.profile.OPENING_HISTORY_AVOID_LAST)
    print(guard.summary())

    counts = {"ok": 0, "duplicate": 0, "skipped_minor": 0, "failed": 0}
    streak = 0
    for path in pending:
        if counts["ok"] >= target:
            break
        print(f"\n[{counts['ok']}/{target} done] {os.path.basename(path)}")
        try:
            status = process_brief(channel, model, path, guard, opening_history)
            counts[status] += 1
            streak = 0
        except KeyboardInterrupt:
            print("Interrupted.")
            break
        except Exception as exc:
            counts["failed"] += 1
            streak += 1
            print(f"    FAILED: {exc}")
            append_line(channel.paths.failed_log_briefs, f"{now_iso()} | {os.path.basename(path)} | {exc}")
            if streak >= cfg.CONSECUTIVE_FAILURE_LIMIT_TEXT:
                print(f"\n{streak} failures in a row - usually a key, model id or quota problem. Stopping.")
                break
        time.sleep(2)

    banner("DONE")
    print(f"Scripts: {counts['ok']}   duplicates skipped: {counts['duplicate']}   "
          f"minor subjects skipped: {counts['skipped_minor']}   failed: {counts['failed']}")
    if counts["failed"]:
        print(f"Failed briefs stay in place and are retried next run. Log: {channel.paths.failed_log_briefs}")
    sys.exit(0 if counts["failed"] == 0 else 1)


if __name__ == "__main__":
    main()

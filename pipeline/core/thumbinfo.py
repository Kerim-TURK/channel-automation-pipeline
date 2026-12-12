"""THUMBNAIL INFO generation: the JSON that carries the thumbnail design, the
alternative titles, the description hook and hashtags - validated in code.

Checks that live here because each one failed in production when it was only
a prompt rule:
  * every design field must be present - a missing field silently produced a
    generic thumbnail, and the thumbnail is most of a small channel's discovery;
  * accent_word must be a literal substring of the headline - when it was not
    ("EIGHTY-ONE MINUTES" with accent "81"), the image model tried to satisfy
    both and printed "EIGHTY 81 MINUTES";
  * the headline must not contradict the script's own outcome (optional,
    OUTCOME_CLAIMS in the profile) - "FOUND ALIVE" on an unsolved case is worse
    than a repetitive headline, because this audience checks;
  * a central person under 18 stops the video (SKIP_MINOR_SUBJECTS).
"""

import random
import re
import time

from core import ai, prompts
from core.variety import History

REQUIRED_KEYS = ("summary", "character_name", "character_age", "character_gender",
                 "title_alternatives", "description_hook", "content_hashtags",
                 "thumbnail_design")
FORMAT_RETRIES = 3


def headline_forms(profile):
    return profile.THUMBNAIL_HEADLINE_FORMS or prompts.DEFAULT_HEADLINE_FORMS


def pick_headline_form(profile, tier, history):
    """Tier 1 subjects may use named forms; everything else must hook with a
    real detail. short_question gets QUESTION_HEADLINE_CHANCE on its own; the
    rest rotate, avoiding the forms of the last few videos."""
    pool = headline_forms(profile)
    if tier != 1:
        pool = [f for f in pool if f.get("mode") != "named"] or pool
    question = next((f for f in pool if f["name"] == "short_question"), None)
    if question and random.random() < profile.QUESTION_HEADLINE_CHANCE:
        history.record({"headline_form": question["name"]})
        return question
    others = [f for f in pool if f["name"] != "short_question"] or pool
    return history.pick(others, "headline_form", key_of=lambda f: f["name"], min_left=3)


def is_minor(age_text):
    match = re.search(r"\d+", str(age_text or ""))
    return bool(match) and int(match.group(0)) < 18


def outcome_conflict(profile, info):
    """Reason string when the headline claims an outcome the script does not
    support, else ''. OUTCOME_CLAIMS = {outcome: [regex, ...]} lists patterns
    FORBIDDEN for that outcome."""
    claims = profile.OUTCOME_CLAIMS or {}
    outcome = str(info.get("outcome", "")).strip().lower()
    patterns = claims.get(outcome) or []
    headline = re.sub(r"[^A-Z0-9 ]+", " ", str((info.get("thumbnail_design") or {}).get("headline", "")).upper())
    for pattern in patterns:
        if re.search(pattern, headline):
            return f"headline '{headline.strip()}' contradicts outcome '{outcome}'"
    return ""


def build_full_description(profile, info):
    hashtags = " ".join(info.get("content_hashtags", []) or [])
    if profile.CHANNEL_HASHTAGS:
        hashtags = (hashtags + " " + profile.CHANNEL_HASHTAGS).strip()
    parts = [str(info.get("description_hook", "")).strip()]
    if info.get("series"):
        parts.append(f"Part of the channel's \"{info['series']}\" series.")
    if profile.DESCRIPTION_BOILERPLATE:
        parts.append(profile.DESCRIPTION_BOILERPLATE.strip())
    if hashtags:
        parts.append(hashtags)
    return "\n\n".join(p for p in parts if p)


def generate(channel, story_text, model_option, tier=None, cheap=False):
    """Returns the validated info dict. Raises RuntimeError after retries."""
    profile = channel.profile
    history = History(channel.paths.thumbnail_history, profile.THUMBNAIL_HISTORY_AVOID_LAST)
    form = pick_headline_form(profile, tier, history)
    print(f"    Thumbnail headline form: {form['name']} (tier {tier or 'unknown'})")

    design_fields = list((profile.THUMBNAIL_DESIGN_FIELDS or {"scene": ""}).keys())
    recent_fields = [("headline", "Thumbnail HEADLINES")] + [
        (f, f"Thumbnail {f.replace('_', ' ')} values") for f in design_fields
        if f in profile.THUMBNAIL_HISTORY_AVOID_LAST]
    recently_used = history.do_not_repeat_block(recent_fields)

    outcome_enabled = bool(profile.OUTCOME_CLAIMS) or bool(profile.OUTCOME_ENDINGS)
    base_prompt = prompts.thumbnail_info_prompt(
        profile, story_text, prompts.headline_guidance(form, tier), recently_used,
        outcome_enabled, profile.SERIES_POOL)
    prompt = base_prompt

    last_error = None
    for attempt in range(1, FORMAT_RETRIES + 1):
        label = f"THUMBNAIL INFO (try {attempt})"
        if cheap or model_option is None:
            raw = ai.call_cheap(prompt, 2600, label, fallback_model=model_option)
        else:
            raw = ai.call_text(model_option, prompt, 2600, label, reasoning_effort="none")
        try:
            info = ai.parse_json_object(raw)
        except ValueError as exc:
            last_error = f"unparseable JSON: {exc}"
        else:
            problems = [k for k in REQUIRED_KEYS if k not in info]
            design = info.get("thumbnail_design")
            if not isinstance(design, dict):
                problems.append("thumbnail_design must be an object")
                design = {}
            problems += [f"thumbnail_design.{k}" for k in ["headline"] + design_fields
                         if not str(design.get(k, "")).strip()]
            accent = str(design.get("accent_word", "")).strip()
            headline = str(design.get("headline", ""))
            if accent and accent.lower() not in ("none", "-") and accent.lower() not in headline.lower():
                if attempt < FORMAT_RETRIES:
                    problems.append(f"accent_word '{accent}' is not literally inside the headline '{headline}'")
                else:
                    design["accent_word"] = "none"
            if profile.SERIES_POOL and info.get("series") not in profile.SERIES_POOL:
                info["series"] = profile.SERIES_POOL[0]
            conflict = outcome_conflict(profile, info)
            if conflict and attempt == FORMAT_RETRIES and len(problems) == 0:
                # Last try and the caption is the only problem: a safe line
                # beats failing an otherwise good script over one caption.
                fallback = (getattr(profile, "OUTCOME_FALLBACK_HEADLINES", {}) or {}).get(
                    str(info.get("outcome", "")).lower())
                print(f"    THUMBNAIL INFO - {conflict}; "
                      + (f"using the safe fallback '{fallback}'" if fallback else "accepted with a warning"))
                if fallback:
                    design["headline"], design["accent_word"] = fallback, "none"
                conflict = ""
            if conflict:
                problems.append(conflict)
            if not problems:
                info["thumbnail_design"] = design
                info["headline_form"] = form["name"]
                history.record({"headline": design.get("headline", ""),
                                **{f: str(design.get(f, "")) for f in design_fields
                                   if f in profile.THUMBNAIL_HISTORY_AVOID_LAST}})
                return info
            last_error = "; ".join(problems)
        print(f"    THUMBNAIL INFO - rejected: {last_error}")
        prompt = base_prompt + ("\n\nYOUR PREVIOUS ANSWER WAS REJECTED FOR THIS REASON: "
                                f"{last_error}. Fix exactly that and return the full JSON again.")
        if attempt < FORMAT_RETRIES:
            time.sleep(5)
    raise RuntimeError(f"thumbnail info could not be generated -> {last_error}")

"""Title generation, shared by step 2 (writes the title into the script) and
step 4 (fallback when a script has none) - ONE rule set, so fixing a rule in
one place can never leave the other path running the old version (which is
exactly what happened once when the rules lived in two files).

The jargon guard exists because prompt rules alone did not work: the same
script produced the same unreadable title ("DART's Final Image Was Destroyed
by Its Impact With Dimorphos") five times out of five with the legibility rule
already in the prompt - the model imitates the script's own vocabulary. So
the judgement is split: the MODEL lists which names an ordinary person would
not recognise (a language judgement it makes consistently), and CODE decides
whether the title explains them (a deterministic check). Enable it with
JARGON_GUARD = True in the profile.
"""

import json
import re

from core import ai, prompts


def clean_title(raw):
    title = ai.clean_fences(raw or "").strip().strip('"').strip("'").strip()
    title = title.splitlines()[0].strip() if title else ""
    if title.endswith("."):
        title = title[:-1].strip()
    return title


def unexplained_jargon(profile, title, fallback_model=None):
    """Unfamiliar names left unexplained in the title, or []. Any failure
    returns [] - the guard must never stop a title from being produced."""
    if not profile.JARGON_GUARD or not title:
        return []
    unfamiliar = (f" - for example {profile.JARGON_EXAMPLES_UNFAMILIAR}"
                  if profile.JARGON_EXAMPLES_UNFAMILIAR else "")
    familiar = (f": {profile.JARGON_EXAMPLES_FAMILIAR}" if profile.JARGON_EXAMPLES_FAMILIAR else "")
    prompt = prompts.JARGON_NAMES_PROMPT.format(title=title, unfamiliar=unfamiliar, familiar=familiar)
    try:
        raw = ai.call_cheap(prompt, 200, "TITLE jargon check", fallback_model=fallback_model)
        names = [str(n).strip() for n in json.loads(ai.clean_fences(raw)) if str(n).strip()]
    except Exception as exc:
        print(f"    TITLE - jargon check skipped ({type(exc).__name__}: {exc})")
        return []
    if not names:
        return []
    words = set(re.findall(r"\w+", title.lower(), flags=re.UNICODE))
    explainers = {w.lower() for w in profile.JARGON_EXPLAINER_WORDS}
    if words & explainers:
        return []
    return names


def generate_title(profile, story_text, model_option=None, cheap=False):
    """Step 2 passes the run's model; step 4's fallback passes cheap=True."""
    prompt = prompts.title_prompt(profile, story_text)

    def ask(full_prompt):
        if cheap or model_option is None:
            raw = ai.call_cheap(full_prompt, 120, "TITLE", fallback_model=model_option)
        else:
            raw = ai.call_text(model_option, full_prompt, 500, "TITLE", reasoning_effort="none")
        return clean_title(raw)

    title = ask(prompt)
    for _ in range(3):
        bad = unexplained_jargon(profile, title, fallback_model=model_option)
        if not bad:
            break
        print(f"    TITLE - unexplained jargon {bad}, asking for a rewrite")
        explainers = ""
        if profile.JARGON_EXPLAINER_WORDS:
            explainers = " (" + ", ".join(sorted(profile.JARGON_EXPLAINER_WORDS)[:20]) + ")"
        repair = prompts.JARGON_REPAIR.format(title=title, names=", ".join(bad),
                                              explainers=explainers)
        repaired = ask(prompt + "\n\nYOUR PREVIOUS ATTEMPT WAS REJECTED.\n\n" + repair)
        if not repaired:
            break
        title = repaired
    if not title:
        raise RuntimeError("the model returned an empty title")
    return title[:100]

"""Text checks and transforms that do not need an AI call: word counts,
refusal detection, the opening-shape check, SSML cleaning and pause-density
repair, scene splitting, and the break-aware SSML split used by the AI intro.

A theme running through this file: a rule written into a prompt is a
request, not a guarantee. Where a failure was seen in production, the check
lives here, in code, and failed checks go back to the model as specific
corrective feedback rather than a blind re-roll (re-rolling the same prompt
reproduced the same four-word opening three times in a row)."""

import re

SSML_TAG_RE = re.compile(r"<[^>]+>")
BREAK_TAG_RE = re.compile(r"<break[^>]*/>")
BREAK_TIME_RE = re.compile(r'time="(\d+(?:\.\d+)?)(ms|s)"')
# A sentence ends at . ! ? or an ellipsis, optionally followed by a closing
# quote or bracket that stays WITH the sentence.
SENTENCE_SPLIT_RE = re.compile(r"(?:(?<=[.!?…])|(?<=[.!?…][\"'”’)]))\s+")

REFUSAL_PHRASES = (
    "i can't help with that", "i cannot help with that", "i can't assist with",
    "i cannot assist with", "i'm sorry, but i can't", "i'm sorry, i can't",
    "as an ai language model", "i am not able to provide", "i won't be able to help",
)


def word_count(text):
    return len((text or "").split())


def strip_ssml(text):
    return re.sub(r"\s+", " ", SSML_TAG_RE.sub(" ", text or "")).strip()


def split_sentences(text):
    return [s.strip() for s in SENTENCE_SPLIT_RE.split(text or "") if s.strip()]


def looks_broken(text, target_words, tolerance=0.35, max_chars=None):
    """Reason string when a story is unusable, None when it passes.

    The character check exists because word count and character count
    decouple when the prose gets denser: after a tone change towards longer,
    more literary sentences, stories hit the TTS character ceiling at the
    same word count, and the SSML step (forbidden from shortening narration)
    then retried forever. Catch the oversized story here instead."""
    lowered = (text or "").lower()
    for phrase in REFUSAL_PHRASES:
        if phrase in lowered:
            return f"refusal phrase detected: {phrase!r}"
    low, high = target_words
    count = word_count(text)
    if count < int(low * (1 - tolerance)) or count > int(high * (1 + tolerance)):
        return (f"word count {count} is outside the acceptable range "
                f"[{int(low * (1 - tolerance))}, {int(high * (1 + tolerance))}]")
    if max_chars and len(text) > max_chars:
        return (f"story is {len(text):,} characters, over the {max_chars:,} character "
                "safety margin for the TTS provider - write more concisely")
    return None


def check_opening(text, rules):
    """The opening's shape, checked against MEASURED numbers.

    Defaults come from measuring real openings of successful channels in two
    niches (first sentence median 7-12 words; about three quarters asked a
    question by sentence three in one niche). An earlier hand-made rule -
    'first four sentences five words or fewer' - turned out to be a shape
    nobody in the niche uses. Measure your own niche and set OPENING_CHECK in
    the profile; question_within=None turns the question test off."""
    if not rules:
        return None
    sentences = split_sentences(strip_ssml(text))
    if len(sentences) < 3:
        return "the opening has fewer than three sentences"
    first = word_count(sentences[0])
    lo, hi = rules.get("first_min_words"), rules.get("first_max_words")
    if lo and first < lo:
        return (f"the first sentence is only {first} words - write a real, concrete "
                "sentence, not a telegram")
    if hi and first > hi:
        return f"the first sentence is {first} words - too long to land as a hook"
    within = rules.get("question_within")
    if within:
        if not any(s.rstrip().endswith("?") for s in sentences[:within]):
            return f"no question in the first {within} sentences"
    head = sentences[:5]
    if sum(1 for s in head if word_count(s) <= 4) >= 4:
        return "the opening is almost all very short fragments"
    return None


def banned_hits(text, phrases):
    lowered = (text or "").lower()
    return [p for p in phrases if p and p.lower() in lowered]


# ------------------------------------------------------------
# SSML
# ------------------------------------------------------------

def clean_ssml_response(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:\w+)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("<speak>")
    if start > 0:
        text = text[start:]
    end = text.rfind("</speak>")
    if end != -1:
        text = text[:end + len("</speak>")]
    text = re.sub(r"\[pause\]|\(pause\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"&lt;break", "<break", text, flags=re.IGNORECASE)
    text = text.replace("/&gt;", "/>")
    return text.strip()


def break_density(ssml):
    """<break> tags per 1000 spoken words.

    Measured over 185 rendered episodes: the ones listeners called "rushed"
    had 0-10 breaks per 1000 words; 17-28 read at a calm 136-144 wpm, 0 read at
    163-166 wpm. Pause density - not the TTS provider - was driving pace."""
    words = word_count(strip_ssml(ssml))
    return (ssml.count("<break") / words * 1000.0) if words else 0.0


_NOT_SENTENCE_END = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Prof|Sgt|Lt|Capt|Det|St|Mt|Jr|Sr|vs|etc|approx|[A-Z])|\d)\.$")
_REPAIR_DURATIONS = ("450ms", "700ms", "350ms", "600ms", "500ms", "800ms", "400ms", "650ms")


def _sentence_end_offsets(inner):
    offsets = []
    for match in re.finditer(r"[.!?][\"’”)]*(\s+|$)", inner):
        end = match.end()
        if inner[end:end + 7].startswith("<break"):
            continue
        head = inner[max(0, match.start() - 12):match.start() + 1]
        if _NOT_SENTENCE_END.search(head):
            continue
        offsets.append(end)
    return offsets


def enforce_break_density(ssml, floor, char_budget):
    """Insert breaks at unbroken sentence ends until `floor` per 1000 words is
    met, spread evenly across the script, never exceeding char_budget. Last
    line of defence after the model has been asked (with feedback) and still
    came back thin."""
    match = re.match(r"^\s*<speak>(.*)</speak>\s*$", ssml, re.S)
    if not match:
        return ssml
    inner = match.group(1)
    words = word_count(strip_ssml(ssml))
    missing = int(words * floor / 1000.0 + 0.5) - ssml.count("<break")
    offsets = _sentence_end_offsets(inner)
    if missing <= 0 or not offsets:
        return ssml
    if missing >= len(offsets):
        chosen = offsets
    else:
        step = len(offsets) / float(missing)
        chosen = sorted({offsets[min(int(i * step), len(offsets) - 1)] for i in range(missing)})
    room = char_budget - len(ssml)
    out, prev, used, last = [], 0, 0, None
    for i, pos in enumerate(chosen):
        duration = _REPAIR_DURATIONS[i % len(_REPAIR_DURATIONS)]
        if duration == last:
            duration = _REPAIR_DURATIONS[(i + 1) % len(_REPAIR_DURATIONS)]
        tag = f'<break time="{duration}"/>'
        if used + len(tag) > room:
            break
        out.append(inner[prev:pos])
        out.append(tag)
        prev, used, last = pos, used + len(tag), duration
    out.append(inner[prev:])
    return "<speak>" + "".join(out) + "</speak>"


def parse_break_seconds(tag):
    match = BREAK_TIME_RE.search(tag or "")
    if not match:
        return 0.0
    value, unit = match.groups()
    return float(value) / 1000 if unit == "ms" else float(value)


def split_ssml_for_intro(ssml, intro_seconds, words_per_minute):
    """Split <speak>..</speak> at the break tag nearest intro_seconds of
    narration. Returns (intro_ssml, rest_ssml) or (None, ssml).

    Elapsed time = words / wpm PLUS every break's own declared pause. The
    first version counted words only; pauses only ever ADD time, so the intro
    narration always ran longer than its fixed stills and the engine looped
    the first still back in for ~2 seconds at the seam - on five published
    videos before anyone noticed."""
    words_per_second = words_per_minute / 60.0
    inner = (ssml or "").strip()
    if inner.startswith("<speak>") and inner.endswith("</speak>"):
        inner = inner[len("<speak>"):-len("</speak>")]
    parts = BREAK_TAG_RE.split(inner)
    tags = BREAK_TAG_RE.findall(inner)
    if len(parts) < 3:
        return None, ssml
    elapsed, split_index = 0.0, None
    for i, part in enumerate(parts):
        elapsed += len(part.split()) / words_per_second
        if i < len(tags):
            elapsed += parse_break_seconds(tags[i])
        if elapsed >= intro_seconds:
            split_index = i
            break
    if split_index is None or split_index >= len(parts) - 1:
        return None, ssml
    intro, rest = [], []
    for i in range(len(parts)):
        target = intro if i <= split_index else rest
        target.append(parts[i])
        if i < len(tags):
            target.append(tags[i])
    return "<speak>" + "".join(intro) + "</speak>", "<speak>" + "".join(rest) + "</speak>"


def split_text_for_intro(text, intro_seconds, words_per_minute):
    """Same split for a script WITHOUT SSML: cut at the sentence end where the
    running word count first passes intro_seconds of narration."""
    if (text or "").strip().startswith("<speak>"):
        return split_ssml_for_intro(text, intro_seconds, words_per_minute)
    sentences = split_sentences(text)
    budget = intro_seconds * words_per_minute / 60.0
    words = 0
    for index, sentence in enumerate(sentences):
        words += word_count(sentence)
        if words >= budget:
            if index >= len(sentences) - 1:
                return None, text
            return " ".join(sentences[:index + 1]), " ".join(sentences[index + 1:])
    return None, text


# ------------------------------------------------------------
# scenes
# ------------------------------------------------------------

def split_into_scenes(plain_text, words_per_scene):
    """Ordered scenes of ~words_per_scene words, never cutting a sentence.
    A final remainder shorter than half a scene joins the previous one."""
    sentences = split_sentences(plain_text)
    scenes, current, count = [], [], 0
    for sentence in sentences:
        n = word_count(sentence)
        if current and count + n > words_per_scene:
            scenes.append(" ".join(current))
            current, count = [], 0
        current.append(sentence)
        count += n
    if current:
        if scenes and count < words_per_scene / 2:
            scenes[-1] += " " + " ".join(current)
        else:
            scenes.append(" ".join(current))
    return scenes

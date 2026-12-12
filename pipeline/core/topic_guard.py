"""Topic guard - "we already covered this" protection.

WHY IT EXISTS
Nothing else in a pipeline knows what a video is ABOUT. String checks on
topic names miss the same real event described two different ways, and a
"recent topics" list in a prompt forgets everything older than its window.
On the channels this was built from, that produced real duplicate episodes
(the same air crash twice, the same famous experiment twice, the same missing
person under two spellings of his name).

HOW IT DECIDES
Every new source (research brief, hand-written brief, transcript) is turned
into a real-world identity by one cheap AI call (canonical name, aliases,
"hard keys" that any source about the same event would produce), then checked:

  L1  hard key match          exact key, or keys sharing 2+ distinctive parts
                              with no conflicting year. Free and certain.
  L2  near key                a key one letter off (Puit / Pruitt) is sent to a
                              FOCUSED two-option adjudication - never blocks on
                              similarity alone ("flight 1380" vs "1388" are two
                              different flights and score 0.94).
  L3  adjudicator             one cheap call comparing the subject against the
                              most similar registry entries.

COVERAGE
  "primary"  a full episode. Blocks another primary on the same subject.
  "mention"  one item inside a Top-N. Never blocks - a case mentioned in a
             countdown may still get its own full episode later.
A compilation itself is stored as a primary with EMPTY hard keys (its items
live in member_keys and in their own mention entries), otherwise every item
in a countdown would be blocked from ever getting a full episode.

FAILURE MODE
Fail-closed but not destructive: if the guard cannot decide it raises
TopicGuardError, the calling step logs that file as failed and leaves it where
it was, so the next run retries it. Errors lean towards MISSING a duplicate,
never towards wrongly blocking a new topic.

The registry is plain JSON at channels/<key>/state/topic_registry.json. To
unblock a wrongly blocked topic: python tools/topic_registry.py remove <id>.
"""

import datetime
import difflib
import json
import os
import re
import unicodedata

from core import ai
from core.util import load_json, save_json, move_unique, append_line, now_iso

REGISTRY_VERSION = 1
IDENTIFY_MAX_TOKENS = 700
ADJUDICATE_MAX_TOKENS = 60
IDENTIFY_TEXT_CHARS = 12000
MAX_ADJUDICATION_ENTRIES = 40
KEY_SIMILARITY_SHORTLIST = 0.86
COMPILATION_OVERLAP_BLOCK = 0.6

PRIMARY = "primary"
MENTION = "mention"


class TopicGuardError(RuntimeError):
    """The guard could not decide - treat the file as failed, do not move it."""


# ============================================================
# normalisation and keys
# ============================================================

def _strip_accents(text):
    return "".join(ch for ch in unicodedata.normalize("NFKD", text)
                   if not unicodedata.combining(ch))


def normalize(text):
    if not text:
        return ""
    text = _strip_accents(str(text)).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def slugify(text):
    return normalize(text).replace(" ", "-")


_YEAR_PATTERN = re.compile(r"\b(1[5-9]\d{2}|20\d{2})\b")
_FLIGHT_WORD_PATTERN = re.compile(r"\bflight\s+(?:no\.?\s*)?(\d{1,4})\b", re.IGNORECASE)

_COMPILATION_TITLE_PATTERNS = (
    re.compile(r"^\s*(?:top\s+)?\d{1,2}\s+\S", re.IGNORECASE),
    re.compile(r"\btop\s+\d{1,2}\b", re.IGNORECASE),
    re.compile(r"\b\d{1,2}\s+(?:most|best|worst|biggest|deadliest|strangest|"
               r"craziest|unexplained|famous)\b", re.IGNORECASE),
    re.compile(r"\bcompilation\b|\bfull episodes\b|\bseasons?\s+\d", re.IGNORECASE),
)


def looks_like_compilation_title(title):
    return any(p.search(title or "") for p in _COMPILATION_TITLE_PATTERNS)


COMPILATION_HINT = (
    "\nIMPORTANT HINT: this source is known to be a COMPILATION covering several "
    "separate subjects. Set \"is_compilation\" to true, make \"canonical\" the "
    "compilation's THEME rather than any single item, and list every distinct "
    "item you can identify in \"items\".\n"
)
SINGLE_HINT = (
    "\nIMPORTANT HINT: this source covers ONE single subject. Set "
    "\"is_compilation\" to false and \"items\" to an empty list. Other events "
    "mentioned in passing are background, not the subject.\n"
)


def derive_keys(*texts):
    """Free, deterministic candidate keys. Never block on their own - used only
    to pick adjudication candidates."""
    keys = set()
    joined = " ".join(t for t in texts if t)
    for match in _FLIGHT_WORD_PATTERN.finditer(joined):
        keys.add("flight-%s" % match.group(1))
    for match in _YEAR_PATTERN.finditer(joined):
        keys.add("year-%s" % match.group(1))
    return sorted(keys)


def excerpt(text, limit=None):
    """First two thirds + last third. Cutting only from the start made
    compilations look like single cases (the first 12,000 characters of a
    nine-case source often cover just the first case)."""
    limit = limit or IDENTIFY_TEXT_CHARS
    text = text or ""
    if len(text) <= limit:
        return text
    head = (limit * 2) // 3
    return "%s\n\n[... source truncated in the middle ...]\n\n%s" % (text[:head], text[-(limit - head):])


def key_similarity(left, right):
    return difflib.SequenceMatcher(None, left, right).ratio()


def _key_tokens(key):
    return {t for t in (key or "").split("-") if t}


# Parts that carry no identity on their own. Extend per channel with the
# profile's GUARD_GENERIC_TOKENS.
_GENERIC_KEY_TOKENS = set("""
    flight flights air airline airlines airways aircraft plane crash crashes
    disaster disasters accident incident collision disappearance disappearances
    missing vanished case cases national park mountain lake river forest museum
    theft heist stolen experiment study mission probe the of and a an
""".split())

_KEY_YEAR_TOKEN = re.compile(r"^(?:1[5-9]|20)\d{2}$")


def _years_in(tokens):
    return {t for t in tokens if _KEY_YEAR_TOKEN.match(t)}


def keys_match_by_tokens(left, right, generic=None):
    """Two keys that are not identical but clearly name the same subject:
    at least TWO shared distinctive parts, and no conflicting years."""
    generic = generic or _GENERIC_KEY_TOKENS
    lt, rt = _key_tokens(left), _key_tokens(right)
    ly, ry = _years_in(lt), _years_in(rt)
    if ly and ry and not (ly & ry):
        return False
    shared = (lt & rt) - generic - ly - ry
    return len(shared) >= 2


def keys_are_nested(left, right):
    lt, rt = _key_tokens(left), _key_tokens(right)
    smaller, larger = (lt, rt) if len(lt) <= len(rt) else (rt, lt)
    return len(smaller) >= 2 and smaller <= larger


def _key_set(entry):
    return {slugify(k) for k in entry.get("hard_keys", []) if k}


def near_key_entries(keys, entries, threshold=None):
    threshold = threshold or KEY_SIMILARITY_SHORTLIST
    keys = {k for k in keys if k}
    if not keys:
        return []
    found = []
    for entry in entries:
        entry_keys = _key_set(entry)
        if not entry_keys or (keys & entry_keys):
            continue
        best = 0.0
        for a in keys:
            for b in entry_keys:
                best = max(best, 0.9 if keys_are_nested(a, b) else key_similarity(a, b))
        if best >= threshold:
            found.append((best, entry))
    found.sort(key=lambda pair: pair[0], reverse=True)
    return found


_KEY_YEAR_SUFFIX = re.compile(r"-(?:1[5-9]\d{2}|20\d{2})$")


def stem_keys(keys):
    return {_KEY_YEAR_SUFFIX.sub("", k) for k in keys if k}


# ============================================================
# prompts
# ============================================================

IDENTIFY_PROMPT = """You are a de-duplication indexer for a YouTube channel about {domain}.

Below is one source item - a research brief, a transcript or a narration script. Identify the REAL-WORLD SUBJECT it covers, so that two completely different sources describing the SAME real event, person, case or object produce the SAME identifiers.

Output ONLY a single valid JSON object. No markdown code fence, no prose before or after it.

{{
  "canonical": "one line naming the real subject as precisely as possible - the name it is normally known by, plus the disambiguating details (designator or case name, place, date). Not the source's headline wording.",
  "aliases": ["3 to 6 other names this same subject is commonly known by"],
  "hard_keys": ["1 to 3 lowercase slug identifiers that ANY source about this exact subject would independently produce, built ONLY from the most stable identifiers - an official designator or case name, a registration, the subject person's full name, the named object. EVERY key MUST end with the four-digit year of the event, e.g. 'af-4590-2000', 'gardner-museum-robbery-1990'. Never build a key from headline wording or a generic category. If no year is known, omit it but keep the key just as specific."],
  "entities": {{"designators": ["..."], "names": ["..."], "places": ["..."], "year": 2000}},
  "is_compilation": false,
  "items": [{{"canonical": "...", "hard_keys": ["..."]}}],
  "confidence": "high"
}}

Rules:
- The SOURCE TITLE is authoritative about what the source is mainly about.
- "is_compilation" is true ONLY when the source covers several separate subjects as a list or countdown with comparable weight. Then "canonical" names the THEME and "items" holds one object per subject. Otherwise "items" is an empty list.
- The SOURCE TEXT may be truncated in the middle - read both ends before deciding.
- "year" is the year the real event happened, or null.
- Never invent an identifier the source does not support.
{compilation_hint}
SOURCE TITLE: {title}

SOURCE TEXT:
{text}
"""

ADJUDICATE_PROMPT = """You are a de-duplication checker for a YouTube channel about {domain}. Decide whether a NEW subject is the SAME real-world subject as one this channel has already covered.

ALREADY COVERED:
{registry_block}

NEW SUBJECT:
  canonical: {canonical}
  aliases: {aliases}
  keys: {keys}

Two entries are the SAME subject only when they describe the same real event, case, person or object - even if the wording, angle and source are completely different. Be strict the other way too: a different accident of the same airline, a different disappearance in the same park, a different theft from the same museum, or a different event in the same era is NOT the same subject. A different year is almost always a different subject.

Answer with ONE line and nothing else:
SAME: <id>
or
NEW
"""

NEAR_KEY_ADJUDICATE_PROMPT = """You are a de-duplication checker for a YouTube channel about {domain}.

These records have NEARLY IDENTICAL identifier keys. Either two sources spelled the same name differently, or the identifiers are genuinely different but look alike.

ALREADY COVERED:
{registry_block}

NEW SUBJECT:
  canonical: {canonical}
  aliases: {aliases}
  keys: {keys}

Weigh the DATE and the PLACE most heavily:
- Same date and place, names differing only in spelling (Puit / Pruitt, Michele / Michelle)? SAME.
- Different dates, or genuinely different places? DIFFERENT.
- Identifiers differing by a DIGIT are different things however similar they look: flight 1380 and flight 1388 are two flights. DIFFERENT.

Answer with ONE line and nothing else:
SAME: <id>
or
DIFFERENT
"""


class CheckResult(object):
    """status: "new" | "duplicate" | "mention_overlap"; blocked: do not produce."""

    def __init__(self, status, subject, match=None, reason="", layer="none"):
        self.status = status
        self.subject = subject
        self.match = match
        self.reason = reason
        self.layer = layer

    @property
    def blocked(self):
        return self.status == "duplicate"

    def __repr__(self):
        return "<CheckResult %s layer=%s reason=%r>" % (self.status, self.layer, self.reason)


class TopicGuard(object):

    def __init__(self, channel_name, registry_path, domain, fallback_model=None,
                 extra_generic_tokens=(), verbose=True):
        self.channel = channel_name
        self.registry_path = registry_path
        self.domain = domain
        self.fallback_model = fallback_model
        self.generic_tokens = _GENERIC_KEY_TOKENS | {normalize(t) for t in extra_generic_tokens}
        self.verbose = verbose
        self._data = self._load()

    # ---------- registry ----------

    def _load(self):
        data = load_json(self.registry_path, None)
        if not isinstance(data, dict):
            data = {"version": REGISTRY_VERSION, "channel": self.channel,
                    "next_id": 1, "entries": []}
        data.setdefault("entries", [])
        data.setdefault("next_id", len(data["entries"]) + 1)
        return data

    def save(self):
        save_json(self.registry_path, self._data)

    @property
    def entries(self):
        return self._data["entries"]

    def primaries(self):
        return [e for e in self.entries if e.get("coverage", PRIMARY) == PRIMARY]

    def compilations(self):
        return [e for e in self.entries if e.get("is_compilation")]

    def _log(self, message):
        if self.verbose:
            print(message)

    def _call(self, prompt, max_tokens, label):
        try:
            return ai.call_cheap(prompt, max_tokens, "TOPIC GUARD " + label,
                                 fallback_model=self.fallback_model)
        except Exception as exc:
            raise TopicGuardError(
                "Topic check failed (%s): %s. The file was not processed and will be "
                "retried next run." % (label, exc))

    # ---------- identify ----------

    def identify(self, title, text, force_compilation=None):
        if force_compilation is True:
            hint = COMPILATION_HINT
        elif force_compilation is False:
            hint = SINGLE_HINT
        else:
            hint = COMPILATION_HINT if looks_like_compilation_title(title) else ""
        prompt = IDENTIFY_PROMPT.format(domain=self.domain, title=title or "(none)",
                                        text=excerpt(text), compilation_hint=hint)
        last = None
        for attempt in range(1, 4):
            raw = self._call(prompt, IDENTIFY_MAX_TOKENS, "identify (try %d)" % attempt)
            try:
                subject = ai.parse_json_object(raw)
            except ValueError as exc:
                last = "unparseable JSON: %s" % exc
                continue
            canonical = (subject.get("canonical") or "").strip()
            if not canonical:
                last = "empty canonical"
                continue
            subject["canonical"] = canonical
            subject["aliases"] = [a for a in (subject.get("aliases") or []) if a]
            subject["hard_keys"] = sorted({slugify(k) for k in (subject.get("hard_keys") or []) if k})
            subject["is_compilation"] = bool(subject.get("is_compilation"))
            subject["items"] = subject.get("items") or []
            subject["derived_keys"] = derive_keys(title, canonical, " ".join(subject["aliases"]))
            return subject
        raise TopicGuardError("Topic identification returned no usable JSON: %s" % last)

    # ---------- compare ----------

    def _shortlist(self, subject):
        keys = set(subject["hard_keys"])
        stems = stem_keys(keys)
        derived = set(subject.get("derived_keys", []))
        names = [normalize(subject["canonical"])] + [normalize(a) for a in subject["aliases"]]
        scored = []
        for entry in self.entries:
            entry_keys = _key_set(entry)
            if keys & entry_keys:
                score = 2.0
            elif stems & stem_keys(entry_keys):
                score = 1.8
            elif derived & set(entry.get("derived_keys", []) or []):
                score = 1.5
            else:
                score = 0.0
                variants = [normalize(entry.get("canonical", ""))] + [
                    normalize(a) for a in entry.get("aliases", []) or []]
                for new_name in names:
                    for old_name in variants:
                        if new_name and old_name:
                            score = max(score, difflib.SequenceMatcher(None, new_name, old_name).ratio())
            scored.append((score, entry))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [entry for _, entry in scored[:MAX_ADJUDICATION_ENTRIES]]

    @staticmethod
    def _registry_block(candidates):
        lines = []
        for entry in candidates:
            parts = ["  [%s] %s" % (entry["id"], entry.get("canonical", ""))]
            aliases = ", ".join((entry.get("aliases") or [])[:4])
            if aliases:
                parts.append("also known as: %s" % aliases)
            entities = entry.get("entities") or {}
            if entities.get("year"):
                parts.append("year: %s" % entities["year"])
            places = [p for p in (entities.get("places") or []) if p][:3]
            if places:
                parts.append("place: %s" % ", ".join(places))
            lines.append("  |  ".join(parts))
        return "\n".join(lines)

    def _adjudicate(self, subject, candidates, near_key=False):
        template = NEAR_KEY_ADJUDICATE_PROMPT if near_key else ADJUDICATE_PROMPT
        prompt = template.format(
            domain=self.domain, registry_block=self._registry_block(candidates),
            canonical=subject["canonical"],
            aliases=", ".join(subject.get("aliases") or []) or "(none)",
            keys=", ".join(subject.get("hard_keys") or []) or "(none)")
        answer = self._call(prompt, ADJUDICATE_MAX_TOKENS,
                            "adjudicate-near" if near_key else "adjudicate")
        match = re.search(r"SAME\s*:\s*([A-Za-z0-9_-]+)", answer)
        if not match:
            return None
        wanted = match.group(1).strip()
        return next((e for e in candidates if e["id"] == wanted), None)

    def check(self, title, text, coverage=PRIMARY, subject=None, force_compilation=None):
        if subject is None:
            subject = self.identify(title, text, force_compilation)
        if not self.entries:
            return CheckResult("new", subject)

        # A countdown whose items mostly repeat an earlier countdown's items is
        # the same video again, whatever its theme is called.
        if subject.get("is_compilation") and subject.get("items"):
            items = [{"hard_keys": [slugify(k) for k in item.get("hard_keys", []) if k]}
                     for item in subject["items"]]
            existing, ratio = self.check_compilation_overlap(items)
            if existing is not None:
                return CheckResult("duplicate", subject, existing,
                                   "%.0f%% of its items repeat an earlier countdown" % (ratio * 100),
                                   "compilation_overlap")

        # L1 collects EVERY matching entry and prefers a primary one. Returning
        # the first match was a real hole: a subject first MENTIONED in a
        # countdown and later given a full episode has its key twice, the
        # mention first - so a third source matched the mention, was judged
        # "mention overlap" and was NOT blocked.
        keys = set(subject["hard_keys"])
        hits = []
        for entry in self.entries:
            entry_keys = _key_set(entry)
            shared = keys & entry_keys
            if shared:
                hits.append((entry, "shared identity key: %s" % ", ".join(sorted(shared))))
                continue
            pair = next(((a, b) for a in keys for b in entry_keys
                         if keys_match_by_tokens(a, b, self.generic_tokens)), None)
            if pair:
                hits.append((entry, "identity keys name the same subject: %s / %s" % pair))
        if hits:
            primary = [h for h in hits if h[0].get("coverage", PRIMARY) == PRIMARY]
            entry, reason = (primary or hits)[0]
            return self._verdict(subject, entry, coverage, "hard_key", reason)

        near = near_key_entries(keys, self.entries)
        if near:
            match = self._adjudicate(subject, [e for _, e in near[:5]], near_key=True)
            if match is not None:
                score = next(s for s, e in near if e is match)
                return self._verdict(subject, match, coverage, "near_key",
                                     "near-identical keys (%.2f) confirmed as same subject" % score)

        candidates = self._shortlist(subject)
        if not candidates:
            return CheckResult("new", subject)
        match = self._adjudicate(subject, candidates)
        if match is None:
            return CheckResult("new", subject)
        return self._verdict(subject, match, coverage, "adjudicator", "judged the same real subject")

    @staticmethod
    def _verdict(subject, match, coverage, layer, reason):
        if coverage == PRIMARY and match.get("coverage", PRIMARY) == PRIMARY:
            return CheckResult("duplicate", subject, match, reason, layer)
        return CheckResult("mention_overlap", subject, match,
                           "%s (coverage new=%s / existing=%s - not blocked)"
                           % (reason, coverage, match.get("coverage", PRIMARY)), layer)

    def check_compilation_overlap(self, member_subjects):
        member_keys = set()
        for subject in member_subjects:
            member_keys |= set(subject.get("hard_keys", []))
        if not member_keys:
            return None, 0.0
        best, best_ratio = None, 0.0
        for entry in self.compilations():
            existing = {slugify(k) for k in entry.get("member_keys", []) if k}
            if existing:
                ratio = len(member_keys & existing) / float(len(member_keys))
                if ratio > best_ratio:
                    best, best_ratio = entry, ratio
        if best is not None and best_ratio >= COMPILATION_OVERLAP_BLOCK:
            return best, best_ratio
        return None, best_ratio

    # ---------- register ----------

    def register(self, subject, coverage=PRIMARY, source=None, output=None,
                 member_keys=None, extra=None):
        entry = {
            "id": "%s%04d" % (self._id_prefix(), self._data["next_id"]),
            "canonical": subject["canonical"],
            "aliases": subject.get("aliases", []),
            "hard_keys": subject.get("hard_keys", []),
            "derived_keys": subject.get("derived_keys", []),
            "entities": subject.get("entities", {}),
            "coverage": coverage,
            "is_compilation": bool(subject.get("is_compilation")),
            "member_keys": sorted({slugify(k) for k in (member_keys or []) if k}),
            "source": source, "output": output,
            "video_folder": None, "youtube_url": None,
            "added_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        if extra:
            entry.update(extra)
        self._data["next_id"] += 1
        self.entries.append(entry)
        self.save()
        return entry

    def register_subject(self, subject, source=None, output=None):
        """Single subject -> one primary entry. Compilation -> a primary for the
        compilation (no hard keys of its own) plus a mention per item."""
        if subject.get("is_compilation") and subject.get("items"):
            member_keys = []
            for item in subject["items"]:
                member_keys.extend(item.get("hard_keys", []))
            parent_subject = dict(subject)
            parent_subject["hard_keys"] = []
            parent = self.register(parent_subject, PRIMARY, source, output, member_keys)
            for item in subject["items"]:
                item_subject = {
                    "canonical": item.get("canonical") or "?",
                    "aliases": item.get("aliases", []),
                    "hard_keys": sorted({slugify(k) for k in item.get("hard_keys", []) if k}),
                    "derived_keys": [], "entities": item.get("entities", {}),
                }
                self.register(item_subject, MENTION, source, output,
                              extra={"parent_id": parent["id"]})
            return parent
        return self.register(subject, PRIMARY, source, output)

    def _id_prefix(self):
        initials = "".join(w[0] for w in re.findall(r"[A-Za-z]+", self.channel))[:4]
        return (initials or "ch").lower() + "-"

    def set_output(self, entry_id, output):
        """Step 2 records which script a research-time entry produced, so step 4
        can later attach the upload to it."""
        for entry in self.entries:
            if entry.get("id") == entry_id:
                entry["output"] = output
                self.save()
                return entry
        return None

    # ---------- helpers ----------

    def describe(self, entry):
        bits = [entry["id"], entry.get("canonical", "")]
        if entry.get("youtube_url"):
            bits.append(entry["youtube_url"])
        elif entry.get("output"):
            bits.append("-> %s" % entry["output"])
        return " | ".join(b for b in bits if b)

    def prompt_exclusion_block(self, limit=None):
        """Every covered subject, for research prompts. No 40-item window: a
        window is how old topics quietly came back after 40 videos."""
        pool = self.primaries()
        if limit:
            pool = pool[-limit:]
        if not pool:
            return "(none yet - this is the first video)"
        return "\n".join("- %s" % e.get("canonical", "") for e in pool)

    def summary(self):
        total, primary = len(self.entries), len(self.primaries())
        if total == 0:
            return ("Topic registry: EMPTY. If this channel already has published videos, "
                    "seed it first (python tools/topic_registry.py seed) or the guard "
                    "cannot protect them.")
        return "Topic registry: %d entries (%d full episodes)" % (total, primary)

    def link_output(self, output_filename, video_folder=None, youtube_url=None):
        """Step 4: attach the folder number and URL to the entry that produced
        this script. Informational only; never raises."""
        try:
            stem = os.path.splitext(os.path.basename(output_filename or ""))[0].lower()
            if not stem:
                return None
            for entry in self.entries:
                recorded = entry.get("output")
                if recorded and os.path.splitext(os.path.basename(recorded))[0].lower() == stem:
                    if video_folder is not None:
                        entry["video_folder"] = str(video_folder)
                    if youtube_url:
                        entry["youtube_url"] = youtube_url
                    self.save()
                    return entry
        except Exception as exc:
            print("    (registry not updated, upload unaffected: %s)" % exc)
        return None


# ============================================================
# channel wiring
# ============================================================

def build_guard(channel, fallback_model=None, verbose=True):
    profile = channel.profile
    return TopicGuard(
        channel_name=channel.name,
        registry_path=channel.paths.topic_registry,
        domain=profile.TOPIC_DOMAIN,
        fallback_model=fallback_model,
        extra_generic_tokens=getattr(profile, "GUARD_GENERIC_TOKENS", ()),
        verbose=verbose,
    )


def quarantine_duplicate(channel, guard, filepath, verdict):
    """Moves the source into briefs/duplicate_topic (never deletes it) and logs
    the reason. To undo: move it back and remove the registry entry."""
    match = verdict.match or {}
    print("    SKIPPED - topic already covered")
    if match:
        print("       matches : %s" % guard.describe(match))
    print("       reason  : %s (%s)" % (verdict.reason, verdict.layer))
    append_line(channel.paths.duplicate_log, "%s | %s | new: %s | matches: %s (%s) | layer: %s | %s" % (
        now_iso(), os.path.basename(filepath), verdict.subject.get("canonical", "?"),
        match.get("id", "?"), match.get("canonical", "?"), verdict.layer, verdict.reason))
    return move_unique(filepath, channel.paths.briefs_duplicate)

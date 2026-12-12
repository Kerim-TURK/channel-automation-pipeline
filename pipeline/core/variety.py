"""Cross-video memory, so consecutive videos do not look and sound the same.

The lesson behind it, learned the hard way on three channels: every AI call
is stateless. Random sampling from a bigger pool reduces repetition but never
removes it - a strong option that survives the sample keeps winning, and the
model drifts back to its favourite cliche. Measured on one channel: 13 of the
first 21 thumbnails used the same two banner phrases even after the pool was
grown twice.

What actually worked needs BOTH halves:
  1. keep a rolling record of what recent videos really used and REMOVE
     those options before the model ever sees them, and
  2. list them back to the model as "recently used - do not repeat", because
     it returns to a cliche even when that cliche is simply absent from the
     options it was given.

variety_key() compares SHAPES, not strings: "SIX DAYS LATER" and "SEVEN DAYS
LATER", or "HIS PACK WAS FOUND" and "HER CAMERA WAS FOUND", are the same
thumbnail to a viewer scrolling a grid.

Every history file is safe to delete - it rebuilds, and the only cost is that
the next few videos may repeat something.
"""

import random
import re

from core.util import load_json, save_json

# Spelled-out numbers collapse to "#" like digits do. English is built in;
# add the number words of your narration language here if it is not English.
NUMBER_WORDS = set("""
ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE TWENTY THIRTY
FORTY FIFTY SIXTY SEVENTY EIGHTY NINETY HUNDRED THOUSAND MILLION BILLION
FIRST SECOND THIRD
""".split())

PRONOUNS = set("""
HE SHE THEY HIS HER HERS THEIR THEIRS HIM THEM
""".split())


def variety_key(text):
    if not text:
        return ""
    text = re.sub(r"\[[^\]]*\]", " ", str(text))
    text = re.sub(r"[0-9]+(?:[.,][0-9]+)?", " # ", text)
    text = re.sub(r"[^\w# ]+", " ", text, flags=re.UNICODE)
    words = []
    for word in text.upper().split():
        if word in NUMBER_WORDS:
            word = "#"
        elif word in PRONOUNS:
            word = "*"
        words.append(word)
    return " ".join(words)


class History(object):
    """{field: [values, most recent last]} in one JSON file."""

    def __init__(self, path, avoid_last=None, max_kept=60):
        self.path = path
        self.avoid_last = dict(avoid_last or {})
        self.max_kept = max_kept

    def _load(self):
        data = load_json(self.path, {})
        return data if isinstance(data, dict) else {}

    def values(self, field):
        values = self._load().get(field) or []
        return [v for v in values if isinstance(v, str)]

    def window(self, field, default=5):
        return self.avoid_last.get(field, default)

    def recent_keys(self, field, window=None):
        window = self.window(field) if window is None else window
        if window <= 0:
            return set()
        return {variety_key(v) for v in self.values(field)[-window:] if v}

    def recent_values(self, field, limit=8, window=None):
        """Readable recent values, newest first, one per shape - for the
        explicit do-not-repeat list shown to the model."""
        window = self.window(field) if window is None else window
        seen, out = set(), []
        for value in reversed(self.values(field)[-window:] if window > 0 else []):
            key = variety_key(value)
            if key and key not in seen:
                seen.add(key)
                out.append(value)
            if len(out) >= limit:
                break
        return out

    def record(self, values):
        """values: {field: str}. Never raises - a history problem must never
        cost a finished script or thumbnail."""
        try:
            data = self._load()
            for field, value in values.items():
                if not isinstance(value, str) or not value.strip():
                    continue
                entries = data.get(field) if isinstance(data.get(field), list) else []
                entries.append(value.strip())
                data[field] = entries[-self.max_kept:]
            save_json(self.path, data)
        except Exception as exc:
            print(f"    WARNING: history not saved ({exc}) - repeat protection skipped once.")

    def filter(self, options, field, key_of=lambda o: o, min_left=4):
        """options minus anything whose shape a recent video used. Falls back
        to the full list when too few would remain - variety is desirable,
        having nothing to choose from is not."""
        used = self.recent_keys(field)
        if not used:
            return list(options)
        kept = [o for o in options if variety_key(key_of(o)) not in used]
        return kept if len(kept) >= min_left else list(options)

    def pick(self, options, field, key_of=lambda o: o, record=True, min_left=2):
        """Random pick from options, avoiding recent ones, optionally recorded.
        options may be plain values, or (weight, value) tuples."""
        if not options:
            return None
        weighted = isinstance(options[0], tuple) and len(options[0]) == 2 \
            and isinstance(options[0][0], (int, float))
        if weighted:
            pool = self.filter(options, field, key_of=lambda o: key_of(o[1]), min_left=min_left)
            chosen = random.choices(pool, weights=[o[0] for o in pool], k=1)[0][1]
        else:
            pool = self.filter(options, field, key_of=key_of, min_left=min_left)
            chosen = random.choice(pool)
        if record:
            self.record({field: key_of(chosen)})
        return chosen

    def do_not_repeat_block(self, fields_and_labels):
        """[(field, label)] -> text block for a prompt, or '' when empty."""
        lines = []
        for field, label in fields_and_labels:
            used = self.recent_values(field)
            if used:
                lines.append(f"{label} - recently used on this channel, do NOT reuse "
                             "these or a near variation with a different number, name or pronoun:")
                lines.extend(f"  - {v}" for v in used)
        return "\n".join(lines)

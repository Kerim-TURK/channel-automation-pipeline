"""Seed pools: the curated list of topics a channel opens with.

Two lessons are baked in here.

1. TIERS. A new channel must not open on deep cuts. A rival channel in one of
   the original niches published the right format on a regular schedule and
   got 2-20 views per video - except the one video about a famous subject,
   which did 7x its median. Tier 1 = subjects people already search for.
   pick_unused_seed() always draws from the LOWEST tier that still has unused
   entries, so the first videos are the searchable ones. An entry without a
   tier counts as tier 2, so an un-tiered addition can never jump the queue.

2. MATCH HINT TO HINT. The used-topics ledger stores the seed's own hint text
   next to the title the model wrote. An earlier version compared the model's
   TITLE against the pool's HINT - two strings that are never equal - so
   nothing was ever marked used, while the console still printed "12 left".
   A half-working ledger is more dangerous than a broken one.
"""

import random
import re
from collections import Counter

from core.util import load_json, save_json, now_iso


def load_ledger(path):
    data = load_json(path, [])
    return data if isinstance(data, list) else []


def append_ledger(path, pillar, topic, format_name, hint=None, extra=None):
    ledger = load_ledger(path)
    entry = {"pillar": pillar, "topic": topic, "format": format_name,
             "hint": hint, "added_at": now_iso()}
    if extra:
        entry.update(extra)
    ledger.append(entry)
    save_json(path, ledger)


def used_hints(ledger):
    # Older entries without a "hint" fall back to their topic.
    return {entry.get("hint") or entry.get("topic") for entry in ledger}


def pick_unused_seed(pool, ledger, quiet=False):
    """One unused entry from the lowest tier that still has any, or None when
    the pool is exhausted (the caller then falls back to open discovery)."""
    used = used_hints(ledger)
    available = [entry for entry in pool if entry["hint"] not in used]
    if not available:
        return None
    best_tier = min(entry.get("tier", 2) for entry in available)
    in_tier = [entry for entry in available if entry.get("tier", 2) == best_tier]
    if not quiet:
        print(f"    Seed pool: tier {best_tier} ({len(in_tier)} left in this tier, "
              f"{len(available)} unused overall)")
    return random.choice(in_tier)


def remaining(pool, ledger):
    used = used_hints(ledger)
    return sum(1 for entry in pool if entry["hint"] not in used)


# ------------------------------------------------------------
# pool hygiene (used by tools/check_channel.py)
# ------------------------------------------------------------

_STOP = set("""
a an the of and or to in on at by for with from into over after before during
about as is was were be been this that these those it its their his her how why
what when where who which while top real story famous most one two three four
five first last still never ever case cases video
""".split())


def _tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
            if t not in _STOP and len(t) > 2]


def find_duplicate_seeds(pool, min_shared=3):
    """Pairs of seeds sharing >= min_shared RARE tokens - the signature of two
    entries describing the same subject. Found three such pairs in one real
    pool, all introduced while adding new pillars without scanning the old
    ones. Review each pair by hand; some are genuinely different events."""
    frequency = Counter()
    token_sets = []
    for entry in pool:
        tokens = set(_tokens(entry.get("hint", "")))
        token_sets.append(tokens)
        frequency.update(tokens)
    rare_cutoff = max(2, len(pool) // 20)
    pairs = []
    for i in range(len(pool)):
        for j in range(i + 1, len(pool)):
            shared = {t for t in token_sets[i] & token_sets[j] if frequency[t] <= rare_cutoff}
            if len(shared) >= min_shared:
                pairs.append((pool[i]["hint"], pool[j]["hint"], sorted(shared)))
    return pairs

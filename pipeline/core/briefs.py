"""The research brief file - the contract between step 1 and step 2.

    Pillar: <pillar key, empty for listicles>
    Format: single_story | listicle
    Tier: <1-3, optional>
    Count: <N, listicles only>
    Registry: <topic-guard id, written by step 1>
    Topic: <short name>
    <blank line>
    <the brief body, exactly as the research model wrote it>

Header values are parsed with [ \\t]*([^\\n]*) rather than \\s*(.*): \\s also
matches a newline, so an EMPTY "Pillar:" line (which is what every listicle
writes) used to swallow the next line and become the literal string
"Format: listicle".

You can also write a brief by hand (from your own reading) and drop it into
the briefs folder with the same headers - step 2 checks it against the topic
registry if it carries no Registry: line.
"""

import glob
import os
import re

HEADER_KEYS = ("Pillar", "Format", "Tier", "Count", "Registry", "Topic")


def _header(content, name):
    match = re.search(r"^%s:[ \t]*([^\n]*)$" % re.escape(name), content, re.MULTILINE)
    return match.group(1).strip() if match else None


def read_brief(path):
    with open(path, "r", encoding="utf-8") as handle:
        content = handle.read()
    fmt = _header(content, "Format") or "single_story"
    if fmt not in ("single_story", "listicle"):
        fmt = "single_story"
    tier = _header(content, "Tier")
    count = _header(content, "Count")
    parts = content.split("\n\n", 1)
    body = parts[1].strip() if len(parts) == 2 else content.strip()
    return {
        "path": path,
        "pillar": _header(content, "Pillar") or None,
        "format": fmt,
        "tier": int(tier) if tier and tier.isdigit() else None,
        "count": int(count) if count and count.isdigit() else None,
        "registry_id": _header(content, "Registry") or None,
        "topic": _header(content, "Topic") or os.path.splitext(os.path.basename(path))[0],
        "body": body,
    }


def write_brief(path, pillar, fmt, topic, body, tier=None, count=None, registry_id=None):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(f"Pillar: {pillar or ''}\n")
        handle.write(f"Format: {fmt}\n")
        if tier:
            handle.write(f"Tier: {tier}\n")
        if count:
            handle.write(f"Count: {count}\n")
        if registry_id:
            handle.write(f"Registry: {registry_id}\n")
        handle.write(f"Topic: {topic}\n\n")
        handle.write(body.strip() + "\n")
    return path


def list_briefs(folder):
    files = [f for f in glob.glob(os.path.join(folder, "*.txt"))
             if os.path.basename(f).lower() not in ("failed_log.txt", "duplicate_log.txt")]

    def sort_key(path):
        match = re.match(r"^(\d+)_", os.path.basename(path))
        return int(match.group(1)) if match else 10 ** 9
    return sorted(files, key=sort_key)


def next_index(*folders):
    numbers = [0]
    for folder in folders:
        for path in glob.glob(os.path.join(folder, "*.txt")):
            match = re.match(r"^(\d+)_", os.path.basename(path))
            if match:
                numbers.append(int(match.group(1)))
    return max(numbers) + 1


def parse_topic_name(text):
    match = re.search(r"^Topic:[ \t]*([^\n]+)$", text, re.MULTILINE)
    return match.group(1).strip() if match else None


def validate_brief(text, fmt, profile_label, min_sources):
    """None when the brief is usable, else a short reason (fed back into the
    retry prompt)."""
    if not re.search(r"^Topic:[ \t]*\S", text, re.MULTILINE):
        return "missing the 'Topic:' line"
    if not re.search(r"^%s:[ \t]*\S" % re.escape(profile_label), text, re.MULTILINE):
        return f"missing the '{profile_label}:' line"
    if fmt == "listicle":
        if "Items:" not in text:
            return "missing the 'Items:' section"
        items = len(re.findall(r"^Item \d+:", text, re.MULTILINE))
        if items < 3:
            return f"only {items} items (need at least 3)"
    else:
        if "Key facts:" not in text:
            return "missing the 'Key facts:' section"
        bullets = len(re.findall(r"^-\s+\S", text, re.MULTILINE))
        if bullets < 6:
            return f"only {bullets} fact bullets (need at least 6)"
    # Cheap check against a model writing plausible source names from memory
    # instead of actually using its search tool.
    if "Sources consulted:" not in text:
        return "missing the 'Sources consulted:' section"
    urls = len(re.findall(r"https?://\S+", text.split("Sources consulted:", 1)[1]))
    if urls < min_sources:
        return (f"only {urls} real source URLs (need at least {min_sources}) - "
                "the model may not have actually searched")
    return None


def named_objects(body):
    """Entries under 'Named objects for imagery:' - exact proper nouns the
    visual step can search archives for."""
    match = re.search(r"Named objects for imagery:\s*\n(.*?)(?:\n\s*\n|\nSources consulted:|\Z)",
                      body, re.S)
    if not match:
        return []
    return [line.strip()[1:].strip() for line in match.group(1).splitlines()
            if line.strip().startswith("-")]

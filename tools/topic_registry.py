"""Look after a channel's topic registry (the "we already covered this" memory).

    python tools/topic_registry.py list   --channel my_channel [--grep vasa] [--mentions]
    python tools/topic_registry.py audit  --channel my_channel [--deep]
    python tools/topic_registry.py remove --channel my_channel ex-0012
    python tools/topic_registry.py seed   --channel my_channel --briefs
    python tools/topic_registry.py seed   --channel my_channel --youtube
    python tools/topic_registry.py seed   --channel my_channel --titles published_titles.txt

SEED - fill the registry from what already exists. The guard can only block
what the registry knows; a channel that already has videos and starts with an
EMPTY registry will happily make every one of them again. Sources:
  --briefs   every brief in briefs/ and briefs/completed not registered yet
  --youtube  every video already on the channel (title + description), read
             with the upload login - catches videos made before this pipeline
  --titles   a text file, one published title per line
Re-runnable: a source that is already registered is skipped, so a seed that
stops half way continues where it left off. --dry-run shows what would be
added (the AI identification calls still run; the registry is not touched).
A subject that turns out to be in the registry TWICE is still added, marked
"duplicate_of", so `audit` can show you the pair.

AUDIT - find entries that clash. By default only the free, certain layers
(marked archive repeats, a shared identity key, keys naming the same subject,
a shared key stem once the year is dropped). --deep also asks the cheap model:
near-identical keys as a focused two-option question (this is how one real
case under two spellings - Puit / Pruitt - was caught after a 103-candidate
list missed it), then each entry against its most similar others.
Canonical-name similarity is deliberately NOT used: in a niche where every
name has the same shape ("<Airline> Flight <N>, <place>, <date>") unrelated
entries score 0.80 - a trial produced 61 "clashes", 59 of them false.

REMOVE - takes an entry (and a compilation's item entries) out, so that
subject can be produced again. Use it when the guard wrongly blocked a topic.
"""

import argparse
import os
import re

import _bootstrap  # noqa: F401
from core import ai
from core import youtube as yt
from core.briefs import list_briefs, read_brief
from core.channel import add_channel_argument, resolve_channel
from core.topic_guard import (PRIMARY, TopicGuardError, build_guard, keys_match_by_tokens, near_key_entries,
                              slugify, stem_keys)
from core.util import ask_yes_no, setup_console

DESCRIPTION_CHARS = 4000


def keys_of(entry):
    return {slugify(k) for k in entry.get("hard_keys", []) if k}


def describe(entry):
    bits = [entry["id"], "[%s]" % entry.get("coverage", PRIMARY)]
    if entry.get("video_folder"):
        bits.append("folder %s" % entry["video_folder"])
    bits.append(entry.get("canonical", ""))
    if entry.get("youtube_url"):
        bits.append(entry["youtube_url"])
    elif entry.get("source"):
        bits.append("<- %s" % entry["source"])
    return " | ".join(b for b in bits if b)


# ============================================================
# list / remove
# ============================================================

def cmd_list(guard, args):
    entries = guard.entries if args.mentions else guard.primaries()
    if args.grep:
        needle = args.grep.lower()
        entries = [e for e in entries if needle in describe(e).lower()
                   or any(needle in k for k in keys_of(e))]
    for entry in entries:
        print(describe(entry))
        if args.keys:
            print("      keys: %s" % (", ".join(sorted(keys_of(entry))) or "(none)"))
    print("\n%d shown | %s" % (len(entries), guard.summary()))


def cmd_remove(guard, args):
    victim = next((e for e in guard.entries if e["id"] == args.id), None)
    if victim is None:
        raise SystemExit("No entry %s" % args.id)
    children = [e for e in guard.entries if e.get("parent_id") == args.id]
    print(describe(victim))
    if children:
        print("  + %d item entries of this compilation" % len(children))
    if not args.yes and not ask_yes_no("Remove it, so this subject can be produced again? (y/N): "):
        return
    gone = {args.id} | {e["id"] for e in children}
    guard._data["entries"] = [e for e in guard.entries if e["id"] not in gone]
    guard.save()
    print("Removed %d entr%s. %s" % (len(gone), "y" if len(gone) == 1 else "ies", guard.summary()))


# ============================================================
# audit
# ============================================================

def find_certain(guard, pool):
    by_id = {e["id"]: e for e in guard.entries}
    found, seen = [], set()

    def add(left, right, reason):
        pair = tuple(sorted((left["id"], right["id"])))
        if pair not in seen:
            seen.add(pair)
            found.append((left, right, reason))

    for entry in pool:
        other = by_id.get(entry.get("duplicate_of"))
        if other is not None:
            add(other, entry, "marked as an archive repeat while seeding")
    for i, left in enumerate(pool):
        for right in pool[i + 1:]:
            lk, rk = keys_of(left), keys_of(right)
            shared = lk & rk
            if shared:
                add(left, right, "shared identity key: %s" % ", ".join(sorted(shared)))
                continue
            pair = next(((a, b) for a in lk for b in rk
                         if keys_match_by_tokens(a, b, guard.generic_tokens)), None)
            if pair:
                add(left, right, "identity keys name the same subject: %s / %s" % pair)
                continue
            stems = stem_keys(lk) & stem_keys(rk)
            if stems:
                add(left, right, "shared key stem: %s" % ", ".join(sorted(stems)))
    return found, seen


def find_deep(guard, pool, seen):
    found = []
    checked = 0
    for index, entry in enumerate(pool):
        for score, other in near_key_entries(keys_of(entry), pool[index + 1:])[:3]:
            pair = tuple(sorted((entry["id"], other["id"])))
            if pair in seen:
                continue
            seen.add(pair)
            checked += 1
            if guard._adjudicate(entry, [other], near_key=True) is not None:
                found.append((other, entry, "near-identical keys (%.2f), judged the same subject" % score))
    print("  (%d near-key pairs asked)" % checked)
    pool_ids = {e["id"] for e in pool}
    for index, entry in enumerate(pool, 1):
        candidates = [e for e in guard._shortlist(entry) if e["id"] != entry["id"] and e["id"] in pool_ids]
        if not candidates:
            continue
        print("  adjudicating %d/%d: %s" % (index, len(pool), entry["id"]))
        match = guard._adjudicate(entry, candidates)
        if match is None:
            continue
        pair = tuple(sorted((entry["id"], match["id"])))
        if pair not in seen:
            seen.add(pair)
            found.append((match, entry, "the adjudicator judged them the same subject"))
    return found


def cmd_audit(guard, args):
    pool = guard.entries if args.include_mentions else guard.primaries()
    print(guard.summary())
    found, seen = find_certain(guard, pool)
    if args.deep:
        found += find_deep(guard, pool, seen)
    if not found:
        print("No clashes found." + ("" if args.deep else " (--deep also asks the model about lookalikes)"))
        return
    print("\n%d clash(es):\n" % len(found))
    for number, (left, right, reason) in enumerate(found, 1):
        print("%d) %s\n     A: %s\n     B: %s\n" % (number, reason, describe(left), describe(right)))
    print("If a pair really is one subject produced twice, nothing needs fixing in the registry -\n"
          "it is protecting the subject either way. If the guard wrongly blocked something,\n"
          "use: python tools/topic_registry.py remove --channel %s <id>" % args.channel_key)


# ============================================================
# seed
# ============================================================

class Seeder(object):

    def __init__(self, guard, dry_run=False, limit=None):
        self.guard = guard
        self.dry_run = dry_run
        self.limit = limit
        self.sources = {e.get("source") for e in guard.entries if e.get("source")}
        self.ids = {e["id"] for e in guard.entries}
        self.added = self.skipped = 0
        self.repeats, self.failed = [], []

    def full(self):
        return self.limit is not None and self.added >= self.limit

    def _repeat_of(self, subject):
        if subject.get("is_compilation") and subject.get("items"):
            items = [{"hard_keys": [slugify(k) for k in i.get("hard_keys", []) if k]} for i in subject["items"]]
            return self.guard.check_compilation_overlap(items)[0]
        keys = set(subject.get("hard_keys") or [])
        return next((e for e in self.guard.primaries() if keys & keys_of(e)), None) if keys else None

    def add(self, title, text, source, force_compilation=None, extra=None):
        if source in self.sources:
            self.skipped += 1
            return
        if self.full():
            return
        print("  %s" % source)
        try:
            subject = self.guard.identify(title, text, force_compilation)
        except TopicGuardError as exc:
            self.failed.append((source, str(exc)))
            print("    ! not identified: %s" % exc)
            return
        repeat = self._repeat_of(subject)
        print("    + %s%s" % (subject["canonical"], "   (COMPILATION)" if subject.get("is_compilation") else ""))
        print("      keys: %s" % (", ".join(subject["hard_keys"]) or "(none)"))
        if repeat is not None:
            print("    ! ALREADY IN THE REGISTRY as %s (%s)" % (repeat["id"], repeat.get("canonical", "")))
            self.repeats.append((source, repeat["id"], repeat.get("canonical", "")))
        self.added += 1
        self.sources.add(source)
        if self.dry_run:
            return
        entry = self.guard.register_subject(subject, source=source)
        updates = dict(extra or {})
        if repeat is not None:
            updates["duplicate_of"] = repeat["id"]
        if updates:
            entry.update(updates)
            self.guard.save()

    def from_briefs(self, channel):
        paths = [p for folder in (channel.paths.briefs_done, channel.paths.briefs)
                 if os.path.isdir(folder) for p in list_briefs(folder)]
        print("\nBriefs: %d file(s)" % len(paths))
        for path in paths:
            brief = read_brief(path)
            if brief["registry_id"] in self.ids:
                self.skipped += 1
                continue
            self.add(brief["topic"], brief["body"], os.path.basename(path),
                     force_compilation=brief["format"] == "listicle")
            if self.full():
                return

    def from_youtube(self, channel):
        youtube = yt.get_service(channel.paths.client_secret, channel.paths.token)
        print("\nReading the uploads of: %s" % (yt.channel_title(youtube) or "?"))
        items = youtube.channels().list(part="contentDetails", mine=True).execute().get("items", [])
        if not items:
            raise SystemExit("This login has no YouTube channel.")
        uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids, token = [], None
        while True:
            response = youtube.playlistItems().list(part="contentDetails", playlistId=uploads,
                                                    maxResults=50, pageToken=token).execute()
            ids += [i["contentDetails"]["videoId"] for i in response.get("items", [])]
            token = response.get("nextPageToken")
            if not token:
                break
        print("%d video(s) on the channel" % len(ids))
        for i in range(0, len(ids), 50):
            response = youtube.videos().list(part="snippet", id=",".join(ids[i:i + 50])).execute()
            for video in response.get("items", []):
                snippet = video["snippet"]
                url = "https://youtu.be/%s" % video["id"]
                text = "%s\n\n%s" % (snippet["title"], (snippet.get("description") or "")[:DESCRIPTION_CHARS])
                self.add(snippet["title"], text, "youtube:%s" % video["id"], extra={"youtube_url": url})
                if self.full():
                    return

    def from_titles(self, path):
        with open(path, "r", encoding="utf-8") as handle:
            titles = [line.strip() for line in handle if line.strip() and not line.startswith("#")]
        print("\nTitles: %d line(s)" % len(titles))
        for title in titles:
            self.add(title, title, "title:%s" % re.sub(r"\s+", " ", title)[:120])
            if self.full():
                return

    def report(self):
        print("\n" + "-" * 70)
        print("added   : %d%s" % (self.added, "  (DRY RUN - nothing written)" if self.dry_run else ""))
        print("skipped : %d (already registered)" % self.skipped)
        print("repeats : %d subject(s) that were already in the registry" % len(self.repeats))
        for source, other, canonical in self.repeats:
            print("    %s -> %s (%s)" % (source, other, canonical))
        print("failed  : %d" % len(self.failed))
        for source, error in self.failed:
            print("    %s -> %s" % (source, error))
        print(self.guard.summary())


def cmd_seed(guard, channel, args):
    if not (args.briefs or args.youtube or args.titles):
        raise SystemExit("Pick at least one source: --briefs, --youtube or --titles FILE")
    seeder = Seeder(guard, args.dry_run, args.limit)
    if args.briefs:
        seeder.from_briefs(channel)
    if args.youtube and not seeder.full():
        seeder.from_youtube(channel)
    if args.titles and not seeder.full():
        seeder.from_titles(args.titles)
    seeder.report()


def main():
    setup_console()
    parser = argparse.ArgumentParser(description="Topic registry tools")
    sub = parser.add_subparsers(dest="command", required=True)
    p_list = sub.add_parser("list", help="show entries")
    p_list.add_argument("--grep", help="only entries containing this text")
    p_list.add_argument("--mentions", action="store_true", help="include countdown items")
    p_list.add_argument("--keys", action="store_true", help="print identity keys too")
    p_audit = sub.add_parser("audit", help="find clashing entries")
    p_audit.add_argument("--deep", action="store_true", help="also ask the cheap model (costs a little)")
    p_audit.add_argument("--include-mentions", action="store_true")
    p_remove = sub.add_parser("remove", help="remove an entry so the subject can be made again")
    p_remove.add_argument("id")
    p_remove.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    p_seed = sub.add_parser("seed", help="fill the registry from existing material")
    p_seed.add_argument("--briefs", action="store_true")
    p_seed.add_argument("--youtube", action="store_true")
    p_seed.add_argument("--titles", metavar="FILE")
    p_seed.add_argument("--dry-run", action="store_true")
    p_seed.add_argument("--limit", type=int, help="add at most this many (for a test)")
    p_seed.add_argument("--model", help="fallback model key if the cheap model is unavailable")
    for p in (p_list, p_audit, p_remove, p_seed):
        add_channel_argument(p)
    args = parser.parse_args()

    channel = resolve_channel(args.channel)
    args.channel_key = channel.key
    fallback = ai.model_by_key(args.model) if getattr(args, "model", None) else None
    if args.command in ("audit", "seed"):
        ai.set_usage_log(channel.paths.usage_log)
    guard = build_guard(channel, fallback_model=fallback, verbose=False)
    if args.command == "list":
        cmd_list(guard, args)
    elif args.command == "audit":
        cmd_audit(guard, args)
    elif args.command == "remove":
        cmd_remove(guard, args)
    else:
        cmd_seed(guard, channel, args)


if __name__ == "__main__":
    main()

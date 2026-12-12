"""Step 1 - RESEARCH: pick a subject and write a sourced research brief.

    python 1_research_topics.py                      (asks everything)
    python 1_research_topics.py --channel my_channel --model 0 --count 3

What it does per brief:
  * picks the subject - the next unused SEED (lowest tier first), a Top-N
    theme (LISTICLE_CHANCE), or, once the pools run dry, open discovery inside
    a random pillar;
  * researches it with LIVE WEB SEARCH (OpenAI web_search restricted to the
    profile's RELIABLE_DOMAINS at API level, or Gemini grounding) and rejects
    briefs with fewer than MIN_SOURCE_URLS real URLs - the cheap tell of a
    model reciting from memory instead of searching;
  * checks the subject against the channel's topic registry (the topic guard)
    BEFORE anything expensive happens, and registers it.

Why research instead of rewriting other creators' transcripts: YouTube's
inauthentic-content rules target exactly that, and a brief built from real
sources is also what makes the no-invented-facts rule in step 2 enforceable.
"""

import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pipeline_config as cfg
from core import ai, briefs, prompts, seeds
from core.channel import base_parser, resolve_channel
from core.topic_guard import TopicGuardError, build_guard
from core.util import ask_int, banner, clean_filename, setup_console


class NoTopicsLeft(RuntimeError):
    pass


def pick_pillar(profile):
    key = random.choice(list(profile.PILLARS))
    return key, profile.PILLARS[key]


def pick_category(profile):
    if not profile.CATEGORIES:
        return None, None
    keys = list(profile.CATEGORIES)
    weights = [profile.CATEGORIES[k][0] for k in keys]
    key = random.choices(keys, weights=weights, k=1)[0]
    return key, profile.CATEGORIES[key][1]


def choose_assignment(profile, ledger):
    """What to research next: (format, pillar_key, tier, count, seed_hint, kind, prompt_kwargs)."""
    listicle = bool(profile.LISTICLE_SEEDS or profile.OPEN_DISCOVERY_WHEN_SEEDS_RUN_OUT) \
        and random.random() < float(profile.LISTICLE_CHANCE or 0)
    if listicle:
        seed = seeds.pick_unused_seed(profile.LISTICLE_SEEDS, ledger) if profile.LISTICLE_SEEDS else None
        if seed or profile.OPEN_DISCOVERY_WHEN_SEEDS_RUN_OUT:
            count = (seed or {}).get("count") or random.choice([5, 5, 5, 3])
            if seed:
                hint = seed["hint"]
            else:
                _, label = pick_category(profile)
                hint = f"a Top {count} countdown about {label or random.choice(list(profile.PILLARS.values()))['label']}"
            return dict(format="listicle", pillar=None, tier=(seed or {}).get("tier"),
                        count=count, seed_hint=(seed or {}).get("hint"),
                        kind="listicle", topic_hint=hint)
    seed = seeds.pick_unused_seed(profile.SEED_TOPICS, ledger)
    if seed:
        return dict(format="single_story", pillar=seed["pillar"], tier=seed.get("tier"),
                    count=None, seed_hint=seed["hint"], kind="seeded", topic_hint=seed["hint"])
    if not profile.OPEN_DISCOVERY_WHEN_SEEDS_RUN_OUT:
        raise NoTopicsLeft("every seed topic is used and open discovery is switched off - add seeds")
    pillar_key, _ = pick_pillar(profile)
    _, label = pick_category(profile)
    return dict(format="single_story", pillar=pillar_key, tier=None, count=None,
                seed_hint=None, kind="open", topic_hint=None, category_label=label)


def research_one(channel, model, guard):
    profile = channel.profile
    for _seed_attempt in range(5):
        ledger = seeds.load_ledger(channel.paths.used_topics)
        job = choose_assignment(profile, ledger)
        pillar = profile.PILLARS.get(job["pillar"]) if job["pillar"] else None
        base_prompt = prompts.research_prompt(
            profile, job["kind"], topic_hint=job["topic_hint"], pillar=pillar, count=job["count"],
            used_topics=guard.prompt_exclusion_block(), category_label=job.get("category_label"))
        prompt = base_prompt
        print(f"    Format: {job['format']} | pillar: {job['pillar'] or '-'} | "
              f"{'seed' if job['seed_hint'] else 'open discovery'}"
              + (f" | tier {job['tier']}" if job["tier"] else ""))
        last_issue = None
        for attempt in range(1, 4):
            text = ai.clean_fences(ai.call_search(model, prompt, f"RESEARCH (try {attempt})",
                                                  profile.RELIABLE_DOMAINS, profile.RESEARCH_MAX_TOKENS))
            issue = briefs.validate_brief(text, job["format"], profile.BRIEF_PROFILE_LABEL,
                                          profile.MIN_SOURCE_URLS)
            if issue:
                last_issue = issue
                print(f"    RESEARCH - brief rejected: {issue}")
                prompt = base_prompt + (f"\n\nYOUR PREVIOUS ANSWER WAS REJECTED: {issue}. "
                                        "Use your web search tool and follow the output format exactly.")
                time.sleep(3)
                continue
            topic = briefs.parse_topic_name(text)
            verdict = guard.check(title=topic, text=text, force_compilation=(job["format"] == "listicle"))
            if verdict.blocked:
                matched = (verdict.match or {}).get("canonical", "?")
                print(f"    RESEARCH - {topic!r} is already covered as {matched!r} ({verdict.layer})")
                if job["seed_hint"]:
                    # A seed whose subject the channel already has (for example
                    # from a hand-written brief): burn it and take the next seed.
                    seeds.append_ledger(channel.paths.used_topics, job["pillar"], topic, job["format"],
                                        hint=job["seed_hint"], extra={"skipped": "already covered"})
                    break
                last_issue = f"repeat of {matched}"
                prompt = base_prompt + (f"\n\nIMPORTANT: your previous answer proposed \"{topic}\", which "
                                        f"this channel ALREADY covered as \"{matched}\". Propose a completely "
                                        "different subject - not another angle on the same event.")
                continue
            return job, topic, text, verdict
        else:
            raise RuntimeError(f"research failed -> {last_issue}")
    raise RuntimeError("five seeds in a row turned out to be already covered - check the registry and seed pool")


def main():
    setup_console()
    parser = base_parser("Step 1: research topics into briefs")
    parser.add_argument("--model", help="model menu number (0 = auto chain)")
    parser.add_argument("--count", type=int, help="how many new briefs")
    args = parser.parse_args()

    channel = resolve_channel(args.channel)
    channel.ensure_folders()
    profile = channel.profile
    ai.set_usage_log(channel.paths.usage_log)
    banner(f"{channel.name.upper()} - STEP 1: RESEARCH (live web search)")

    ledger = seeds.load_ledger(channel.paths.used_topics)
    print(f"Unused seeds: {seeds.remaining(profile.SEED_TOPICS, ledger)} single stories, "
          f"{seeds.remaining(profile.LISTICLE_SEEDS, ledger)} countdowns")

    model = ai.resolve_model(args.model, "WHICH MODEL FOR RESEARCH? (needs live web search)", allow_auto=True)
    count = args.count if args.count else ask_int("\nHow many new topics to research?: ")
    guard = build_guard(channel, fallback_model=model if model["provider"] != "auto" else None)
    print("\n" + guard.summary())

    done = failed = streak = 0
    for i in range(count):
        index = briefs.next_index(channel.paths.briefs, channel.paths.briefs_done,
                                  channel.paths.briefs_duplicate, channel.paths.briefs_skipped)
        print(f"\n[{i + 1}/{count}] brief #{index:03d}")
        try:
            job, topic, text, verdict = research_one(channel, model, guard)
            entry = guard.register_subject(verdict.subject, source=f"{index:03d}_{clean_filename(topic)}.txt")
            path = os.path.join(channel.paths.briefs, f"{index:03d}_{clean_filename(topic)}.txt")
            briefs.write_brief(path, job["pillar"], job["format"], topic, text,
                               tier=job["tier"], count=job["count"], registry_id=entry["id"])
            seeds.append_ledger(channel.paths.used_topics, job["pillar"], topic, job["format"],
                                hint=job["seed_hint"])
            print(f"    Topic   : {topic}")
            print(f"    Subject : {verdict.subject['canonical']} -> registry {entry['id']}")
            print(f"    Saved   : {os.path.basename(path)}")
            done += 1
            streak = 0
        except (NoTopicsLeft, KeyboardInterrupt) as exc:
            print(f"    STOP: {exc}")
            break
        except (TopicGuardError, Exception) as exc:
            print(f"    FAILED: {exc}")
            failed += 1
            streak += 1
            if streak >= cfg.CONSECUTIVE_FAILURE_LIMIT_TEXT:
                print(f"\n{streak} failures in a row - usually a key, model id or search-tool problem. Stopping.")
                break
        time.sleep(2)

    banner("DONE")
    print(f"Succeeded: {done}   Failed: {failed}")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()

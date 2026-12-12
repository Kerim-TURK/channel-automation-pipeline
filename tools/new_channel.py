"""Create a new channel folder from an existing one (default: the example).

    python tools/new_channel.py my_channel --name "My Channel Name"
    python tools/new_channel.py space_two --from my_space_channel

Copies profile.py and settings.json ONLY - never the state (topic registry,
histories, ledgers) and never the YouTube credentials. A new channel starts
with a clean memory and needs its own Google OAuth client.

Then REWRITE the content in the new profile.py - every pillar, seed, pool and
rule. Cloning a channel and changing only its name is exactly how leftovers
reach production: on the original channels, a freshly cloned channel read an
English subscribe line in the middle of a Turkish narration, printed the old
channel's name on its thumbnails, and prefixed "museum" onto every stock
search of a psychology channel ("museum sunrise over hills").
"""

import argparse
import os
import re
import shutil

import _bootstrap  # noqa: F401
import pipeline_config as cfg
from core.channel import list_channels


def main():
    parser = argparse.ArgumentParser(description="Scaffold a new channel folder")
    parser.add_argument("key", help="folder name: lowercase letters, digits and underscores")
    parser.add_argument("--name", help="the channel's display name (CHANNEL_NAME)")
    parser.add_argument("--from", dest="source", default="example_history", help="channel to copy from")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z0-9_]+", args.key):
        raise SystemExit("Use lowercase letters, digits and underscores for the key.")
    if args.source not in list_channels():
        raise SystemExit(f"Unknown source channel {args.source!r}. Available: {', '.join(list_channels())}")
    target = os.path.join(cfg.CHANNELS_DIR, args.key)
    if os.path.exists(target):
        raise SystemExit(f"{target} already exists.")

    source = os.path.join(cfg.CHANNELS_DIR, args.source)
    os.makedirs(os.path.join(target, "state"))
    shutil.copy2(os.path.join(source, "settings.json"), os.path.join(target, "settings.json"))
    profile = open(os.path.join(source, "profile.py"), encoding="utf-8").read()
    if args.name:
        profile = re.sub(r'^CHANNEL_NAME = .*$', f'CHANNEL_NAME = {args.name!r}', profile, count=1, flags=re.M)
    header = ("# NEW CHANNEL - copied from '%s'. Rewrite EVERY content block below for this\n"
              "# channel before the first run, then: python tools/check_channel.py --channel %s\n\n"
              % (args.source, args.key))
    open(os.path.join(target, "profile.py"), "w", encoding="utf-8").write(header + profile)

    print(f"Created {target}")
    print("Next:")
    print(f"  1. Rewrite channels/{args.key}/profile.py for the new niche (all of it).")
    print(f"  2. Edit channels/{args.key}/settings.json (voice, visual source, music).")
    print(f"  3. python tools/check_channel.py --channel {args.key}")
    print("  4. For uploads: a NEW youtube_client_secret.json from the Google account of this channel.")


if __name__ == "__main__":
    main()

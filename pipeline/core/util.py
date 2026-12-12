"""Small helpers used by every step: console encoding, file names, safe moves,
JSON state files, interactive questions."""

import datetime
import json
import os
import re
import shutil
import sys
import tempfile


def setup_console():
    """Windows' default console code page cannot print emoji or many non-Latin
    letters. Without this, printing a real YouTube title can raise
    UnicodeEncodeError and a perfectly good file gets filed as FAILED."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def now_iso():
    return datetime.datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------
# file names and moves
# ------------------------------------------------------------

def clean_filename(name, max_len=150):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(name or ""))
    name = re.sub(r"\s+", " ", name).strip().rstrip(".")
    return name[:max_len].strip() or "untitled"


def unique_path(folder, filename):
    """folder/filename, or folder/'name (2).ext' if that already exists."""
    base, ext = os.path.splitext(filename)
    candidate = os.path.join(folder, filename)
    counter = 2
    while os.path.exists(candidate):
        candidate = os.path.join(folder, f"{base} ({counter}){ext}")
        counter += 1
    return candidate


def move_unique(src, dest_folder):
    """Moves src into dest_folder without ever overwriting. Returns the new path."""
    os.makedirs(dest_folder, exist_ok=True)
    dest = unique_path(dest_folder, os.path.basename(src))
    shutil.move(src, dest)
    return dest


def remove_quietly(path, what="temporary file"):
    """Deletes a file we no longer need and never fails the run over it.

    A real episode was lost to this once: the finished video had rendered
    fine, but the raw file underneath was open in a media player, Windows
    refused the delete (WinError 32), and the exception took down everything
    after it - the video was perfect and sitting on disk the whole time. A
    leftover file is a tidiness problem; an exception here is a lost render."""
    if not path or not os.path.exists(path):
        return True
    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
        return True
    except OSError as exc:
        print(f"    WARNING: could not delete {what} ({exc.__class__.__name__}), "
              f"left in place -> {os.path.basename(path)}")
        return False


def append_line(path, line):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line.rstrip("\n") + "\n")


# ------------------------------------------------------------
# JSON state files - atomic write, forgiving read
# ------------------------------------------------------------

def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    """Write to a temp file and rename over the target, so a crash mid-write
    can never leave a half-written (unparseable) state file behind."""
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


# ------------------------------------------------------------
# interactive questions (every one of them can be skipped with a CLI flag)
# ------------------------------------------------------------

def ask_int(prompt, minimum=1):
    while True:
        raw = input(prompt).strip()
        if raw.isdigit() and int(raw) >= minimum:
            return int(raw)
        print(f"Enter a whole number >= {minimum}.")


def ask_count_or_all(prompt, available):
    """Returns an int between 1 and available. Enter / 'all' = everything."""
    while True:
        raw = input(prompt).strip().lower()
        if raw in ("", "all"):
            return available
        if raw.isdigit() and int(raw) > 0:
            return min(int(raw), available)
        print("Enter a number, or press Enter for all.")


def ask_yes_no(prompt, default=False):
    while True:
        raw = input(prompt).strip().lower()
        if raw == "":
            return default
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        print("Answer y or n.")


def parse_count(value, available):
    """--count value -> int. 'all' or None -> available."""
    if value in (None, "", "all"):
        return available
    count = int(value)
    return max(0, min(count, available)) if available is not None else count


def shutdown_computer(seconds=60):
    """Scheduled, not immediate, so there is a window to cancel a mistake."""
    print("\n" + "=" * 60)
    print(f"THE COMPUTER WILL SHUT DOWN IN {seconds} SECONDS")
    if os.name == "nt":
        print("To cancel, run this in any terminal: shutdown /a")
        os.system(f"shutdown /s /t {int(seconds)}")
    else:
        print("To cancel: sudo shutdown -c")
        os.system(f"shutdown -h +{max(1, int(seconds) // 60)}")
    print("=" * 60)


def banner(title):
    print("\n" + "=" * 70)
    print(f"   {title}")
    print("=" * 70)

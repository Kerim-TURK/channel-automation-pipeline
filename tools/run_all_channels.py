"""Run the full pipeline for several channels IN PARALLEL, fully unattended.

    python tools/run_all_channels.py --count 2 --research-model 0 --script-model 3
    python tools/run_all_channels.py --channels a,b --count 1 --no-upload --shutdown

Every channel runs pipeline/0_run_pipeline.py with explicit flags (never
answers piped into prompts - that shifted silently when a step gained a
question), and writes its own log to logs/<channel>.log, because several
pipelines printing to one console is unreadable.

Parallel rendering is safe with the engine in this repo: concurrent renders
used to share ONE temporary audio file and randomly cut each other's sound
off mid-video (fixed in engine/app/services/video.py, _get_temp_audio_dir).
If you ever swap in a different engine build, check that fix is in it.
"""

import argparse
import os
import subprocess
import sys
import time

import _bootstrap  # noqa: F401
import pipeline_config as cfg
from core.channel import list_channels
from core.util import shutdown_computer

LOG_DIR = os.path.join(cfg.REPO_ROOT, "logs")


def main():
    parser = argparse.ArgumentParser(description="Run several channels in parallel")
    parser.add_argument("--channels", help="comma-separated keys (default: all)")
    parser.add_argument("--count", default="1", help="videos per channel")
    parser.add_argument("--research-count", type=int, default=None,
                        help="new briefs per channel (default: same as --count; 0 = skip research)")
    parser.add_argument("--research-model", default="0")
    parser.add_argument("--script-model", required=True)
    parser.add_argument("--no-upload", action="store_true")
    parser.add_argument("--shutdown", action="store_true")
    args = parser.parse_args()

    keys = args.channels.split(",") if args.channels else list_channels()
    unknown = [k for k in keys if k not in list_channels()]
    if unknown:
        raise SystemExit(f"Unknown channels: {unknown}")
    research = args.research_count if args.research_count is not None else int(args.count)
    os.makedirs(LOG_DIR, exist_ok=True)

    procs = {}
    for key in keys:
        command = [sys.executable, os.path.join(cfg.PIPELINE_DIR, "0_run_pipeline.py"),
                   "--channel", key, "--research-count", str(research),
                   "--research-model", args.research_model, "--script-model", args.script_model,
                   "--count", str(args.count), "--no-shutdown",
                   "--no-upload" if args.no_upload else "--upload"]
        log = open(os.path.join(LOG_DIR, f"{key}.log"), "w", encoding="utf-8", errors="replace")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        procs[key] = (subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, cwd=cfg.PIPELINE_DIR, env=env), log)
        print(f"started {key} (log: logs/{key}.log)")

    remaining = set(procs)
    while remaining:
        time.sleep(10)
        for key in list(remaining):
            proc, log = procs[key]
            if proc.poll() is not None:
                log.close()
                print(f"finished {key}: {'OK' if proc.returncode == 0 else f'exit {proc.returncode}'}")
                remaining.discard(key)
    if args.shutdown:
        shutdown_computer()


if __name__ == "__main__":
    main()

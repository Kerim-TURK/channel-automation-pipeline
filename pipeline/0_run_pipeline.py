"""Runs all four steps for ONE channel, asking every question up front.

    python 0_run_pipeline.py
    python 0_run_pipeline.py --channel my_channel --research-model 0 --research-count 3 \\
        --script-model 2 --count 3 --upload --shutdown        (fully unattended)

Each step is started with explicit command-line flags - never by feeding
answers into its prompts through stdin. The stdin approach broke silently on
the original channels whenever a step gained or reordered a question: the
answers shifted one slot and every later question got the wrong answer.
Flags cannot shift. With every flag given, nothing is asked at all, so this
also works from Windows Task Scheduler.
"""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import ai
from core.channel import base_parser, resolve_channel
from core.util import ask_int, ask_yes_no, banner, setup_console, shutdown_computer

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = {
    1: ("Research", "1_research_topics.py"),
    2: ("Scripts", "2_generate_script_from_brief.py"),
    3: ("Videos", "3_generate_video_from_script.py"),
    4: ("Upload", "4_upload_to_youtube.py"),
}


def run(step, flags):
    title, script = STEPS[step]
    print("\n" + "#" * 70 + f"\n# STEP {step}/4: {title}\n" + "#" * 70 + "\n", flush=True)
    return subprocess.run([sys.executable, os.path.join(HERE, script)] + flags, cwd=HERE).returncode


def main():
    setup_console()
    parser = base_parser("Run steps 1-4 for one channel")
    parser.add_argument("--research-model")
    parser.add_argument("--research-count", type=int, help="new briefs to research (0 = skip step 1)")
    parser.add_argument("--script-model")
    parser.add_argument("--count", help="scripts/videos/uploads to process ('all' allowed)")
    parser.add_argument("--upload", dest="upload", action="store_true", default=None)
    parser.add_argument("--no-upload", dest="upload", action="store_false")
    parser.add_argument("--shutdown", action="store_true", default=None)
    parser.add_argument("--no-shutdown", dest="shutdown", action="store_false")
    args = parser.parse_args()

    channel = resolve_channel(args.channel)
    banner(f"{channel.name.upper()} - FULL PIPELINE")
    print("All questions first; then the four steps run on their own.")

    research_count = args.research_count
    if research_count is None:
        research_count = ask_int("\nSTEP 1 - how many NEW topics to research? (0 = skip): ", minimum=0)
    research_model = None
    if research_count:
        research_model = args.research_model or ai.ask_model(
            "STEP 1 - which model researches? (needs web search)", allow_auto=True)["key"]
    script_model = args.script_model or ai.ask_model("STEP 2 - which model writes the scripts?")["key"]
    count = args.count or (input("\nSTEPS 2-4 - how many to process? (Enter = all): ").strip() or "all")
    upload = args.upload if args.upload is not None else ask_yes_no("\nUpload to YouTube at the end? (Y/n): ", True)
    shutdown = args.shutdown if args.shutdown is not None else ask_yes_no(
        "Shut the computer down when everything is finished? (y/N): ")

    base = ["--channel", channel.key]
    results = {}
    if research_count:
        results[1] = run(1, base + ["--model", str(research_model), "--count", str(research_count)])
    results[2] = run(2, base + ["--model", str(script_model), "--count", str(count)])
    results[3] = run(3, base + ["--count", str(count), "--no-shutdown"])
    if upload:
        results[4] = run(4, base + ["--count", str(count)])

    banner("PIPELINE SUMMARY")
    for step, code in results.items():
        print(f"  Step {step} ({STEPS[step][0]}): {'OK' if code == 0 else f'finished with errors (exit {code})'}")
    if shutdown:
        shutdown_computer()


if __name__ == "__main__":
    main()

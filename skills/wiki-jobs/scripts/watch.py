#!/usr/bin/env python3
"""Change detector for the ingest-pending job. Standard library only.

  python3 <skills>/wiki-jobs/scripts/watch.py --state <file>

For schedulers that rerun the agent only when a script's output changes (Hermes cron
monitor mode). Run it every few minutes from the wiki root (or set $BRAIN_WIKI_PATH).

- Files waiting (lint.py --pending): prints the queue and the current hour. The output
  changes when a new file lands in raw/, and again every hour while anything still waits
  (a run that was skipped, hit the 10-file cap, or left a file with a secret in the queue).
- Queue empty, or the wiki busy (.agents/run.lock younger than 2 hours): repeats its last
  output, so finishing the queue or a running job never triggers a run.

<file> keeps the last output between runs; keep it outside the wiki folder.
Exit 1 when the queue can't be read (the scheduler reports an error, not a change).
"""
import argparse, datetime, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
LINT = os.path.join(HERE, "..", "..", "wiki-lint", "scripts", "lint.py")
STALE_AFTER = datetime.timedelta(hours=2)  # same as lock.py


def busy(root):
    try:
        with open(os.path.join(root, ".agents", "run.lock"), encoding="utf-8") as f:
            since = datetime.datetime.fromisoformat(json.load(f)["since"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return datetime.datetime.now().astimezone() - since < STALE_AFTER


def main():
    ap = argparse.ArgumentParser(description="Change detector for the ingest-pending job.")
    ap.add_argument("--state", required=True, help="file that keeps the last output, outside the wiki folder")
    state = os.path.expanduser(ap.parse_args().state)

    r = subprocess.run([sys.executable, LINT, "--pending"], capture_output=True, text=True)
    if r.returncode:
        sys.stderr.write(r.stderr or r.stdout or "lint.py --pending failed\n")
        return 1
    root = os.environ.get("BRAIN_WIKI_PATH", "").strip() or os.getcwd()
    queue = [line for line in r.stdout.splitlines() if line.startswith("raw/")]

    try:
        with open(state, encoding="utf-8") as f:
            last = f.read()
    except OSError:
        last = "queue empty\n"

    if not queue or busy(os.path.expanduser(root)):
        out = last
    else:
        out = "\n".join(queue) + "\n%d file(s) waiting, hour %s\n" % (
            len(queue), datetime.datetime.now().strftime("%Y-%m-%d %H:00"))
        if out != last:
            os.makedirs(os.path.dirname(os.path.abspath(state)), exist_ok=True)
            with open(state, "w", encoding="utf-8") as f:
                f.write(out)
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

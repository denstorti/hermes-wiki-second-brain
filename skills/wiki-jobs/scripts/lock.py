#!/usr/bin/env python3
"""One-writer lock for background wiki jobs. Standard library only.

  python3 <skills>/wiki-jobs/scripts/lock.py acquire --by "<agent>" --job <name>
  python3 <skills>/wiki-jobs/scripts/lock.py release --by "<agent>"
  python3 <skills>/wiki-jobs/scripts/lock.py status

acquire  exit 0 = you hold the lock; exit 3 = someone else holds it (their details are printed), skip this run.
         A lock older than 2 hours is treated as abandoned and taken over (said so in the output).
release  exit 0 = released; exit 4 = the lock belongs to someone else, left alone.

Run it from the wiki root (or set $BRAIN_WIKI_PATH). The lock is <wiki root>/.agents/run.lock, a small JSON file. It syncs with the folder (Drive, iCloud), so it also stops two
machines running at once, within the sync delay.
"""
import datetime, json, os, sys

STALE_AFTER = datetime.timedelta(hours=2)


PROG = "lock"


def find_root(start):
    """The wiki root: $BRAIN_WIKI_PATH, else the nearest folder holding AGENTS.md and wiki/ above
    the current directory, else above this script (the old in-repo .agents/skills layout)."""
    def ok(d):
        return os.path.isfile(os.path.join(d, "AGENTS.md")) and os.path.isdir(os.path.join(d, "wiki"))
    env = os.environ.get("BRAIN_WIKI_PATH", "").strip()
    if env:
        env = os.path.abspath(os.path.expanduser(env))
        if ok(env):
            return env
        sys.exit("%s: $BRAIN_WIKI_PATH=%s has no AGENTS.md and wiki/" % (PROG, env))
    for base in (os.getcwd(), start):
        d = os.path.abspath(base)
        while True:
            if ok(d):
                return d
            if d == os.path.dirname(d):
                break
            d = os.path.dirname(d)
    sys.exit("%s: can't find the wiki root. Run from the 2nd_Brain folder or set $BRAIN_WIKI_PATH." % PROG)


LOCK = os.path.join(find_root(os.path.dirname(os.path.abspath(__file__))), ".agents", "run.lock")


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv[:-1] else default


def now():
    return datetime.datetime.now().astimezone()


def read():
    try:
        with open(LOCK, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    held = read()

    if cmd == "status":
        print(json.dumps(held) if held else "free")
        return 0

    by = arg("--by", os.environ.get("WIKI_AGENT", "unknown"))

    if cmd == "acquire":
        if held:
            age = now() - datetime.datetime.fromisoformat(held["since"])
            if age < STALE_AFTER and held.get("by") != by:
                print(f"held by {held['by']} for job {held.get('job')} since {held['since']}: skip this run")
                return 3
            if age >= STALE_AFTER:
                print(f"taking over a stale lock from {held['by']} (job {held.get('job')}, since {held['since']})")
        os.makedirs(os.path.dirname(LOCK), exist_ok=True)
        with open(LOCK, "w", encoding="utf-8") as f:
            json.dump({"by": by, "job": arg("--job", "unknown"), "since": now().isoformat(timespec="seconds")}, f)
        print("acquired")
        return 0

    if cmd == "release":
        if held and held.get("by") != by:
            print(f"not released: held by {held['by']}, not {by}")
            return 4
        if held:
            os.remove(LOCK)
        print("released")
        return 0

    sys.exit(f"lock: unknown command {cmd!r} (use acquire, release or status)")


if __name__ == "__main__":
    sys.exit(main())

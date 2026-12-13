#!/usr/bin/env python3
"""One-writer lock for background wiki jobs. Standard library only.

  python3 <skills>/wiki-jobs/scripts/lock.py acquire --by "<agent>" --job <name>
  python3 <skills>/wiki-jobs/scripts/lock.py release --by "<agent>" --job <name>
  python3 <skills>/wiki-jobs/scripts/lock.py status

The owner is the agent name, the job and the machine (hostname) together. Two jobs that share an agent
name, or two machines that share a label, no longer count as the same owner.

acquire  exit 0 = you hold the lock (also when this same agent, job and machine already held it: refreshed);
         exit 3 = someone else holds it (their details are printed), skip this run.
         A lock older than 2 hours is treated as abandoned and taken over (said so in the output).
release  exit 0 = released; exit 4 = the lock belongs to someone else (another agent, job or machine), left alone.
         Without --job, only the agent name and machine are checked (older callers).

Run it from the wiki root (or set $BRAIN_WIKI_PATH). The lock is <wiki root>/.agents/run.lock, a small JSON file. It syncs with the folder (Drive, iCloud), so it also stops two
machines running at once, within the sync delay.
"""
import datetime, json, os, socket, sys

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


def host():
    return socket.gethostname().split(".")[0] or "unknown"


def same_owner(held, by, job, me):
    """True when the lock belongs to this agent on this machine (and this job, when one is given).
    Locks written before the host field existed match on the agent name alone."""
    if held.get("by") != by:
        return False
    if held.get("host") not in (None, me):
        return False
    return job is None or held.get("job") == job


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
    me = host()

    if cmd == "acquire":
        job = arg("--job", "unknown")
        if held:
            age = now() - datetime.datetime.fromisoformat(held["since"])
            if age >= STALE_AFTER:
                print(f"taking over a stale lock from {held['by']} (job {held.get('job')}, since {held['since']})")
            elif not same_owner(held, by, job, me):
                print(f"held by {held['by']} on {held.get('host', '?')} for job {held.get('job')} "
                      f"since {held['since']}: skip this run")
                return 3
        os.makedirs(os.path.dirname(LOCK), exist_ok=True)
        with open(LOCK, "w", encoding="utf-8") as f:
            json.dump({"by": by, "job": job, "host": me, "since": now().isoformat(timespec="seconds")}, f)
        print("acquired")
        return 0

    if cmd == "release":
        if held and not same_owner(held, by, arg("--job"), me):
            print(f"not released: held by {held['by']} on {held.get('host', '?')} for job {held.get('job')}")
            return 4
        if held:
            os.remove(LOCK)
        print("released")
        return 0

    sys.exit(f"lock: unknown command {cmd!r} (use acquire, release or status)")


if __name__ == "__main__":
    sys.exit(main())

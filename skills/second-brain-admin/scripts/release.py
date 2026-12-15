#!/usr/bin/env python3
"""Cut a GitHub release of the second-brain repo with a semver bump. Standard library + git + gh.

  python3 release.py plan
  python3 release.py publish <major|minor|patch|current> --title "<short title>" --notes-file <file> [--dry-run]

Run from anywhere inside a clone of denstorti/hermes-wiki-second-brain, with a Python that has pytest.

plan     Read-only: last release tag, manifest version, commits since the tag, and the version
         each bump level would give. Use it to pick the level.
publish  Preflight (on main, clean, in sync with origin, manifests agree, tests and validators
         pass), then: set the new version in plugin.yaml, .claude-plugin/plugin.json, openclaw.plugin.json and package.json, commit
         "Release X.Y.Z: <title>", tag X.Y.Z (no "v" prefix, like earlier tags), push both, build
         dist/second-brain-claude.zip and create the GitHub release with it attached. The notes
         file is the release body; a "Changes since" compare link is appended.
         `current` releases the manifest version as it is (it must be newer than the last tag).
         --dry-run runs the preflight and prints the plan without changing anything.

Bumps start from the newer of the last tag and the manifest version.
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile

REPO_SLUG = "denstorti/hermes-wiki-second-brain"
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def sh(*cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        sys.exit("release: %s failed:\n%s" % (" ".join(cmd), (r.stderr or r.stdout).strip()))
    return r.stdout.strip()


def parse(v):
    m = SEMVER.match(v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def fmt(t):
    return "%d.%d.%d" % t


def bump(v, level):
    major, minor, patch = v
    if level == "major":
        return (major + 1, 0, 0)
    if level == "minor":
        return (major, minor + 1, 0)
    if level == "patch":
        return (major, minor, patch + 1)
    raise ValueError(level)


def repo_root():
    root = sh("git", "rev-parse", "--show-toplevel")
    if not os.path.isfile(os.path.join(root, "plugin.yaml")) or not os.path.isdir(os.path.join(root, ".claude-plugin")):
        sys.exit("release: %s isn't the second-brain repo (no plugin.yaml / .claude-plugin)" % root)
    return root


# JSON manifests that carry the version next to plugin.yaml (Claude, OpenClaw and its npm package).
JSON_MANIFESTS = (os.path.join(".claude-plugin", "plugin.json"), "openclaw.plugin.json", "package.json")


def manifest_versions(root):
    """(plugin.yaml version, the JSON manifests' version if they all agree, else a 'a/b' mismatch string)."""
    yaml_v = re.search(r"^version:\s*(\S+)", open(os.path.join(root, "plugin.yaml")).read(), re.M).group(1)
    found = [json.load(open(os.path.join(root, m)))["version"] for m in JSON_MANIFESTS if os.path.isfile(os.path.join(root, m))]
    return yaml_v, (found[0] if len(set(found)) == 1 else "/".join(found))


def set_version(root, new):
    p = os.path.join(root, "plugin.yaml")
    text = open(p).read()
    open(p, "w").write(re.sub(r"^version:\s*\S+", "version: " + new, text, count=1, flags=re.M))
    for manifest in JSON_MANIFESTS:
        p = os.path.join(root, manifest)
        if os.path.isfile(p):
            text = open(p).read()
            open(p, "w").write(re.sub(r'("version"\s*:\s*")[^"]+(")', r"\g<1>%s\g<2>" % new, text, count=1))


def last_tag(root):
    tags = [t for t in sh("git", "tag", "-l", cwd=root).split() if parse(t)]
    return max(tags, key=parse) if tags else None


def commits_since(root, tag):
    rng = "%s..HEAD" % tag if tag else "HEAD"
    out = sh("git", "log", "--reverse", "--format=%h %s", rng, cwd=root)
    return [line for line in out.splitlines() if line and not re.match(r"^\w+ Release \d+\.\d+\.\d+", line)]


def state(root):
    yaml_v, json_v = manifest_versions(root)
    tag = last_tag(root)
    base = max([v for v in (parse(tag), parse(yaml_v)) if v] or [(0, 0, 0)])
    return yaml_v, json_v, tag, base


def cmd_plan(root):
    yaml_v, json_v, tag, base = state(root)
    print("last release tag: %s" % (tag or "none"))
    print("manifest version: plugin.yaml %s, plugin.json %s%s" % (yaml_v, json_v, "" if yaml_v == json_v else "  <- MISMATCH"))
    commits = commits_since(root, tag)
    print("commits since %s: %d" % (tag or "the start", len(commits)))
    for c in commits:
        print("  " + c)
    print("next version: " + ", ".join("%s %s" % (lv, fmt(bump(base, lv))) for lv in ("patch", "minor", "major")))
    if parse(yaml_v) and (not tag or parse(yaml_v) > parse(tag)):
        print("current: %s (manifest already ahead of the last tag)" % yaml_v)
    return 0


def preflight(root, python):
    branch = sh("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=root)
    if branch != "main":
        sys.exit("release: on branch %s; release from main" % branch)
    if sh("git", "status", "--porcelain", cwd=root):
        sys.exit("release: the working tree has uncommitted changes; commit or stash them first")
    sh("git", "fetch", "--tags", "--quiet", "origin", cwd=root)
    if sh("git", "rev-parse", "HEAD", cwd=root) != sh("git", "rev-parse", "origin/main", cwd=root):
        sys.exit("release: main and origin/main differ; pull or push first")
    yaml_v, json_v = manifest_versions(root)
    if yaml_v != json_v:
        sys.exit("release: plugin.yaml (%s) and the JSON manifests (%s) disagree; fix that first" % (yaml_v, json_v))
    if not shutil.which("gh"):
        sys.exit("release: the gh CLI isn't installed")
    # Not `gh auth status`: it exits 1 when any stored account is stale, even if the active one works.
    print("gh: logged in as " + sh("gh", "api", "user", "-q", ".login"))
    r = subprocess.run([python, "-m", "pytest", "tests", "-q"], cwd=root, capture_output=True, text=True)
    if r.returncode:
        sys.exit("release: tests failed (or pytest missing for %s):\n%s" % (python, (r.stdout + r.stderr)[-3000:]))
    print("tests: " + (r.stdout.strip().splitlines() or ["passed"])[-1])
    for tool in ("hermes", "claude"):
        if shutil.which(tool):
            r = subprocess.run([tool, "plugin" if tool == "claude" else "plugins", "validate", "."], cwd=root,
                               capture_output=True, text=True)
            if r.returncode:
                sys.exit("release: %s validate failed:\n%s" % (tool, (r.stdout + r.stderr)[-3000:]))
            print("%s validate: passed" % tool)


def cmd_publish(root, a):
    notes = open(a.notes_file, encoding="utf-8").read().strip()
    if not notes:
        sys.exit("release: the notes file is empty")
    preflight(root, a.python)
    yaml_v, _, tag, base = state(root)
    if a.level == "current":
        new = yaml_v
        if tag and parse(new) <= parse(tag):
            sys.exit("release: manifest version %s isn't newer than the last tag %s; pick patch, minor or major" % (new, tag))
    else:
        new = fmt(bump(base, a.level))
    if new in sh("git", "tag", "-l", cwd=root).split():
        sys.exit("release: tag %s already exists" % new)
    commits = commits_since(root, tag)
    if not commits:
        sys.exit("release: nothing to release since %s" % tag)
    title = "%s: %s" % (new, a.title)
    if tag:
        notes += "\n\nChanges since %s: https://github.com/%s/compare/%s...%s\n" % (tag, REPO_SLUG, tag, new)
    print("release %s (%s from %s, last tag %s), %d commit(s)" % (title, a.level, fmt(base), tag or "none", len(commits)))
    if a.dry_run:
        print("--- notes ---\n" + notes + "\n--- dry run: nothing changed ---")
        return 0

    if new != yaml_v:
        set_version(root, new)
        sh("git", "commit", "-q", "-am", "Release " + title, cwd=root)
    sh("git", "tag", "-a", new, "-m", title, cwd=root)
    sh("git", "push", "-q", "origin", "main", new, cwd=root)
    sh("bash", "scripts/build-claude-zip.sh", cwd=root)
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(notes)
    url = sh("gh", "release", "create", new, "dist/second-brain-claude.zip", "--repo", REPO_SLUG,
             "--title", title, "--notes-file", f.name, "--verify-tag", cwd=root)
    os.unlink(f.name)
    print("released: " + url)
    return 0


def main():
    ap = argparse.ArgumentParser(description="Cut a GitHub release of the second-brain repo with a semver bump.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan", help="read-only: last tag, commits since, candidate versions")
    p = sub.add_parser("publish", help="bump, tag, push and create the GitHub release")
    p.add_argument("level", choices=["major", "minor", "patch", "current"])
    p.add_argument("--title", required=True, help="short title, shown after the version")
    p.add_argument("--notes-file", required=True, help="markdown release notes")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--python", default=sys.executable, help="Python with pytest, for the tests (default: this one)")
    a = ap.parse_args()
    root = repo_root()
    return cmd_plan(root) if a.cmd == "plan" else cmd_publish(root, a)


if __name__ == "__main__":
    sys.exit(main())

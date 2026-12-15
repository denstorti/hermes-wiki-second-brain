"""Tests for the wiki helpers and bundled scripts. Run: python3 -m pytest tests -q"""
import datetime as dt
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("brain_wiki", REPO / "wiki.py")
wiki = importlib.util.module_from_spec(spec)
sys.modules["brain_wiki"] = wiki          # dataclasses look the module up while exec runs
spec.loader.exec_module(wiki)


@pytest.fixture()
def root(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# test wiki\n")
    w = tmp_path / "wiki"
    (w / "people").mkdir(parents=True)
    (w / "projects").mkdir()
    (tmp_path / "raw").mkdir()
    (w / "index.md").write_text("# Index\n- [Alex](people/alex-example.md): friend\n")
    (w / "people" / "alex-example.md").write_text(
        "---\ntype: person\n---\n# Alex Example\nA friend from the running club.\n\n## Events\n"
        "- Piano recital booked for Tue 15 Dec 2026 (src: raw/a.md)\n\n## Facts\n- Likes hiking (src: raw/a.md)\n"
    )
    (w / "projects" / "garden-watering.md").write_text(
        "# Garden watering\nDrip system for the back garden.\n\n## Plan\n- Buy a timer, fix the leak (src: raw/b.md)\n"
    )
    return tmp_path


def test_resolve_root_from_env(root, monkeypatch):
    monkeypatch.setenv(wiki.ENV_VAR, str(root))
    assert wiki.resolve_root() == root
    assert wiki.resolve_root(str(root / "nope")) is None


def test_search_finds_sections(root):
    hits = wiki.WikiIndex(root).search("Alex's recital", limit=3)
    assert hits and hits[0]["path"] == "wiki/people/alex-example.md"
    assert hits[0]["section"] == "Events"
    assert "Piano recital" in hits[0]["excerpt"]


def test_strict_gate_skips_unrelated(root):
    idx = wiki.WikiIndex(root)
    assert idx.search("fix this bug in my React component", strict=True) == []
    assert idx.search("thanks, looks good", strict=True) == []
    assert idx.search("what's the plan for the garden watering", strict=True)
    assert all(h["path"] != "wiki/index.md" for h in idx.search("Alex", strict=True))


def test_index_refreshes_on_change(root):
    idx = wiki.WikiIndex(root)
    assert not idx.search("kayak")
    p = root / "wiki" / "projects" / "kayak.md"
    p.write_text("# Kayak trip\nPaddle the Hawkesbury in January 2027.\n")
    assert idx.search("kayak")[0]["path"] == "wiki/projects/kayak.md"


def test_capture_never_overwrites(root):
    now = dt.datetime(2026, 12, 11, 19, 5).astimezone()
    a = wiki.capture(root, "Dentist moved", "- moved to March", by="test", now=now)
    b = wiki.capture(root, "Dentist moved", "- again", by="test", about=["health"], now=now)
    assert a.name == "2026-12-11-1905-dentist-moved.md"
    assert b.name == "2026-12-11-1905-dentist-moved-2.md"
    text = b.read_text()
    assert "type: inbox-note" in text and "about: [health]" in text and "# Dentist moved" in text


@pytest.mark.parametrize("script,args", [
    ("skills/wiki-lint/scripts/lint.py", ["--pending"]),
    ("skills/wiki-jobs/scripts/lock.py", ["status"]),
])
def test_scripts_find_root_from_cwd_and_env(root, tmp_path_factory, script, args):
    cmd = [sys.executable, str(REPO / script), *args]
    env = {k: v for k, v in os.environ.items() if k != "BRAIN_WIKI_PATH"}
    assert subprocess.run(cmd, cwd=root / "wiki", env=env, capture_output=True).returncode == 0
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    r = subprocess.run(cmd, cwd=elsewhere, env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "wiki root" in r.stderr
    env["BRAIN_WIKI_PATH"] = str(root)
    assert subprocess.run(cmd, cwd=elsewhere, env=env, capture_output=True).returncode == 0


def _load_plugin():
    name = "second_brain_plugin"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "__init__.py",
                                                  submodule_search_locations=[str(REPO)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_hook_hint_recall_and_dedupe(root, monkeypatch):
    plugin = _load_plugin()
    monkeypatch.setenv("BRAIN_WIKI_PATH", str(root))
    first = plugin._on_pre_llm_call(session_id="s1", user_message="When is Alex's piano recital?",
                                    is_first_turn=True)["context"]
    assert "<second-brain>" in first and "<second-brain-recall>" in first and "Piano recital" in first
    # same excerpt is not injected twice in one session; no hint after the first turn
    assert plugin._on_pre_llm_call(session_id="s1", user_message="Alex piano recital again") is None
    # unrelated message in a new session: only the hint on its first turn, nothing after
    assert "<second-brain-recall>" not in plugin._on_pre_llm_call(
        session_id="s2", user_message="fix my React bug", is_first_turn=True)["context"]
    assert plugin._on_pre_llm_call(session_id="s2", user_message="fix my React bug") is None
    # cron runs skip recall by default
    assert plugin._on_pre_llm_call(session_id="s3", user_message="Alex recital", platform="cron",
                                   is_first_turn=True) is None


def test_capture_tool_writes_inbox(root, monkeypatch):
    plugin = _load_plugin()
    monkeypatch.setenv("BRAIN_WIKI_PATH", str(root))
    import json
    out = json.loads(plugin.wiki_capture({"title": "Kayak booked", "note": "- Booked for Sat 9 Jan 2027",
                                          "about": ["kayak"]}))
    saved = Path(out["saved"])
    assert saved.parent == root / "raw" / "inbox" and "Booked for Sat 9 Jan 2027" in saved.read_text()
    assert "error" in json.loads(plugin.wiki_capture({"title": "", "note": "x"}))


def test_claude_hook(root, tmp_path_factory):
    import json, uuid
    script = REPO / "scripts" / "claude_hook.py"
    env = {**os.environ, "BRAIN_WIKI_PATH": str(root)}
    sid = uuid.uuid4().hex

    def run(mode, payload, env=env):
        r = subprocess.run([sys.executable, str(script), mode], input=json.dumps(payload), env=env,
                           capture_output=True, text=True)
        assert r.returncode == 0
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else None

    assert "2nd Brain" in run("session-start", {})["additionalContext"]
    out = run("prompt", {"session_id": sid, "prompt": "When is Alex's piano recital?"})
    assert out["hookEventName"] == "UserPromptSubmit" and "Piano recital" in out["additionalContext"]
    assert run("prompt", {"session_id": sid, "prompt": "Alex piano recital"}) is None   # once per session
    assert run("prompt", {"session_id": sid, "prompt": "fix my React bug"}) is None
    missing = {**os.environ, "BRAIN_WIKI_PATH": str(tmp_path_factory.mktemp("none"))}
    assert run("prompt", {"prompt": "Alex recital"}, env=missing) is None
    assert run("session-start", {}, env=missing) is None


def _lint(root):
    r = subprocess.run([sys.executable, str(REPO / "skills/wiki-lint/scripts/lint.py"), "--no-log"],
                       cwd=root, capture_output=True, text=True)
    return r.stdout


def _doc(kind="plan", project="garden-watering", status="active"):
    return (f"---\ntype: doc\nkind: {kind}\nproject: {project}\nstatus: {status}\nupdated: 2026-12-13\n---\n"
            "# Drip plan\n\n## Tasks\n- Install the timer on the tap and run each zone for ten minutes\n")


def test_lint_accepts_project_documents(root):
    """A doc page in wiki/projects/<project>/ needs no per-line citations."""
    plans = root / "wiki" / "projects" / "garden-watering" / "plans"
    plans.mkdir(parents=True)
    (plans / "drip.md").write_text(_doc())
    with open(root / "wiki" / "index.md", "a") as f:
        f.write("- [Garden](projects/garden-watering.md): drip\n- [Drip plan](projects/garden-watering/plans/drip.md): plan\n")
    out = _lint(root)
    assert "drip.md" not in out, out


@pytest.mark.parametrize("where,text,problem", [
    ("topics/drip.md", _doc(), "doc pages belong in wiki/projects/"),
    ("projects/garden-watering/plans/drip.md", _doc(kind="essay"), "doc kind must be one of"),
    ("projects/garden-watering/plans/drip.md", _doc(project="kayak"), "doc project must be 'garden-watering'"),
    ("projects/garden-watering/plans/drip.md", _doc(status="wip"), "doc status must be one of"),
    ("projects/kayak/plans/drip.md", _doc(project="kayak"), "no summary page projects/kayak.md"),
])
def test_lint_flags_misplaced_project_documents(root, where, text, problem):
    page = root / "wiki" / where
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text)
    out = _lint(root)
    assert f"ERROR   wiki/{where}: {problem}" in out, out


def test_skill_descriptions_have_no_tags():
    import re
    for f in (REPO / "skills").glob("*/SKILL.md"):
        fm = re.search(r"\A---\n(.*?)\n---", f.read_text(), re.S).group(1)
        desc = re.search(r"^description:\s*(.*)$", fm, re.M).group(1)
        assert not re.search(r"<[^>]+>", desc), f"{f.parent.name}: Claude rejects XML-like tags"
        assert len(desc) <= 1024


def test_admin_skill_ships_with_plugin():
    import json, re
    skill = REPO / "skills" / "second-brain-admin"
    fm = re.search(r"\A---\n(.*?)\n---", (skill / "SKILL.md").read_text(), re.S).group(1)
    assert re.search(r"^name:\s*second-brain-admin\s*$", fm, re.M)
    for ref in re.findall(r"`(references/[\w.-]+\.md)`", (skill / "SKILL.md").read_text()):
        assert (skill / ref).is_file(), ref
    yaml_version = re.search(r"^version:\s*(\S+)", (REPO / "plugin.yaml").read_text(), re.M).group(1)
    assert json.loads((REPO / ".claude-plugin" / "plugin.json").read_text())["version"] == yaml_version


def test_watch_fires_on_new_raw_file_only(root, tmp_path_factory):
    """watch.py output changes when raw/ gains a file; an empty queue or a busy wiki repeats the last output."""
    watch = REPO / "skills" / "wiki-jobs" / "scripts" / "watch.py"
    state = tmp_path_factory.mktemp("state") / "watch.state"
    run = lambda: subprocess.run([sys.executable, str(watch), "--state", str(state)], cwd=root,
                                 capture_output=True, text=True, check=True).stdout
    (root / "raw" / "a.md").write_text("a")      # cited by alex-example.md
    (root / "raw" / "b.md").write_text("b")      # cited by garden-watering.md
    empty = run()
    assert empty == "queue empty\n" and run() == empty
    (root / "raw" / "inbox").mkdir()
    (root / "raw" / "inbox" / "new.md").write_text("note")
    waiting = run()
    assert "raw/inbox/new.md" in waiting and "1 file(s) waiting, hour" in waiting and run() == waiting
    (root / "raw" / "c.md").write_text("c")
    (root / ".agents").mkdir()
    (root / ".agents" / "run.lock").write_text(
        '{"by": "t", "job": "lint", "since": "%s"}' % dt.datetime.now().astimezone().isoformat())
    assert run() == waiting                      # busy: hold until the lock is gone
    (root / ".agents" / "run.lock").unlink()
    both = run()
    assert "raw/c.md" in both and both != waiting
    (root / "raw" / "inbox" / "new.md").unlink()  # stands in for "ingested": queue drains
    (root / "raw" / "c.md").unlink()
    assert run() == both                         # empty queue: no change, no agent run


def test_release_bump_and_plan():
    spec = importlib.util.spec_from_file_location("release", REPO / "skills" / "second-brain-admin" / "scripts" / "release.py")
    rel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rel)
    assert rel.bump((0, 4, 1), "patch") == (0, 4, 2)
    assert rel.bump((0, 4, 1), "minor") == (0, 5, 0)
    assert rel.bump((0, 4, 1), "major") == (1, 0, 0)
    assert rel.parse("v1.2.3") is None and rel.parse("1.2.3") == (1, 2, 3)
    out = subprocess.run([sys.executable, spec.origin, "plan"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    assert "manifest version:" in out and "next version:" in out and "MISMATCH" not in out


def test_lock_owner_is_agent_job_and_machine(root):
    """Two jobs with the same agent name don't share the lock, and one can't release the other's."""
    script = REPO / "skills" / "wiki-jobs" / "scripts" / "lock.py"

    def lock(*args):
        return subprocess.run([sys.executable, str(script), *args], cwd=root,
                              capture_output=True, text=True).returncode

    assert lock("acquire", "--by", "Agent A", "--job", "ingest-pending") == 0
    assert lock("acquire", "--by", "Agent A", "--job", "lint") == 3          # same name, other job: busy
    assert lock("release", "--by", "Agent A", "--job", "lint") == 4          # can't free the ingest's lock
    assert lock("acquire", "--by", "Agent A", "--job", "ingest-pending") == 0  # same owner: refreshed
    assert lock("release", "--by", "Agent A", "--job", "ingest-pending") == 0
    assert lock("acquire", "--by", "Agent A", "--job", "lint") == 0          # free again
    lockfile = root / ".agents" / "run.lock"
    held = lockfile.read_text().replace('"host": "', '"host": "other-mac-')  # same label, other machine
    lockfile.write_text(held)
    assert lock("acquire", "--by", "Agent A", "--job", "lint") == 3
    assert lock("release", "--by", "Agent A") == 4


# --------------------------------------------------------------------------- OpenClaw support

def brain_cli(root, command, payload=None):
    import json
    out = subprocess.run([sys.executable, str(REPO / "scripts" / "brain_cli.py"), command, "--wiki-path", str(root)],
                         input=json.dumps(payload or {}), capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_redact_secrets():
    text = "token=abc123 and sk-abcdefghijklmnopqrstuv, ghp_" + "a" * 24 + ", Bearer " + "x" * 30 + " fine text"
    out = wiki.redact_secrets(text)
    assert "abc123" not in out and "sk-abc" not in out and "ghp_" not in out and "xxxxxxxx" not in out
    assert out.endswith("fine text")
    assert wiki.redact_secrets("Piano recital on Tue 15 Dec 2026") == "Piano recital on Tue 15 Dec 2026"


def test_brain_cli_search_capture_status(root):
    found = brain_cli(root, "search", {"query": "piano recital"})
    assert found["results"][0]["path"] == "wiki/people/alex-example.md"
    assert brain_cli(root, "search", {})["error"] == "query is required"
    saved = brain_cli(root, "capture", {"title": "Dentist moved", "note": "- password: hunter2\n- moved to March",
                                        "about": "Alex Example; dentist", "by": "OpenClaw on test"})
    note = (root / saved["relative"]).read_text()
    assert saved["relative"].startswith("raw/inbox/") and "warning" in saved
    assert "hunter2" not in note and "by: OpenClaw on test" in note and "about: [Alex Example, dentist]" in note
    assert brain_cli(root, "capture", {"title": "no note"})["error"] == "title and note are required"
    status = brain_cli(root, "status")
    assert status["inbox"] == 1 and status["pages"] >= 2


def test_brain_cli_recall_dedupes_and_skips_trivia(root):
    first = brain_cli(root, "recall", {"prompt": "what's the plan for the garden watering"})
    assert first["context"] and "<second-brain-recall>" in first["context"] and first["keys"]
    again = brain_cli(root, "recall", {"prompt": "what's the plan for the garden watering", "exclude": first["keys"]})
    assert again["context"] is None
    assert brain_cli(root, "recall", {"prompt": "/new"})["context"] is None
    assert brain_cli(root, "recall", {"prompt": "thanks, looks good"})["context"] is None


def test_brain_cli_without_wiki(tmp_path):
    assert "not found" in brain_cli(tmp_path, "status")["error"]


def test_manifests_agree_and_openclaw_entry_parses():
    import json
    import re
    yaml_v = re.search(r"^version:\s*(\S+)", (REPO / "plugin.yaml").read_text(), re.M).group(1)
    oc = json.loads((REPO / "openclaw.plugin.json").read_text())
    pkg = json.loads((REPO / "package.json").read_text())
    claude = json.loads((REPO / ".claude-plugin" / "plugin.json").read_text())
    assert yaml_v == oc["version"] == pkg["version"] == claude["version"]
    assert oc["id"] == "second-brain" and set(oc["contracts"]["tools"]) == {"wiki_search", "wiki_capture"}
    assert pkg["openclaw"]["extensions"] == ["./openclaw/index.js"] and (REPO / "openclaw" / "index.js").is_file()
    assert (REPO / oc["skills"][0] / "wiki-query" / "SKILL.md").is_file()

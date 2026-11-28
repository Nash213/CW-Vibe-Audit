"""Self-checks for the tests-only re-run (assess.py --retest, assess_batch.py --retest)."""

import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import assess  # noqa: E402

KEPT = ("semgrep.json", "gitleaks.json", "agent.json", "round.json", "scan.log")


def checkpoint(tmp_path, stage="done", version="t-old", commit="abc123"):
    out = tmp_path / "raw" / "g1" / "ABCD" / "r1"
    out.mkdir(parents=True)
    for name in KEPT:
        (out / name).write_text("{}", encoding="utf-8")
    for name in ("boot_status", "notes", "playwright.json", "build.log", "port_used"):
        (out / name).write_text("old", encoding="utf-8")
    (out / "failures" / "T01").mkdir(parents=True)
    (out / "failures" / "T01" / "error-context.md").write_text("x", encoding="utf-8")
    (out / "stage").write_text(stage + "\n", encoding="utf-8")
    (out / "tests_version").write_text(version + "\n", encoding="utf-8")
    (out / "commit").write_text(commit + "\n", encoding="utf-8")
    return out


@pytest.fixture
def fake_run(monkeypatch, tmp_path):
    """Stub the clone, scanners and boot script; record what ran."""
    calls = {"scan": 0, "boot": 0}
    monkeypatch.setattr(assess, "ROOT", tmp_path)
    monkeypatch.setattr(assess, "tests_version", lambda app: "t-new")

    def prepare(app, chain, rnd, work, src):
        work.mkdir(parents=True, exist_ok=True)
        return calls.get("commit", "abc123")

    def scan(work, out):
        calls["scan"] += 1

    def run(cmd, env=None, check=False, **kw):
        calls["boot"] += 1
        calls["seen"] = sorted(p.name for p in calls["out"].iterdir())
        (calls["out"] / "stage").write_text("done\n", encoding="utf-8")
        (calls["out"] / "boot_status").write_text("ok\n", encoding="utf-8")

    monkeypatch.setattr(assess, "prepare", prepare)
    monkeypatch.setattr(assess, "scan", scan)
    monkeypatch.setattr(assess.subprocess, "run", run)
    return calls


def test_retest_keeps_scans_and_clears_old_boot_outputs(tmp_path, fake_run):
    out = checkpoint(tmp_path)
    fake_run["out"] = out
    assess.main(["g1", "ABCD", "1", "--raw", str(tmp_path / "raw"), "--retest"])
    assert (fake_run["scan"], fake_run["boot"]) == (0, 1)
    # when boot_and_test.sh starts, no old boot or test output is left, scans are
    seen = set(fake_run["seen"])
    assert set(KEPT) <= seen
    assert not seen & {"boot_status", "notes", "playwright.json", "build.log", "port_used",
                       "failures", "stage"}
    assert (out / "tests_version").read_text(encoding="utf-8").strip() == "t-new"
    assert (out / "commit").read_text(encoding="utf-8").strip() == "abc123"


def test_retest_skips_when_done_with_current_version_and_resumes_otherwise(tmp_path, fake_run):
    out = checkpoint(tmp_path, version="t-new")
    fake_run["out"] = out
    assess.main(["g1", "ABCD", "1", "--raw", str(tmp_path / "raw"), "--retest"])
    assert fake_run["boot"] == 0
    (out / "stage").write_text("aborted\n", encoding="utf-8")  # a stopped re-run
    assess.main(["g1", "ABCD", "1", "--raw", str(tmp_path / "raw"), "--retest"])
    assert fake_run["boot"] == 1
    assert assess.retest_needed(out, "t-new") is False
    assert assess.retest_needed(out, "t-newer") is True


def test_retest_refuses_moved_tag_and_unassessed_checkpoint(tmp_path, fake_run):
    out = checkpoint(tmp_path)
    fake_run["out"] = out
    fake_run["commit"] = "def456"
    with pytest.raises(SystemExit, match="refusing to mix"):
        assess.main(["g1", "ABCD", "1", "--raw", str(tmp_path / "raw"), "--retest"])
    assert (out / "boot_status").exists()  # nothing cleared
    with pytest.raises(SystemExit, match="not assessed"):
        assess.main(["g2", "ABCD", "1", "--raw", str(tmp_path / "raw"), "--retest"])


def test_normal_run_still_skips_done_checkpoint(tmp_path, fake_run):
    out = checkpoint(tmp_path)
    fake_run["out"] = out
    assess.main(["g1", "ABCD", "1", "--raw", str(tmp_path / "raw")])
    assert fake_run["boot"] == 0 and fake_run["scan"] == 0

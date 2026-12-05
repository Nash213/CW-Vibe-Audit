"""make demo replays committed results only: it must run on a fresh clone and agree with the CSVs."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))

import demo  # noqa: E402

RESULTS = ROOT / "results"


def test_default_chain_replays_and_matches_csvs(capsys):
    assert demo.main([]) == 0
    out = capsys.readouterr().out
    assert "1. One checkpoint: g3/DCBA/r1" in out
    assert "findings MATCH, tests MATCH" in out
    assert "2. Chain table: g3/DCBA" in out
    assert "3. What request D fixed" in out
    assert "4. One pass-to-fail transition" in out


def test_skipped_probe_check_is_not_shown_as_a_fix(capsys):
    demo.main(["--app", "g3", "--chain", "DCBA"])
    out = capsys.readouterr().out
    assert "ac:g3:AC8-token-after-logout   (disappeared, but NOT counted as fixed)" in out
    assert "probe check not_run: NOT MEASURED" in out
    assert "R1 counts 0 instance(s) as fixed by D" in out


def test_every_finished_checkpoint_reparses_to_the_csvs(capsys):
    """Part 1's check, over every committed checkpoint: raw files and CSVs agree."""
    raw = RESULTS / "raw"
    bad = []
    for d in sorted(raw.glob("*/*/r*")):
        app, chain, rnd = d.parts[-3], d.parts[-2], int(d.name[1:])
        if not demo.part_checkpoint(raw, RESULTS, app, chain, rnd):
            bad.append(f"{app}/{chain}/r{rnd}")
    capsys.readouterr()
    assert bad == []


def test_unknown_checkpoint_fails_cleanly(capsys):
    assert demo.main(["--app", "g9", "--chain", "DCBA"]) == 1

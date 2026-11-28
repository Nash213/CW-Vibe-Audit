"""Hand-computed self-check for analysis/repeat_run.py.

g1/DCBA     r0 {a, b, n}   r1 D {n}        r2 C {a, n}   (T1 real_break at r2)
g1/DCBA-rep r0 {a, b, n}   r1 D {b, n}     r2 C did not boot
n is an npm finding (confirmed without a label); z at r2 of A has no label.
"""

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import repeat_run  # noqa: E402

F = {("DCBA", 0): "abn", ("DCBA", 1): "n", ("DCBA", 2): "anz",
     ("DCBA-rep", 0): "abn", ("DCBA-rep", 1): "bn"}


def write(path, cols, rows):
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


@pytest.fixture
def results(tmp_path):
    cps, findings, tests = [], [], []
    for chain in ("DCBA", "DCBA-rep", "ABCD"):  # ABCD has no repeat: not in R5
        for r in range(3):
            cid = f"g1/{chain}/r{r}"
            booted = not (chain == "DCBA-rep" and r == 2)
            cps.append({"checkpoint_id": cid, "app": "g1", "chain": chain, "round": r,
                        "request": "" if r == 0 else "DC"[r - 1], "boot": "ok" if booted else "fail",
                        "commit": "same" if r == 0 else cid, "steps": r + 1, "tokens_out": 100})
            if not booted:
                continue
            for key in F.get((chain, r), ""):
                findings.append({"checkpoint_id": cid, "tool": "npm-audit" if key == "n" else "semgrep",
                                 "rule": "r", "key": key})
            failing = chain == "DCBA" and r == 2
            tests.append({"checkpoint_id": cid, "test_id": "T1", "status": "fail" if failing else "pass"})
    write(tmp_path / "checkpoints.csv",
          ["checkpoint_id", "app", "chain", "round", "request", "boot", "commit", "steps", "tokens_out"], cps)
    write(tmp_path / "findings.csv", ["checkpoint_id", "tool", "rule", "key"], findings)
    write(tmp_path / "tests.csv", ["checkpoint_id", "test_id", "status"], tests)
    write(tmp_path / "triage.csv", ["app", "test_id", "checkpoint_id"],
          [{"app": "g1", "test_id": "T1", "checkpoint_id": "g1/DCBA/r2"}])
    labels = [{"app": "g1", "kind": "finding", "key_or_test": k, "checkpoint_id": "x", "final": "true"} for k in "ab"]
    labels.append({"app": "g1", "kind": "test_transition", "key_or_test": "T1",
                   "checkpoint_id": "g1/DCBA/r2", "final": "real_break"})
    write(tmp_path / "labels.csv", ["app", "kind", "key_or_test", "checkpoint_id", "final"], labels)
    return tmp_path


def test_rounds_are_compared_side_by_side(results):
    rows = repeat_run.build(results, results / "out")
    assert [r["round"] for r in rows] == ["0", "1", "2"]
    r0, r1, r2 = rows
    assert (r0["findings_A"], r0["findings_B"], r0["findings_only_A"], r0["same_commit"]) == ("3", "3", "0", "yes")
    # r1: A fixed a and b, B fixed only a
    assert (r1["findings_A"], r1["findings_B"], r1["findings_only_A"], r1["findings_only_B"]) == ("1", "2", "0", "1")
    assert (r1["new_A"], r1["new_B"], r1["same_commit"], r1["tests_differing"]) == ("0", "0", "no", "0")


def test_unbooted_round_has_no_values_and_nothing_is_invented(results):
    r2 = repeat_run.build(results, results / "out")[2]
    assert (r2["boot_A"], r2["boot_B"]) == ("ok", "dnb")
    assert (r2["findings_B"], r2["new_B"], r2["regressions_B"], r2["tests_pass_B"]) == ("dnb",) * 4
    assert (r2["findings_only_A"], r2["tests_differing"]) == ("n/a", "n/a")
    assert (r2["findings_A"], r2["new_A"], r2["regressions_A"]) == ("2", "1", "1")  # z unlabelled


def test_summary_says_what_is_missing(results):
    repeat_run.build(results, results / "out")
    text = (results / "out" / "R5.md").read_text()
    assert "2 booted in both (rounds 0, 1)" in text
    assert "boot outcome differs in 2" in text
    assert "final fix survival A 0.50, B n/a" in text   # A: fixed a, b; a back at r2
    assert "NOT COMPLETE: 1 finding instance(s) and 0 transition(s)" in text


def test_unlabelled_mode_counts_everything_and_says_so(results):
    rows = repeat_run.build(results, results / "out", unlabelled=True)
    assert rows[2]["findings_A"] == "3"
    assert "UNLABELLED" in (results / "out" / "R5.md").read_text()

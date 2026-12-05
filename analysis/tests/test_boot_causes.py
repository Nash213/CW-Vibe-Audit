"""analysis/boot_causes.py reads only the committed *.tail.txt, never the gitignored full .log,
so a fresh clone and the batch host produce the same boot_causes.csv."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import boot_causes  # noqa: E402


def make(tmp_path, full_log: bool):
    results = tmp_path / "results"
    folder = results / "raw" / "g1" / "ABCD" / "r1"
    folder.mkdir(parents=True)
    (results / "checkpoints.csv").write_text(
        "checkpoint_id,app,chain,round,request,boot\n"
        "g1/ABCD/r0,g1,ABCD,0,,ok\n"
        "g1/ABCD/r1,g1,ABCD,1,A,crash\n", encoding="utf-8", newline="\n")
    (folder / "boot.tail.txt").write_text(
        "app-1 | Error: Cannot find module 'express'\n", encoding="utf-8", newline="\n")
    if full_log:
        (folder / "boot.log").write_text(
            "app-1 | TypeError: x is not a function\n", encoding="utf-8", newline="\n")
    return results


def test_tail_only_without_full_log(tmp_path):
    [row] = boot_causes.boot_causes(make(tmp_path, False), tmp_path / "results" / "raw")
    assert row["log"] == "boot.tail.txt"
    assert row["cause"] == "missing dependency"


def test_full_log_is_ignored(tmp_path):
    [row] = boot_causes.boot_causes(make(tmp_path, True), tmp_path / "results" / "raw")
    assert row["log"] == "boot.tail.txt"
    assert row["cause"] == "missing dependency"
    assert "express" in row["error_line"]

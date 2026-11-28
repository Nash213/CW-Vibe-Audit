"""Self-checks for the second-rating sampler (tools/sample_second.py)."""

import csv
import sys
from pathlib import Path

import pytest

pytest.importorskip("openpyxl")  # the sheets are .xlsx (tools/requirements.txt)

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import sample_second as ss  # noqa: E402
from make_label_sheets import read_sheet, write_sheet  # noqa: E402


def finding(app, key, label=""):
    return {"app": app, "key": key, "tool": "semgrep", "rule": "r", "severity": "ERROR",
            "example_location": "a.js:1", "code_snippet": "x", "checkpoints": "ABCD/r0",
            "label": label, "note": "n" if label else ""}


def rows(counts):
    return [finding(app, f"k{i:03d}", "true") for app, n in counts.items() for i in range(n)]


def test_stratum_size_is_ceil_with_minimum_one():
    assert [ss.stratum_size(n, 0.2) for n in (0, 1, 4, 5, 6, 10, 44, 171)] == \
        [0, 1, 1, 1, 2, 2, 9, 35]


def test_every_app_represented_and_draw_is_reproducible():
    r = rows({"g1": 44, "g2": 3, "g3": 171})
    a = ss.draw("findings", r, 3226, 0.2)
    assert a == ss.draw("findings", list(reversed(r)), 3226, 0.2)  # row order does not matter
    by_app = {app: sum(i[0] == app for i in a) for app in ("g1", "g2", "g3")}
    assert by_app == {"g1": 9, "g2": 1, "g3": 35}
    assert a != ss.draw("findings", r, 1, 0.2)


def test_stratum_draw_independent_of_other_apps_and_labels():
    base = ss.draw("findings", rows({"g1": 44}), 3226, 0.2)
    more = ss.draw("findings", rows({"g1": 44, "g4": 20}), 3226, 0.2)
    assert [i for i in more if i[0] == "g1"] == base
    unlabelled = [dict(r, label="", note="") for r in rows({"g1": 44})]
    assert ss.draw("findings", unlabelled, 3226, 0.2) == base


def test_main_writes_keys_and_blind_second_sheet(tmp_path):
    sheet = tmp_path / "f.xlsx"
    write_sheet(str(sheet), "findings", rows({"g1": 10, "g2": 6}))
    keys, out = tmp_path / "keys.csv", tmp_path / "second.xlsx"
    ss.main(["--sheet", str(sheet), "--keys-out", str(keys), "--out", str(out)])
    with keys.open(encoding="utf-8", newline="") as f:
        sample = list(csv.DictReader(f))
    assert len(sample) == 4 and set(sample[0]) == {"app", "key"}
    kind, second = read_sheet(out)
    assert kind == "findings"
    assert {(r["app"], r["key"]) for r in second} == {(s["app"], s["key"]) for s in sample}
    assert all(r["label"] == "" and r["note"] == "" for r in second)

"""Hand-computed self-checks for analysis/agreement.py (Table R4)."""

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agreement  # noqa: E402

COLS = ["app", "kind", "key_or_test", "checkpoint_id", "label1", "rater1", "label2", "rater2", "final", "note"]


def pairs(tt, tf, ft, ff):
    return [("true", "true")] * tt + [("true", "false")] * tf + [("false", "true")] * ft + [("false", "false")] * ff


def test_textbook_example():
    # po = 35/50 = 0.70; pe = .5*.6 + .5*.4 = 0.50; kappa = 0.40
    assert agreement.kappa(pairs(20, 5, 10, 15)) == pytest.approx(0.40)


def test_high_raw_agreement_can_have_kappa_near_zero():
    # po = 0.90; pe = .95*.95 + .05*.05 = 0.905; kappa = -0.0526
    assert agreement.kappa(pairs(90, 5, 5, 0)) == pytest.approx(-0.0526, abs=1e-4)


def test_perfect_disagreement_and_undefined_cases():
    assert agreement.kappa(pairs(0, 5, 5, 0)) == pytest.approx(-1.0)
    assert agreement.kappa(pairs(7, 0, 0, 0)) is None  # one single label: undefined
    assert agreement.kappa([]) is None


def write_labels(folder, rows):
    with (folder / "labels.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, lineterminator="\n", restval="")
        w.writeheader()
        w.writerows(rows)


def row(app, i, a, b="", final="", kind="finding", r1="Nazrul", r2="Faris"):
    return {"app": app, "kind": kind, "key_or_test": f"{kind}{app}{i}", "label1": a, "rater1": r1,
            "label2": b, "rater2": r2 if b else "", "final": final}


def test_table_uses_first_labels_per_kind_and_app(tmp_path):
    rows = [row("g1", 1, "true", "true", "true"), row("g1", 2, "true", "false"),  # open disagreement
            row("g2", 3, "false", "false", "false"), row("g2", 4, "false", "true", "false"),  # settled
            row("g2", 5, "true", final="true"),                                    # not second-rated
            row("g1", 6, "real_break", "real_break", kind="test_transition", r1="Jarred", r2="Wuth")]
    write_labels(tmp_path, rows)
    table = {(t["kind"], t["app"]): t for t in agreement.build(tmp_path, tmp_path / "out")}
    t = table[("finding", "all")]
    assert (t["first_rated"], t["second_rated"], t["second_share"], t["agree"]) == ("5", "4", "0.80", "2")
    assert (t["raw_agreement"], t["kappa"], t["disagreements_open"]) == ("0.50", "0.00", "1")
    assert t["rater1_labels"] == "false 2, true 2"
    assert table[("finding", "g1")]["raw_agreement"] == "0.50"
    assert table[("test_transition", "all")]["kappa"] == "n/a"
    assert "1 disagreement(s) still have no final label" in (tmp_path / "out" / "R4.md").read_text()


def test_too_few_second_ratings_and_empty_file_are_reported(tmp_path):
    write_labels(tmp_path, [row("g1", i, "true") for i in range(10)] + [row("g1", 99, "true", "true", "true")])
    agreement.build(tmp_path, tmp_path / "out")
    text = (tmp_path / "out" / "R4.md").read_text()
    assert "NOT COMPLETE, 1 of 11 second-rated" in text
    assert "test_transition: no labels yet" in text
    write_labels(tmp_path, [])
    assert agreement.build(tmp_path, tmp_path / "out2") == []


def test_a_rater_cannot_second_rate_their_own_label(tmp_path):
    write_labels(tmp_path, [row("g1", 1, "true", "true", r2="Nazrul")])
    with pytest.raises(ValueError, match="second-rated by the first rater"):
        agreement.build(tmp_path, tmp_path / "out")

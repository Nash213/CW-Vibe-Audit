#!/usr/bin/env python3
"""Table R4: agreement between the first and second rater (review protocol, section 6).

    python analysis/agreement.py [--results results] [--out results/tables]

Reads labels.csv and writes R4.csv and R4.md. Uses only rows that have both
independent first labels (label1, label2), never `final`. One row per kind (finding,
test_transition) for all apps together, then per app.

  raw agreement  rows where label1 == label2, divided by second-rated rows
  Cohen's kappa  (po - pe) / (1 - pe); pe from each rater's own label shares.
                 `unsure` counts as a label of its own. n/a when pe = 1 (both raters
                 used one single label), because kappa is then undefined.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from measures import NA, fmt  # noqa: E402
from tables import markdown, read_csv, write_csv  # noqa: E402

KINDS = ("finding", "test_transition")
TARGET_SHARE = 0.20


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    n = len(pairs)
    if n == 0:
        return None
    po = sum(a == b for a, b in pairs) / n
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    # Whole numbers, so "pe = 1" is tested exactly.
    expected = sum(first[k] * second[k] for k in first)
    if expected == n * n:
        return None
    pe = expected / (n * n)
    return (po - pe) / (1 - pe)


def counts(labels: list[str]) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(Counter(labels).items())) or NA


def summarise(kind: str, app: str, rows: list[dict[str, str]]) -> dict[str, str]:
    both = [r for r in rows if r["label2"]]
    pairs = [(r["label1"], r["label2"]) for r in both]
    agree = sum(a == b for a, b in pairs)
    return {
        "kind": kind,
        "app": app,
        "first_rated": str(len(rows)),
        "second_rated": str(len(both)),
        "second_share": fmt(len(both) / len(rows) if rows else None),
        "agree": str(agree),
        "raw_agreement": fmt(agree / len(both) if both else None),
        "kappa": fmt(kappa(pairs)),
        "disagreements_open": str(sum(a != b and not r["final"] for (a, b), r in zip(pairs, both))),
        "rater1_labels": counts([a for a, _ in pairs]),
        "rater2_labels": counts([b for _, b in pairs]),
    }


def build(results: Path, out: Path) -> list[dict[str, str]]:
    labels = [{k: (v or "").strip() for k, v in r.items()} for r in read_csv(results / "labels.csv")]
    same = [r for r in labels if r.get("label2") and r["rater1"] == r["rater2"]]
    if same:
        raise ValueError(f"{len(same)} row(s) were second-rated by the first rater, e.g. {same[0]['key_or_test']}")
    orphan = [r for r in labels if r.get("label2") and not r.get("label1")]
    if orphan:
        raise ValueError(f"{len(orphan)} row(s) have a second label but no first label")

    table, notes = [], []
    for kind in KINDS:
        rows = [r for r in labels if r.get("kind") == kind and r.get("label1")]
        if not rows:
            notes.append(f"- {kind}: no labels yet.")
            continue
        total = summarise(kind, "all", rows)
        table.append(total)
        table += [summarise(kind, app, [r for r in rows if r["app"] == app])
                  for app in sorted({r["app"] for r in rows})]
        share = int(total["second_rated"]) / len(rows)
        if share < TARGET_SHARE:
            notes.append(f"- {kind}: NOT COMPLETE, {total['second_rated']} of {len(rows)} second-rated "
                         f"(protocol: {TARGET_SHARE:.0%}).")
        if total["disagreements_open"] != "0":
            notes.append(f"- {kind}: {total['disagreements_open']} disagreement(s) still have no final label.")
    notes.append("- Read kappa next to raw agreement: when one label dominates, kappa can be low "
                 "although the raters mostly agree.")
    write_csv(out / "R4.csv", table)
    out.mkdir(parents=True, exist_ok=True)
    (out / "R4.md").write_text(markdown("R4: rater agreement", table) + "\n" + "\n".join(notes) + "\n",
                               encoding="utf-8", newline="\n")
    return table


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", type=Path, default=root / "results")
    ap.add_argument("--out", type=Path, default=root / "results" / "tables")
    a = ap.parse_args(argv)
    if not (a.results / "labels.csv").exists():
        print(f"no labels.csv in {a.results}", file=sys.stderr)
        return 1
    table = build(a.results, a.out)
    print(f"R4: {len(table)} row(s) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Second-rating sample (N-8): seeded, stratified 20% of a labelling sheet (protocol section 6).

    python tools/sample_second.py --sheet results/sheets/findings.xlsx
                                  --keys-out results/sheets/sample_findings.csv
                                  --out results/sheets/findings_second.xlsx
                                  [--seed 3226] [--frac 0.2]

Reads a sheet written by tools/make_label_sheets.py (findings or transitions; blank or
labelled, the labels are not read), draws the sample, and writes:
  --keys-out  the sampled item ids (findings: app,key; transitions: app,checkpoint,test),
              the same file `make_label_sheets.py second --keys` takes;
  --out       the second rater's sheet: the sampled rows with label and note cleared,
              so the first label stays hidden.

Rules:
  - one stratum per app, within the sheet's kind (each sheet is one kind), so every
    app and both kinds are represented;
  - per stratum, ceil(frac * n) items (at least 1 when n > 0), so each app gets at
    least 20%;
  - items are sorted by id before drawing, and each stratum has its own generator
    seeded from "<seed>:<kind>:<app>", so the draw depends only on the seed and the
    items in that stratum, not on row order or on the other apps;
  - the draw ignores the labels, so it can be made before labelling and cannot be
    steered by them.
Record the seed in docs/DECISIONS.md.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_label_sheets import SHEETS, make_second, read_sheet, write_sheet  # noqa: E402

DEFAULT_SEED = 3226
DEFAULT_FRAC = 0.2


def stratum_size(n: int, frac: float) -> int:
    return 0 if n == 0 else max(1, math.ceil(frac * n - 1e-9))


def draw(kind: str, rows: list[dict], seed: int, frac: float) -> list[tuple[str, ...]]:
    """Sorted list of sampled item ids."""
    ids = SHEETS[kind]["id"]
    strata: dict[str, list[tuple[str, ...]]] = defaultdict(list)
    for r in rows:
        i = tuple(str(r[c]) for c in ids)
        strata[i[0]].append(i)
    picked = []
    for app in sorted(strata):
        items = sorted(set(strata[app]))
        rng = random.Random(f"{seed}:{kind}:{app}")
        picked += rng.sample(items, stratum_size(len(items), frac))
    return sorted(picked)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet", required=True, type=Path)
    ap.add_argument("--keys-out", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--frac", type=float, default=DEFAULT_FRAC)
    a = ap.parse_args(argv)
    if not 0 < a.frac <= 1:
        ap.error("--frac must be in (0, 1]")

    kind, rows = read_sheet(a.sheet)
    picked = draw(kind, rows, a.seed, a.frac)
    ids = SHEETS[kind]["id"]

    a.keys_out.parent.mkdir(parents=True, exist_ok=True)
    with a.keys_out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(ids)
        w.writerows(picked)

    keep = set(picked)
    second = make_second([r for r in rows if tuple(str(r[c]) for c in ids) in keep], kind)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    write_sheet(str(a.out), kind, second)

    per_app = defaultdict(lambda: [0, 0])
    for r in rows:
        per_app[str(r["app"])][0] += 1
    for i in picked:
        per_app[i[0]][1] += 1
    print(f"{kind}: seed {a.seed}, frac {a.frac}: sampled {len(picked)} of {len(rows)}")
    for app in sorted(per_app):
        n, k = per_app[app]
        print(f"  {app}: {k} of {n}")
    print(f"wrote {a.keys_out} and {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

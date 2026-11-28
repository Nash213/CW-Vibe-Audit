#!/usr/bin/env python3
"""AC6: list security headers that were present in the previous round and are missing now.

    python3 tools/header_diff.py [--raw results/raw] [--out results/headers.csv]

Reads the `security_headers` annotation that test AC6 writes into each checkpoint's
playwright.json. A round without it (did not boot, test not run) is skipped, and the
next round is compared with the last round that has it. Each chain starts from the
app's baseline.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

COLS = ["checkpoint_id", "prev_checkpoint_id", "lost_headers"]


def headers_in(report: Path) -> set[str] | None:
    """Headers recorded by AC6, or None if the report has no record."""
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    todo = list(data.get("suites") or [])
    while todo:
        suite = todo.pop()
        todo += suite.get("suites") or []
        for spec in suite.get("specs") or []:
            for t in spec.get("tests") or []:
                for a in t.get("annotations") or []:
                    if a.get("type") == "security_headers":
                        return {h for h in a.get("description", "").split(",") if h}
    return None


def lost_headers(raw: Path) -> list[dict[str, str]]:
    rows = []
    for app in sorted(p for p in raw.iterdir() if p.is_dir()):
        base = headers_in(app / "baseline" / "r0" / "playwright.json")
        for chain in sorted(p for p in app.iterdir() if p.is_dir() and p.name != "baseline"):
            prev, prev_id = base, f"{app.name}/baseline/r0"
            for rnd in sorted((p for p in chain.iterdir() if p.name[1:].isdigit()), key=lambda p: int(p.name[1:])):
                now = headers_in(rnd / "playwright.json")
                if now is None:
                    continue
                cid = f"{app.name}/{chain.name}/{rnd.name}"
                if prev is not None and prev - now:
                    rows.append({"checkpoint_id": cid, "prev_checkpoint_id": prev_id,
                                 "lost_headers": " ".join(sorted(prev - now))})
                prev, prev_id = now, cid
    return rows


def main(argv=None) -> int:
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw", type=Path, default=root / "results" / "raw")
    ap.add_argument("--out", type=Path, default=root / "results" / "headers.csv")
    a = ap.parse_args(argv)
    rows = lost_headers(a.raw)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} round(s) lost a security header -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

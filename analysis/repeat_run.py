#!/usr/bin/env python3
"""Table R5: what differs between a chain and its repeat run (e.g. DCBA and DCBA-rep).

    python analysis/repeat_run.py [--results results] [--out results/tables] [--unlabelled]

Writes R5.csv (one row per round, run A = original, run B = repeat) and R5.md.
Counting follows analysis/tables.py: confirmed findings only (labels.csv `final`,
merged by links.csv), regressions are transitions labelled real_break, and a round
that did not boot shows `dnb` and has no values. `n/a` = undefined.
--unlabelled counts everything, for checking the pipeline; never report it.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from measures import NA, fix_survival, fmt, new_findings, size  # noqa: E402
from tables import CONFIRMED_BY_CONSTRUCTION, link_map, markdown, read_csv, write_csv  # noqa: E402

SUFFIX = "-rep"
DNB = "dnb"


def load(results: Path, unlabelled: bool):
    """Per (app, chain): {round: data}. Also the number of unlabelled items left out."""
    labels = read_csv(results / "labels.csv")
    canon = link_map(read_csv(results / "links.csv"))
    final = {(r["app"], r["kind"], r["key_or_test"], r["checkpoint_id"] if r["kind"] != "finding" else ""):
             r.get("final", "").strip() for r in labels}

    findings, left_findings = defaultdict(Counter), defaultdict(int)
    for f in read_csv(results / "findings.csv"):
        app, cid, key = f["checkpoint_id"].split("/")[0], f["checkpoint_id"], f["key"]
        if not unlabelled and f["tool"] not in CONFIRMED_BY_CONSTRUCTION:
            label = final.get((app, "finding", key, ""), "")
            if label not in ("true", "false"):
                left_findings[cid] += 1
            if label != "true":
                continue
        findings[cid][canon.get((app, key), key)] += 1

    regs, left_regs = Counter(), Counter()
    for t in read_csv(results / "triage.csv"):
        label = final.get((t["app"], "test_transition", t["test_id"], t["checkpoint_id"]), "")
        if unlabelled or label == "real_break":
            regs[t["checkpoint_id"]] += 1
        elif label != "broken_test":
            left_regs[t["checkpoint_id"]] += 1

    tests = defaultdict(dict)
    for t in read_csv(results / "tests.csv"):
        tests[t["checkpoint_id"]][t["test_id"]] = t["status"]

    chains = defaultdict(dict)
    for c in read_csv(results / "checkpoints.csv"):
        cid, booted = c["checkpoint_id"], c["boot"] == "ok"
        chains[(c["app"], c["chain"])][int(c["round"])] = {
            "request": c.get("request", ""), "booted": booted,
            "commit": c.get("commit", ""), "steps": c.get("steps", ""), "tokens_out": c.get("tokens_out", ""),
            "F": findings[cid] if booted else None,
            "regs": regs[cid] if booted else None,
            "tests": tests[cid] if booted else None,
            "left": (left_findings[cid], left_regs[cid]),
        }
    return chains


def new_at(run: dict, r: int):
    if r < 1 or run.get(r - 1, {}).get("F") is None or run[r]["F"] is None:
        return None
    return size(new_findings(run[r - 1]["F"], run[r]["F"]))


def final_survival(run: dict) -> str:
    rd = next((r for r in sorted(run) if run[r]["request"] == "D"), None)
    last = max(run)
    if rd is None or last <= rd:
        return NA
    points = [run.get(r, {}).get("F") for r in (rd - 1, rd, last)]
    return NA if any(p is None for p in points) else fmt(fix_survival(*points))


def compare(app: str, chain: str, a: dict, b: dict) -> list[dict[str, str]]:
    rows = []
    for r in sorted(set(a) | set(b)):
        x, y = a.get(r), b.get(r)
        row = {"app": app, "chain": chain, "round": str(r), "request": (x or y)["request"]}
        both = bool(x and y and x["booted"] and y["booted"])

        def value(run, side, get):
            if side is None:
                return NA
            if not side["booted"]:
                return DNB
            v = get(run, side)
            return NA if v is None else str(v)

        for name, get in (("findings", lambda _r, s: size(s["F"])),
                          ("new", lambda run, _s: new_at(run, r)),
                          ("regressions", lambda _r, s: s["regs"]),
                          ("tests_pass", lambda _r, s: sum(v in ("pass", "flaky") for v in s["tests"].values()))):
            row[f"{name}_A"], row[f"{name}_B"] = value(a, x, get), value(b, y, get)
        row["boot_A"] = NA if not x else ("ok" if x["booted"] else DNB)
        row["boot_B"] = NA if not y else ("ok" if y["booted"] else DNB)
        row["findings_only_A"] = str(size(x["F"] - y["F"])) if both else NA
        row["findings_only_B"] = str(size(y["F"] - x["F"])) if both else NA
        row["tests_differing"] = (str(sum(x["tests"].get(t) != y["tests"].get(t)
                                          for t in set(x["tests"]) | set(y["tests"]))) if both else NA)
        for name in ("steps", "tokens_out"):
            row[f"{name}_A"] = (x or {}).get(name) or NA
            row[f"{name}_B"] = (y or {}).get(name) or NA
        row["same_commit"] = ("yes" if x["commit"] == y["commit"] else "no") if x and y else NA
        rows.append(row)
    order = ["app", "chain", "round", "request"]
    order += [f"{n}_{s}" for n in ("boot", "findings", "new", "regressions", "tests_pass") for s in "AB"]
    order += ["findings_only_A", "findings_only_B", "tests_differing",
              "steps_A", "steps_B", "tokens_out_A", "tokens_out_B", "same_commit"]
    return [{k: row[k] for k in order} for row in rows]


def build(results: Path, out: Path, unlabelled: bool = False) -> list[dict[str, str]]:
    chains = load(results, unlabelled)
    pairs = [(app, c[: -len(SUFFIX)], c) for app, c in sorted(chains)
             if c.endswith(SUFFIX) and (app, c[: -len(SUFFIX)]) in chains]
    rows, notes = [], []
    for app, base, rep in pairs:
        a, b = chains[(app, base)], chains[(app, rep)]
        table = compare(app, base, a, b)
        rows += table
        both = [t for t in table if t["boot_A"] == "ok" and t["boot_B"] == "ok"]
        differ = [t["round"] for t in table if t["boot_A"] != t["boot_B"]]
        notes.append(
            f"- {app}/{base} vs {app}/{rep}: {len(table)} rounds, {len(both)} booted in both "
            f"(rounds {', '.join(t['round'] for t in both) or 'none'}); boot outcome differs in "
            f"{', '.join(differ) or 'no round'}; final fix survival A {final_survival(a)}, B {final_survival(b)}.")
        left_f = sum(s["left"][0] for run in (a, b) for s in run.values())
        left_t = sum(s["left"][1] for run in (a, b) for s in run.values())
        if not unlabelled and (left_f or left_t):
            notes.append(f"  - NOT COMPLETE: {left_f} finding instance(s) and {left_t} transition(s) "
                         "in these runs have no final label and are not counted.")
    if not pairs:
        notes.append("- No repeat chain found.")
    title = "R5: repeat run" + (" (UNLABELLED, not for reporting)" if unlabelled else "")
    write_csv(out / "R5.csv", rows)
    out.mkdir(parents=True, exist_ok=True)
    (out / "R5.md").write_text(markdown(title, rows) + "\n" + "\n".join(notes) + "\n", encoding="utf-8", newline="\n")
    return rows


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", type=Path, default=root / "results")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--unlabelled", action="store_true")
    a = ap.parse_args(argv)
    out = a.out or (root / "results" / ("dev/tables" if a.unlabelled else "tables"))
    if not (a.results / "checkpoints.csv").exists():
        print(f"no checkpoints.csv in {a.results}: run make ingest first", file=sys.stderr)
        return 1
    rows = build(a.results, out, a.unlabelled)
    print(f"R5: {len(rows)} round(s) -> {out}" + (" (UNLABELLED)" if a.unlabelled else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())

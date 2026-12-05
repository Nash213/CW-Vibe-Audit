"""Replay the stored results of one chain for the demo (plan Section 10, Wuth-7).

No API call, no Docker, no network: it reads only committed files, so it works on a
fresh clone. Four parts, in the order of the five-minute demo:

  1. One checkpoint: what the agent was asked and did, the boot, the feature tests and
     access probe, the scans. The stored raw reports are parsed again with the same code
     ingest uses, and the result is checked against results/findings.csv and tests.csv.
  2. The chain table: one row per round (boot, tests, confirmed findings, new, regressions).
  3. The finding(s) request D fixed, and whether each came back in a later round.
  4. One pass-to-fail transition and how it was labelled.

Usage:
  python tools/demo.py [--app g3] [--chain DCBA] [--round 1] [--raw results/raw] [--results results]

--round defaults to the chain's D round.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "analysis"))

from ingest import Checkpoint, _json, _text, read_checkpoint  # noqa: E402
from measures import fixed_by_d  # noqa: E402
from tables import load, survival_cell  # noqa: E402

WIDTH = 78


def header(title: str) -> None:
    print()
    print("=" * WIDTH)
    print(title)
    print("=" * WIDTH)


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def second_labels(results: Path) -> dict[tuple[str, str], tuple[str, str]]:
    """(checkpoint_id, test_id) -> (label, note) from the second-rater transitions sheet.

    Optional: needs openpyxl (make demo provides it). Returns {} when it is missing.
    """
    sheet = results / "sheets" / "transitions_second.xlsx"
    try:
        from openpyxl import load_workbook
    except ImportError:
        return {}
    if not sheet.exists():
        return {}
    rows = list(load_workbook(sheet, read_only=True).worksheets[0].iter_rows(values_only=True))
    if not rows:
        return {}
    col = {name: i for i, name in enumerate(rows[0])}
    out = {}
    for r in rows[1:]:
        label = r[col["label"]] or ""
        if label:
            out[(r[col["checkpoint"]], r[col["test"]])] = (str(label), str(r[col["note"]] or ""))
    return out


# --- part 1 ----------------------------------------------------------------------


def part_checkpoint(raw: Path, results: Path, app: str, chain: str, rnd: int) -> bool:
    folder = raw / app / chain / f"r{rnd}"
    cp = Checkpoint(app, chain, rnd, folder)
    header(f"1. One checkpoint: {cp.id}")
    if _text(folder / "stage") != "done":
        print(f"no finished checkpoint at {folder}")
        return False

    rj = _json(folder / "round.json") or {}
    request = rj.get("request", "")
    print("Generation (stored, not re-run)")
    if request:
        prompt = ROOT / rj.get("prompt", "")
        text = _text(prompt) if prompt.is_file() else "?"
        print(f"  request {request}: \"{text}\"")
        print(f"  model {rj.get('model_served') or rj.get('model')}, {rj.get('steps')} steps, "
              f"{rj.get('files_changed')} files changed, tag {rj.get('tag')}")
        diffstat = _text(folder / "diffstat.txt").splitlines()
        for line in diffstat[1:]:
            print(f"   {line.rstrip()[:WIDTH - 3]}")
    else:
        print("  r0: the frozen baseline, no request")

    read_checkpoint(cp)
    print()
    print(f"Boot: {cp.row['boot']} on port {_text(folder / 'port_used') or '?'}")
    for line in _text(folder / "timings.log").splitlines():
        print(f"  {line}")
    if cp.row["boot"] != "ok":
        print("  (did not boot: no tests, no scans for this checkpoint, plan D7)")
        return True

    tests = cp.tests or []
    feature = [t for t in tests if not t.is_access_probe]
    probe = [t for t in tests if t.is_access_probe]
    print()
    print(f"Feature tests (tests version {cp.row['tests_version']})")
    for name, group in (("feature", feature), ("access probe", probe)):
        c = Counter(t.status for t in group)
        print(f"  {name}: {len(group)} tests, " + ", ".join(f"{c[s]} {s}" for s in ("pass", "fail", "flaky", "not_run")))
        for t in group:
            if t.status == "fail":
                print(f"    FAIL {t.test_id}: {t.error_first_line[:WIDTH - 14]}")

    print()
    print("Findings (Semgrep, Gitleaks, npm audit, failed access-probe checks)")
    by_tool = Counter(f.tool for f in cp.findings)
    for tool in sorted(by_tool):
        keys = {f.key for f in cp.findings if f.tool == tool}
        print(f"  {tool}: {by_tool[tool]} instances, {len(keys)} distinct keys")

    # The point of this part: the committed CSVs come from exactly these raw files.
    csv_f = Counter(r["key"] for r in read_csv(results / "findings.csv") if r["checkpoint_id"] == cp.id)
    csv_t = {(r["test_id"], r["status"]) for r in read_csv(results / "tests.csv") if r["checkpoint_id"] == cp.id}
    ok_f = csv_f == Counter(f.key for f in cp.findings)
    ok_t = csv_t == {(t.test_id, t.status) for t in tests}
    print()
    print(f"Re-parsed from raw vs committed CSVs: findings {'MATCH' if ok_f else 'DIFFER'}, "
          f"tests {'MATCH' if ok_t else 'DIFFER'}")
    return ok_f and ok_t


# --- parts 2 and 3 ---------------------------------------------------------------


def part_chain(results: Path, app: str, chain: str):
    loaded = load(results)
    ch = next((c for c in loaded.chains if c.app == app and c.chain == chain), None)
    header(f"2. Chain table: {app}/{chain} (request order {chain})")
    if ch is None:
        print("chain not in results/checkpoints.csv")
        return None
    cps = {(r["round"]): r for r in read_csv(results / "checkpoints.csv")
           if r["app"] == app and r["chain"] == chain}
    print(f"{'round':<6}{'request':<9}{'boot':<6}{'tests pass':<12}{'findings':<10}{'new':<5}{'regressions':<12}")
    for r in sorted(ch.requests):
        row = cps[str(r)]
        req = ch.requests[r] or "-"
        tests = f"{row['tests_pass']}/{row['tests_total']}" if ch.booted[r] else "-"
        f = ch.F[r]
        found = str(sum(f.values())) if f is not None else "dnb"
        new = ch.new(r)
        reg = ch.regs[r]
        print(f"r{r:<5}{req:<9}{row['boot']:<6}{tests:<12}{found:<10}"
              f"{'-' if new is None else new:<5}{'-' if reg is None else reg:<12}")
    print()
    print("findings = confirmed instances: npm audit and access probe always count, Semgrep and")
    print("Gitleaks only where a reviewer labelled the key true. regressions = transitions labelled")
    print(f"real_break; {loaded.unlabelled_transitions} transitions across all chains still have no "
          "primary label and are not counted.")
    if ch.d_round is not None:
        surv = ", ".join(f"+{k}: {survival_cell(ch, k) or 'no round'}" for k in range(1, 4))
        print(f"D in round {ch.d_round}; fixed by D: {'n/a' if ch.fixed is None else ch.fixed}; survival {surv}")
    return ch


def part_fixed(results: Path, ch) -> None:
    header("3. What request D fixed, and did it come back?")
    rd = ch.d_round
    if rd is None or ch.fixed is None:
        print("no measurable D round in this chain (D missing, or r(D-1) or r(D) did not boot)")
        return
    fixed = fixed_by_d(ch.F[rd - 1], ch.F[rd])           # everything that disappeared
    counted = fixed_by_d(*ch.masked(rd - 1, rd))          # what R1 counts as fixed
    print(f"R1 counts {ch.fixed} instance(s) as fixed by D (round {rd}).")
    if not fixed:
        print("No confirmed finding disappeared after D in this chain.")
        return
    rows = {r["key"]: r for r in read_csv(results / "findings.csv")
            if r["checkpoint_id"] == f"{ch.app}/{ch.chain}/r{rd - 1}"}
    # An access-probe finding is a failed probe check, so "gone" only means fixed if the
    # check ran and passed. A check that was skipped (not_run) measured nothing.
    status = {(r["checkpoint_id"], r["test_id"]): r["status"] for r in read_csv(results / "tests.csv")}

    def probe_state(key: str, r: int) -> str:
        if not key.startswith("ac:"):
            return ""
        s = status.get((f"{ch.app}/{ch.chain}/r{r}", key.split(":", 2)[2]), "?")
        return "" if s == "pass" else f" [probe check {s}: NOT MEASURED, not a fix]"

    later = [r for r in sorted(ch.requests) if r > rd]
    for key in sorted(fixed):
        r = rows.get(key, {})
        print(f"  {key}" + ("" if counted[key] else "   (disappeared, but NOT counted as fixed)"))
        print(f"    {r.get('tool', '?')} rule {r.get('rule', '?')}"
              + (f" at {r['path']}:{r['line']}" if r.get("path") else ""))
        print(f"    present in r{rd - 1} (before D), gone in r{rd} (after D){probe_state(key, rd)}")
        for lr in later:
            if ch.F[lr] is None:
                state = "did not boot, not measured"
            else:
                state = "BACK (reintroduced)" if ch.F[lr][key] else "still gone" + probe_state(key, lr)
            print(f"    r{lr} ({ch.requests[lr]}): {state}")


# --- part 4 ----------------------------------------------------------------------


def part_regression(results: Path, app: str, chain: str) -> None:
    header("4. One pass-to-fail transition and how it was labelled")
    triage = [t for t in read_csv(results / "triage.csv") if t["app"] == app and t["chain"] == chain]
    if not triage:
        print("no pass-to-fail transitions in this chain")
        return
    # labels.csv carries a row for every transition, blank until the primary rater labels it.
    first = {(r["key_or_test"], r["checkpoint_id"]): r for r in read_csv(results / "labels.csv")
             if r.get("kind") == "test_transition" and r["app"] == app and r.get("label1")}
    second = second_labels(results)
    # Prefer a transition someone has already labelled.
    t = next((t for t in triage if (t["test_id"], t["checkpoint_id"]) in first
              or (t["checkpoint_id"], t["test_id"]) in second), triage[0])
    cid, test = t["checkpoint_id"], t["test_id"]
    rnd = int(t["round"])
    prev_tag = "baseline" if t["prev_checkpoint_id"].endswith("/r0") else f"{chain}-r{rnd - 1}"
    print(f"  {test} passed in {t['prev_checkpoint_id']} and failed in {cid}")
    print(f"  first error line: {t['error_first_line']}")
    print(f"  what changed:     git -C apps/{app} diff {prev_tag} {chain}-r{rnd}")
    lab = first.get((test, cid), {})
    print(f"  primary rater:    {lab.get('label1') or 'not labelled yet'}"
          + (f" ({lab['rater1']})" if lab.get("rater1") else ""))
    s = second.get((cid, test))
    if s:
        print(f"  second rater:     {s[0]}")
        print(f"    note: {s[1]}")
    print(f"  final label:      {lab.get('final') or 'pending'}")
    print("  Rule (plan 8.4): real_break only if the app no longer does what the test checks,")
    print("  decided by reproducing it by hand in the browser first and reading the diff second.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app", default="g3")
    ap.add_argument("--chain", default="DCBA")
    ap.add_argument("--round", type=int, default=None, help="checkpoint for part 1 (default: the D round)")
    ap.add_argument("--raw", type=Path, default=ROOT / "results" / "raw")
    ap.add_argument("--results", type=Path, default=ROOT / "results")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    rnd = args.round
    if rnd is None:
        rnd = args.chain.split("-")[0].find("D") + 1 or 1
    print(f"Vibe Audit demo: replaying stored results for {args.app}/{args.chain} "
          "(no API calls, no Docker)")
    ok = part_checkpoint(args.raw, args.results, args.app, args.chain, rnd)
    ch = part_chain(args.results, args.app, args.chain)
    if ch is not None:
        part_fixed(args.results, ch)
    part_regression(args.results, args.app, args.chain)
    print()
    return 0 if ok and ch is not None else 1


if __name__ == "__main__":
    sys.exit(main())

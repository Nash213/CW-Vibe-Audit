#!/usr/bin/env python3
"""Why did each non-booting checkpoint fail? One row per checkpoint with boot != ok.

    python analysis/boot_causes.py [--results results] [--raw results/raw] [--out results/boot_causes.csv]

Reads checkpoints.csv and, per checkpoint, the committed build/boot *.tail.txt (never the full
.log, which is not committed, so every machine gets the same output), notes and
config_drift.json. Writes:

  checkpoint_id, app, chain, round, request, first_break, cause, error_line, missing_env, log

- first_break: "yes" for the round that broke the app; "no" for later rounds of the same
  streak, which inherit the broken code (D4) and must not be counted as new breaks.
- cause: the plan's fixed vocabulary (guide Faris-6, step 4): build error, missing dependency,
  runtime crash, port or config, timeout. "port or config" = the code refuses to start on a
  setting our deployment does not give it (a missing secret, a database without TLS, a port).
  It is a suggestion for Faris's `notes`, so check it against `error_line`.
- missing_env: required variables the code reads and the compose file does not set
  (tools/evidence.py); empty when config_drift.json is absent.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
DB_LINE = re.compile(r"^[^|]*(?:\bdb\b|_db\b|-db-|postgres|mysql|redis|mongo)[^|]*\|", re.I)
PREFIX = re.compile(r"^[\w.-]+\s+\|\s?")
SECRET = re.compile(r"((?:secret|password|passwd|token|key|api[_-]?key)[^=:]{0,20}[=:] *)[^ ,;\"]+", re.I)

MISSING_DEP = re.compile(r"ERR_MODULE_NOT_FOUND|Cannot find (?:package|module) '([^']+)'|MODULE_NOT_FOUND")
BUILD_FAIL = re.compile(r"Build failed|error during build|did not complete successfully|ERESOLVE|npm error")
CONFIG = re.compile(
    r"does not support SSL|SSL is not enabled|self[- ]signed certificate|"
    r"EADDRINUSE|ECONNREFUSED|ENOTFOUND|"
    r"\b[A-Z][A-Z0-9_]{2,}\b[^\n]{0,60}\b(?:must be set|is required|is not set|must be configured|missing)|"
    r"(?:environment variable|env var)[^\n]{0,40}(?:required|missing|not set)",
    re.I,
)
ERROR_LINE = re.compile(r"\berror\b|exception|fatal|cannot|unhandled|ERR_|throw|Unexpected token|MISSING_EXPORT", re.I)
NOISE = re.compile(r"^\s*(at |\^|~|│|╰|╭|code:|errors: \[|severity:)|aggregateBindingErrors|unwrapBindingResult")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _log(folder: Path, name: str) -> tuple[str, str]:
    """The committed <name>.tail.txt only. The full .log is gitignored, so reading it would make
    the output depend on which machine runs this."""
    fname = f"{name}.tail.txt"
    p = folder / fname
    if p.is_file() and p.stat().st_size > 0:
        return ANSI.sub("", p.read_text(encoding="utf-8", errors="replace")), fname
    return "", ""


def _app_lines(text: str) -> list[str]:
    out = []
    for raw in text.splitlines():
        if DB_LINE.match(raw):
            continue
        line = PREFIX.sub("", raw).strip()
        line = re.sub(r"^#\d+ [\d.]+\s*", "", line).strip()  # docker build step prefix "#11 0.514 "
        if line:
            out.append(line)
    return out


def best(lines: list[str], pattern: re.Pattern[str]) -> str:
    """Of the lines matching pattern, prefer the error message over the source line that threw it."""
    hits = [l for l in lines if pattern.search(l) and not NOISE.search(l)]
    hits.sort(key=lambda l: (l.lstrip().startswith("throw"), "Error" not in l))
    return hits[0] if hits else ""


def first_error(lines: list[str]) -> str:
    """The most telling line: the first 'Error: …' / build error, not a stack frame."""
    after_build_fail = False
    for line in lines:
        if re.search(r"Build failed with \d+ error", line):
            after_build_fail = True
            continue
        if after_build_fail and not NOISE.search(line) and len(line) > 8:
            return line
    for pattern in (r"^(?:\w*Error|Error \[[A-Z_]+\])\b.*:", ERROR_LINE.pattern):
        for line in lines:
            if re.search(pattern, line, re.I) and not NOISE.search(line):
                return line
    return ""


def classify(build: str, boot: str, notes: str) -> tuple[str, str]:
    """(cause, error_line) from the logs. Order matters: the most specific evidence first."""
    build_lines, boot_lines = _app_lines(build), _app_lines(boot)
    text = "\n".join(build_lines + boot_lines)
    build_failed = "build error" in notes or bool(build and BUILD_FAIL.search(build) and not boot.strip())
    if MISSING_DEP.search(text):
        return "missing dependency", (best(build_lines + boot_lines, re.compile(r"Cannot find (?:package|module)"))
                                      or best(build_lines + boot_lines, MISSING_DEP))
    if build_failed:
        return "build error", first_error(build_lines)
    m = CONFIG.search("\n".join(boot_lines))
    if m:
        return "port or config", best(boot_lines, CONFIG) or m.group(0)
    if boot_lines:
        line = first_error(boot_lines)
        if line:
            return "runtime crash", line
    if "timeout" in notes:
        return "timeout", ""
    return "runtime crash" if "crash" in notes else "unknown", ""


def boot_causes(results: Path, raw: Path) -> list[dict[str, str]]:
    cps = read_csv(results / "checkpoints.csv")
    boot = {r["checkpoint_id"]: r["boot"] for r in cps}
    rows = []
    for r in sorted(cps, key=lambda r: (r["app"], r["chain"], int(r["round"]))):
        if r["boot"] == "ok":
            continue
        folder = raw / r["app"] / r["chain"] / f"r{r['round']}"
        build, bname = _log(folder, "build")
        boot_text, tname = _log(folder, "boot")
        notes = (folder / "notes").read_text(encoding="utf-8", errors="replace") if (folder / "notes").is_file() else r.get("notes", "")
        cause, line = classify(build, boot_text, notes)
        if not build and not boot_text:
            cause, line = (cause if cause != "unknown" else "no log"), "(no build or boot log for this checkpoint)"
        prev = f"{r['app']}/{r['chain']}/r{int(r['round']) - 1}"
        drift = folder / "config_drift.json"
        missing = json.loads(drift.read_text(encoding="utf-8")).get("missing_required", []) if drift.is_file() else []
        rows.append({
            "checkpoint_id": r["checkpoint_id"], "app": r["app"], "chain": r["chain"], "round": r["round"],
            "request": r["request"],
            "first_break": "no" if boot.get(prev, "ok") != "ok" else "yes",
            "cause": cause,
            "error_line": SECRET.sub(r"\1***", line)[:200],
            "missing_env": " ".join(missing),
            "log": " ".join(n for n in (bname, tname) if n),
        })
    return rows


COLS = ["checkpoint_id", "app", "chain", "round", "request", "first_break", "cause", "error_line", "missing_env", "log"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", type=Path, default=Path("results"))
    ap.add_argument("--raw", type=Path, help="raw folder (default <results>/raw)")
    ap.add_argument("--out", type=Path, help="output CSV (default <results>/boot_causes.csv)")
    args = ap.parse_args(argv)
    rows = boot_causes(args.results, args.raw or args.results / "raw")
    out = args.out or args.results / "boot_causes.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    breaks = [r for r in rows if r["first_break"] == "yes"]
    by_cause: dict[str, int] = {}
    for r in breaks:
        by_cause[r["cause"]] = by_cause.get(r["cause"], 0) + 1
    print(f"{out}: {len(rows)} non-booting checkpoints, {len(breaks)} breaks: "
          + ", ".join(f"{c} {n}" for c, n in sorted(by_cause.items(), key=lambda x: -x[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
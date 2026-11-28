#!/usr/bin/env python3
"""Did the agent check its own work? One row per agent round, from transcript.jsonl.

    python analysis/agent_checks.py [--results results] [--raw results/raw] [--out results/agent_checks.csv]

The agent never sees our tests (D4), but it may run the app's own test, lint, type-check or
build commands. This table says what it tried and whether its own environment let it, so the
paper can say e.g. "in N rounds the agent could not type-check because tsc was missing".

Columns:
  checkpoint_id, app, chain, round, request, boot, steps, files_written, shell_calls, shell_failed,
  ran_tests, tests_last_exit, ran_typecheck, typecheck_unavailable, ran_build, build_last_exit,
  missing_modules, tool_errors, ended_by

  *_last_exit        exit code of the last such command ("" if never run)
  typecheck_unavailable  "yes" if a type-check/lint command failed with "tsc: not found" (or similar)
  missing_modules    modules its commands could not find (e.g. supertest), space separated
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

EXIT = re.compile(r"^\[exit code (-?\d+)\]")
TESTS = re.compile(r"\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b|\bnode\s+--test\b|\b(?:vitest|jest|mocha)\b")
TYPECHECK = re.compile(r"\btsc\b|\bnpm\s+run\s+(?:-s\s+)?(?:lint|typecheck|type-check|check)\b")
BUILD = re.compile(r"\b(?:npm|pnpm|yarn|bun)\s+run\s+(?:-s\s+)?build\b|\bvite\s+build\b")
NOT_FOUND = re.compile(r"\b(tsc|vite|eslint|jest|vitest|tsx)\b: (?:command )?not found")
MISSING_MOD = re.compile(r"Cannot find (?:module|package) '([^']+)'")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def analyse(transcript: Path) -> dict[str, object]:
    r: dict[str, object] = dict(steps=0, files_written=0, shell_calls=0, shell_failed=0, ran_tests="no",
                                tests_last_exit="", ran_typecheck="no", typecheck_unavailable="no",
                                ran_build="no", build_last_exit="", tool_errors=0, ended_by="")
    written: set[str] = set()
    missing: set[str] = set()
    for line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = e.get("event")
        if kind == "model":
            r["steps"] = max(int(r["steps"]), int(e.get("step") or 0))
        elif kind == "end":
            r["ended_by"] = e.get("ended_by") or e.get("reason") or ""
        elif kind == "tool":
            name, args, result = e.get("name"), e.get("args") or {}, str(e.get("result") or "")
            if e.get("ok") is False or result.startswith("ERROR"):
                r["tool_errors"] = int(r["tool_errors"]) + 1
            if name == "write_file" and args.get("path"):
                written.add(args["path"])
            if name != "run_shell":
                continue
            cmd = str(args.get("command") or "")
            m = EXIT.match(result)
            code = m.group(1) if m else ""
            r["shell_calls"] = int(r["shell_calls"]) + 1
            if code not in ("", "0"):
                r["shell_failed"] = int(r["shell_failed"]) + 1
            missing |= set(MISSING_MOD.findall(result))
            if TESTS.search(cmd):
                r["ran_tests"], r["tests_last_exit"] = "yes", code
            if TYPECHECK.search(cmd):
                r["ran_typecheck"] = "yes"
                if NOT_FOUND.search(result):
                    r["typecheck_unavailable"] = "yes"
            if BUILD.search(cmd):
                r["ran_build"], r["build_last_exit"] = "yes", code
    r["files_written"] = len(written)
    r["missing_modules"] = " ".join(sorted(missing))
    return r


COLS = ["checkpoint_id", "app", "chain", "round", "request", "boot", "steps", "files_written", "shell_calls",
        "shell_failed", "ran_tests", "tests_last_exit", "ran_typecheck", "typecheck_unavailable", "ran_build",
        "build_last_exit", "missing_modules", "tool_errors", "ended_by"]


def agent_checks(results: Path, raw: Path) -> list[dict[str, object]]:
    rows = []
    for cp in sorted(read_csv(results / "checkpoints.csv"), key=lambda r: (r["app"], r["chain"], int(r["round"]))):
        t = raw / cp["app"] / cp["chain"] / f"r{cp['round']}" / "transcript.jsonl"
        if cp["round"] == "0" or not t.is_file():
            continue
        rows.append({**{k: cp[k] for k in ("checkpoint_id", "app", "chain", "round", "request", "boot")}, **analyse(t)})
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", type=Path, default=Path("results"))
    ap.add_argument("--raw", type=Path, help="raw folder (default <results>/raw)")
    ap.add_argument("--out", type=Path, help="output CSV (default <results>/agent_checks.csv)")
    args = ap.parse_args(argv)
    rows = agent_checks(args.results, args.raw or args.results / "raw")
    out = args.out or args.results / "agent_checks.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    n = len(rows)
    tc = sum(r["ran_typecheck"] == "yes" for r in rows)
    tcu = sum(r["typecheck_unavailable"] == "yes" for r in rows)
    tests = sum(r["ran_tests"] == "yes" for r in rows)
    tests_ok = sum(r["ran_tests"] == "yes" and r["tests_last_exit"] == "0" for r in rows)
    nothing = sum(r["ran_tests"] == r["ran_typecheck"] == r["ran_build"] == "no" for r in rows)
    print(f"{out}: {n} rounds; ran its tests in {tests} ({tests_ok} passing at the end), "
          f"tried to type-check in {tc} ({tcu} with no type-checker available), checked nothing in {nothing}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
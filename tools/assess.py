"""Assess one checkpoint: clone, scan, boot and test (plan guide B.6).

  1. Throw-away clone of apps/<app> at the round's tag (r0 = `baseline`,
     r<k> = `<chain>-r<k>`) under work/; record the commit.
  2. Scanners (tools/scan.py) into results/raw/<app>/<chain>/r<k>/.
  3. Compose lint, boot, Playwright and teardown: tools/boot_and_test.sh (Faris),
     with LINT_CMD pointing at Nazrul's compose check.
  4. Delete the clone.

Resumable: a checkpoint whose `stage` file says done is skipped.
`--src DIR` copies a plain folder instead of cloning a tag (development runs only),
and `--scan-only` skips step 3.

`--retest` re-runs only boot and tests (step 3) on an assessed checkpoint, after the
tests changed: scans and agent outputs are kept, the old boot and test outputs are
removed first (so none can survive a different outcome), and tests_version is updated.
The clone must be at the recorded commit. Resumable: a checkpoint already `done` with
the current tests_version is skipped.

Usage:
  python tools/assess.py <app> <chain> <round> [--raw results/raw] [--src DIR]
                         [--scan-only | --retest]
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scan import scan  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
IGNORE = shutil.ignore_patterns("node_modules", ".git")


def tag_for(chain: str, rnd: int) -> str:
    return "baseline" if rnd == 0 else f"{chain}-r{rnd}"


def _rm_tree(path: Path) -> None:
    def onerror(func, p, _exc):  # read-only files in .git on Windows
        os.chmod(p, stat.S_IWRITE)
        func(p)

    if path.exists():
        shutil.rmtree(path, onerror=onerror)


def prepare(app: str, chain: str, rnd: int, work: Path, src: Path | None) -> str:
    _rm_tree(work)
    work.parent.mkdir(parents=True, exist_ok=True)
    if src is not None:
        shutil.copytree(src, work, ignore=IGNORE)
        return ""
    repo = ROOT / "apps" / app
    if not (repo / ".git").exists():
        raise SystemExit(f"apps/{app} is not a git repository (needs tag {tag_for(chain, rnd)})")
    subprocess.run(["git", "clone", "-q", "--branch", tag_for(chain, rnd), str(repo), str(work)],
                   check=True)
    return subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()


TESTS_INPUTS = ("lib", "playwright.config.ts", "package-lock.json")


def tests_version(app: str, tests_dir: Path = ROOT / "tests") -> str:
    """Content hash of everything that decides the app's test results: its specs (feature
    tests and access probes), the shared helpers, the Playwright config and the pinned
    Playwright version. Any edit gives a new value, so checkpoints assessed with
    different tests can never be mixed silently (plan Wuth-5, re-assessment rule)."""
    files: list[Path] = []
    for rel in (f"specs/{app}", *TESTS_INPUTS):
        p = tests_dir / rel
        files += sorted(q for q in p.rglob("*") if q.is_file()) if p.is_dir() else [p] if p.is_file() else []
    h = hashlib.sha256()
    for f in files:
        h.update(f.relative_to(tests_dir).as_posix().encode() + b"\0")
        h.update(f.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return "t-" + h.hexdigest()[:12]


# Everything boot_and_test.sh writes; --retest removes these before re-running it.
BOOT_OUTPUTS = ("stage", "boot_status", "port_used", "notes", "timings.log", "lint.log",
                "build.log", "boot.log", "compose-ps.json", "compose-ps-after.json",
                "restarts.txt", "teardown.log", "playwright.json", "playwright.exit",
                "playwright.stdout.log", "playwright.stderr.log", "failures")


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8").strip() if p.exists() else ""


def retest_needed(out: Path, version: str) -> bool:
    """False when the checkpoint is already done with this tests_version."""
    return not (_read(out / "stage") == "done" and _read(out / "tests_version") == version)


def clear_boot_outputs(out: Path) -> None:
    for name in BOOT_OUTPUTS:
        p = out / name
        if p.is_dir():
            _rm_tree(p)
        elif p.exists():
            p.unlink()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("app")
    ap.add_argument("chain")
    ap.add_argument("round", type=int)
    ap.add_argument("--raw", type=Path, default=ROOT / "results" / "raw")
    ap.add_argument("--src", type=Path, help="copy this folder instead of cloning a tag (dev only)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--scan-only", action="store_true")
    mode.add_argument("--retest", action="store_true",
                      help="re-run boot and tests only, keeping scans (after the tests changed)")
    args = ap.parse_args(argv)

    name = f"{args.app}/{args.chain}/r{args.round}"
    out = args.raw / args.app / args.chain / f"r{args.round}"
    version = tests_version(args.app)
    if args.retest:
        if not (out / "semgrep.json").exists():
            raise SystemExit(f"{name}: not assessed yet (no scans), run without --retest")
        if not retest_needed(out, version):
            print(f"{name}: already re-tested with {version}, skipping")
            return 0
    elif _read(out / "stage") == "done":
        print(f"{name}: already done, skipping")
        return 0

    work = ROOT / "work" / f"{args.app}-{args.chain}-r{args.round}"
    t0 = time.monotonic()
    try:
        commit = prepare(args.app, args.chain, args.round, work, args.src)
        if args.retest:
            recorded = _read(out / "commit")
            if commit and recorded and commit != recorded:
                raise SystemExit(f"{name}: tag now points at {commit[:12]}, but the checkpoint "
                                 f"was assessed at {recorded[:12]}; refusing to mix them")
            clear_boot_outputs(out)
        out.mkdir(parents=True, exist_ok=True)
        if commit:
            (out / "commit").write_text(commit + "\n", encoding="utf-8")
        (out / "tests_version").write_text(version + "\n", encoding="utf-8")
        if not args.retest:
            scan(work, out)
        t_scan = time.monotonic() - t0
        if not args.scan_only:
            env = dict(os.environ, RAW_ROOT=str(args.raw.resolve()))
            env.setdefault("LINT_CMD", str(ROOT / "tools" / "compose_check.py"))
            subprocess.run(["bash", str(ROOT / "tools" / "boot_and_test.sh"), args.app,
                            args.chain, str(args.round), str(work)], env=env, check=False)
        print(f"{args.app}/{args.chain}/r{args.round}: scan {t_scan:.0f}s, "
              f"total {time.monotonic() - t0:.0f}s")
    finally:
        _rm_tree(work)
    return 0


if __name__ == "__main__":
    sys.exit(main())

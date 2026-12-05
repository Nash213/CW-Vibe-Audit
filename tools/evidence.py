#!/usr/bin/env python3
"""Per-checkpoint evidence for the analysis, written beside the other raw outputs.

Called by tools/assess.py on the throw-away clone of a round (it can also be run by hand on
any clone). Read-only on the clone. Writes into results/raw/<app>/<chain>/r<k>/:

  diffstat.txt       `git diff --stat` from the previous round's tag to this one
  diff.patch         the full diff (lockfiles left out, capped at MAX_PATCH bytes), because
                     transcript.jsonl keeps only the first 500 characters of each written file
  config_drift.json  environment variables the code reads, which of them it refuses to start
                     without, which the compose file provides, and the required ones missing
                     (the cause of "D made the app fail fast on a setting we never gave it")

Usage: python3 tools/evidence.py <workdir> <chain> <round> <out_dir>
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

MAX_PATCH = 2_000_000  # bytes; a bigger diff is cut and marked
LOCKFILES = ("package-lock.json", "bun.lock", "bun.lockb", "yarn.lock", "pnpm-lock.yaml")
CODE_EXT = {".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".tsx", ".jsx"}
SKIP_DIRS = {"node_modules", ".git", "dist", "build", ".next", "coverage", "test", "tests", "__tests__"}
COMPOSE_NAMES = ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")

# process.env.NAME, process.env['NAME'], process.env["NAME"], import.meta.env.NAME
ENV_READ = re.compile(r"""(?:process\.env|import\.meta\.env)(?:\.([A-Z][A-Z0-9_]*)|\[\s*['"]([A-Z][A-Z0-9_]*)['"]\s*\])""")
# const { A, B: b } = process.env
ENV_DESTRUCT = re.compile(r"""\{([^}]*)\}\s*=\s*process\.env\b""")
# const secret = process.env.JWT_SECRET;   (an alias; a "|| default" or "?? default" means not required)
ENV_ALIAS = re.compile(r"""\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::\s*[\w<>| ]+)?=\s*process\.env(?:\.([A-Z][A-Z0-9_]*)|\[\s*['"]([A-Z][A-Z0-9_]*)['"]\s*\])([^\n]*)""")
FAIL_FAST = re.compile(r"\bthrow\b|process\.exit\(")
IF_COND = re.compile(r"\bif\s*\((.*)\)")
NEGATED = re.compile(r"!\s*(?:process\.env\.)?([A-Za-z_$][\w$]*)")
MIN_LEN = re.compile(r"(?:process\.env\.)?([A-Za-z_$][\w$]*)\??\.length\s*<=?\s*(\d+)")
COND_LOOKBACK = 3  # lines above a throw/exit searched for its if (...)


def tag_for(chain: str, rnd: int) -> str:
    return "baseline" if rnd == 0 else f"{chain}-r{rnd}"


def _git(work: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(work), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


# ------------------------------------------------------------------- diff ---

def write_diff(work: Path, chain: str, rnd: int, out: Path) -> str:
    """diffstat.txt + diff.patch against the previous round. Returns a one-line summary."""
    if rnd == 0:
        (out / "diffstat.txt").write_text("baseline: no previous round\n", encoding="utf-8", newline="\n")
        return "baseline"
    prev = tag_for(chain, rnd - 1)
    if _git(work, "rev-parse", "-q", "--verify", f"refs/tags/{prev}").returncode != 0:
        (out / "diffstat.txt").write_text(f"previous tag {prev} not found in the clone\n", encoding="utf-8", newline="\n")
        return f"no tag {prev}"
    stat = _git(work, "diff", "--stat=200", prev, "HEAD")
    (out / "diffstat.txt").write_text(f"{prev}..{tag_for(chain, rnd)}\n{stat.stdout}", encoding="utf-8", newline="\n")
    excludes = [f":(exclude,glob)**/{name}" for name in LOCKFILES]
    patch = _git(work, "diff", "--no-color", prev, "HEAD", "--", ".", *excludes).stdout
    if len(patch.encode("utf-8")) > MAX_PATCH:
        patch = patch.encode("utf-8")[:MAX_PATCH].decode("utf-8", "ignore") + "\n[diff cut at 2 MB]\n"
    (out / "diff.patch").write_text(patch, encoding="utf-8", newline="\n")
    last = stat.stdout.strip().splitlines()[-1:] or ["no changes"]
    return last[0].strip()


# ----------------------------------------------------------- config drift ---

def _code_files(work: Path):
    for p in work.rglob("*"):
        if p.suffix in CODE_EXT and p.is_file() and not (SKIP_DIRS & set(p.relative_to(work).parts[:-1])):
            yield p


def env_reads(work: Path) -> tuple[set[str], dict[str, dict[str, Any]]]:
    """All env names the app code reads, and those it refuses to start or run without:
    name -> {"where": file:line of the throw/exit, "min_length": N or None}.
    "Required" means a throw/exit guarded by a negated test of the variable (or of an alias
    assigned from it without a default), e.g. `if (!JWT_SECRET || JWT_SECRET.length < 32) throw`."""
    read: set[str] = set()
    required: dict[str, dict[str, Any]] = {}
    for f in _code_files(work):
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        alias: dict[str, str] = {}
        for line in lines:
            read |= {a or b for a, b in ENV_READ.findall(line)}
            for m in ENV_DESTRUCT.finditer(line):
                for part in m.group(1).split(","):
                    name, _, local = part.partition(":")
                    name, local = name.strip(), (local.strip() or name.strip())
                    if re.fullmatch(r"[A-Z][A-Z0-9_]*", name) and "=" not in local:
                        read.add(name)
                        alias[local] = name
            for m in ENV_ALIAS.finditer(line):
                if not re.search(r"\|\||\?\?", m.group(4)):
                    alias[m.group(1)] = m.group(2) or m.group(3)
        for i, line in enumerate(lines):
            if not FAIL_FAST.search(line):
                continue
            cond = None
            for j in range(i, max(-1, i - COND_LOOKBACK - 1), -1):
                m = IF_COND.search(lines[j])
                if m:
                    cond = m.group(1)
                    break
            if cond is None:
                continue
            where = f"{f.relative_to(work).as_posix()}:{i + 1}"
            mins = {alias.get(v, v): int(n) for v, n in MIN_LEN.findall(cond)}
            for var in NEGATED.findall(cond):
                env = alias.get(var) or (var if re.fullmatch(r"[A-Z][A-Z0-9_]*", var) and var in read else None)
                if env:
                    required.setdefault(env, {"where": where, "min_length": mins.get(env)})
    return read, required


def compose_env(work: Path) -> tuple[str | None, dict[str, dict[str, int | None]]]:
    """Environment per compose service as {key: length of the value or None}, no interpolation.
    Only lengths are kept, never values (they are secrets)."""
    path = next((work / n for n in COMPOSE_NAMES if (work / n).is_file()), None)
    if path is None:
        return None, {}
    try:  # docker compose resolves anchors, env_file and both environment syntaxes
        r = subprocess.run(["docker", "compose", "-f", str(path), "config", "--format", "json",
                            "--no-env-resolution", "--no-interpolate"],
                           capture_output=True, text=True, timeout=60, cwd=work)
        if r.returncode == 0:
            services = json.loads(r.stdout).get("services") or {}
            return path.name, {
                s: {k: (None if val is None else len(str(val))) for k, val in (v.get("environment") or {}).items()}
                for s, v in services.items()
            }
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        pass
    return path.name, _compose_env_fallback(path.read_text(encoding="utf-8", errors="replace"))


def _compose_env_fallback(text: str) -> dict[str, dict[str, int | None]]:
    """Plain-text reading of `services: <name>: environment:` (map or list form)."""
    out: dict[str, dict[str, int | None]] = {}
    top, service, in_env, env_indent = None, None, False, 0
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        if indent == 0:
            top, service, in_env = line.rstrip(":"), None, False
            continue
        if top != "services":
            continue
        if indent == 2 and line.endswith(":") and not line.startswith("-"):
            service, in_env = line[:-1].strip("'\""), False
            out.setdefault(service, {})
            continue
        if service and line.startswith("environment:"):
            in_env, env_indent = True, indent
            continue
        if in_env:
            if indent <= env_indent:
                in_env = False
                continue
            m = re.match(r"""-?\s*['"]?([A-Za-z_][A-Za-z0-9_]*)['"]?\s*[:=]\s*(.*)$""", line)
            if m:
                val = m.group(2).strip().strip("'\"")
                out[service][m.group(1)] = len(val) if val else None
    return out


def write_config_drift(work: Path, out: Path) -> dict[str, Any]:
    read, required = env_reads(work)
    compose_file, per_service = compose_env(work)
    provided: dict[str, int | None] = {}
    for env in per_service.values():
        for k, n in env.items():
            provided[k] = n if provided.get(k) is None else max(provided[k] or 0, n or 0)
    dotenv = sorted({m.group(1) for f in (work / ".env",) if f.is_file()
                     for m in re.finditer(r"^\s*([A-Z][A-Z0-9_]*)\s*=", f.read_text(errors="replace"), re.M)})
    missing = sorted(n for n in required if n not in provided and n not in dotenv)
    too_short = sorted(
        n for n, r in required.items()
        if r["min_length"] is not None and provided.get(n) is not None and provided[n] < r["min_length"]
    )
    result = {
        "compose_file": compose_file,
        "compose_env": {s: sorted(v) for s, v in sorted(per_service.items())},
        "dotenv_keys": dotenv,
        "env_read": sorted(read),
        "required": dict(sorted(required.items())),
        "missing_required": missing,
        "too_short": too_short,
    }
    (out / "config_drift.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    return result


def _drift_summary(r: dict[str, Any]) -> str:
    return f"missing {r['missing_required'] or 'none'}, too short {r['too_short'] or 'none'}"


def collect(work: Path, chain: str, rnd: int, out: Path) -> str:
    """Write all evidence files. Never raises: evidence must not stop an assessment."""
    out.mkdir(parents=True, exist_ok=True)
    parts = []
    for name, fn in (("diff", lambda: write_diff(work, chain, rnd, out)),
                     ("drift", lambda: _drift_summary(write_config_drift(work, out)))):
        try:
            parts.append(f"{name}: {fn()}")
        except Exception as e:  # noqa: BLE001 - logged, never fatal
            parts.append(f"{name}: ERROR {type(e).__name__}: {e}")
            (out / f"evidence-{name}.err").write_text(f"{type(e).__name__}: {e}\n", encoding="utf-8", newline="\n")
    return "; ".join(parts)


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print(__doc__.split("Usage: ")[1].splitlines()[0], file=sys.stderr)
        return 2
    print(collect(Path(argv[1]), argv[2], int(argv[3]), Path(argv[4])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
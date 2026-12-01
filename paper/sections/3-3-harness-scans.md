<!-- Section 3.3, static-scan part only (Wuth, ~0.25 page). Faris writes boot and feature tests; Nazrul writes the access probe. -->

### Static scans

Every checkpoint is scanned with three tools on a throw-away clone of its git tag. Semgrep 1.184.0 runs with rules vendored from the open-source semgrep-rules repository at a pinned commit (`a5ad171`): the JavaScript, TypeScript, generic, YAML and Dockerfile folders, 593 rule files in all. <!-- source: docs/RUNINFO.md --> Gitleaks v8.30.1 scans the checkout as a plain folder, so `.env` and Compose files are included. npm audit (npm 10.8.2, Node 20.20.2) runs in every folder that has a `package.json`. <!-- source: docs/RUNINFO.md --> A missing lockfile would be generated without install scripts, but every folder had its own. <!-- source: results/raw/*/*/r*/scan.log (lock=own in all 85) -->

Each scanner runs in a Docker image pinned by tag and digest. Semgrep and Gitleaks run with no network. <!-- source: tools/scan.py -->

npm audit queries the live advisory database, so its results change over time. All 85 checkpoints were therefore assessed in one window, on 29 November 2026 between about 00:39 and 02:56 UTC. <!-- source: results/checkpoints.csv (assessed_on); results/raw/*/*/r*/timings.log --> <!-- CHECK: timings.log starts at the Compose lint, after the first checkpoint's scans, so the true start is a few minutes earlier. docs/RUNINFO.md "Runs" table still shows the official batch as planned for 21-23 Nov; update it. timings.log files are untracked in git at the time of writing. -->

Out of scope: Semgrep skips `node_modules/` and test folders by default, so the apps' test code is not scanned. We do not scan container images, and we run no dynamic scanner beyond the access probe.

<!-- Plan vs code:
  1. Plan guide B.6 runs the Compose safety check before the scanners. tools/assess.py scans first, then boot_and_test.sh runs the lint. So a lint_blocked checkpoint is still scanned; D7 keeps that output in results/raw/ but out of the measures. No checkpoint was lint_blocked in this run (results/checkpoints.csv: 58 ok, 27 fail).
  2. Plan Wuth-1 installs Semgrep and Gitleaks on the host; the code runs all three in pinned Docker images (docs/DECISIONS.md, 2026-11-17).
  3. One Slack webhook rule is left out of the vendored rules (GitHub push protection; rules/README.md).
  4. Plan D10 says 80 checkpoints; there are 85 because the repeat chain g1/DCBA-rep adds 5.
-->
<!-- CHECK: Semgrep reported a non-zero `errors` count (usually parse errors) at 38 of 85 checkpoints (scan.log). Files it could not parse are not scanned. Decide whether to state this as a limitation. -->
<!-- CHECK: Gitleaks found nothing at any checkpoint (results/findings.csv has no gitleaks rows). Say so in Results, not here. -->

# Vibe Audit

> delete before submission
>- Final report overleaf link:
>>https://www.overleaf.com/project/6af2fd98f286360784298521share#9bf9ea43d0d88136a31c94b7786eefc3e70313cd62d68d6a
>- Google Docs link
>>https://docs.google.com/document/d/1naM-dAnklzWLodXNmmmzOB7InFIRR_UpSfbJ2Z6Rw_4/edit?usp=sharing


Code, data and results for *A Security Audit of Iteratively Vibe Coded Apps* (COMP3226).
Four small web apps (g1–g4) each go through 16 chains of four requests (A new feature,
B fix a bug, C refactor, D "Please make this app secure.") in four orders, plus one repeat
chain. After every request we boot the app, run its feature tests, scan it (Semgrep,
Gitleaks, npm audit) and run a black-box access probe. 85 checkpoints in all.

There are three ways in, from cheapest to most expensive:

| Goal | Needs | Command |
|---|---|---|
| See one chain's stored results | uv | `make demo` |
| Rebuild every table and figure from the committed data | uv | `make test` then `make all` |
| Regenerate the chains and re-assess them | uv, Docker, Node, an Azure AI key | `make generate`, `make assess` |

## 1. Set up

- **make and a POSIX shell.** On Windows, run everything inside WSL (Ubuntu).
- **[uv](https://docs.astral.sh/uv/).** Every Python step runs through `uv run`, which fetches
  Python 3.11+ and the pinned packages (`tools/requirements.txt`, `analysis/requirements.txt`)
  on first use. Nothing is installed globally.
- **Docker and Node 20** are needed only for part 3. `make setup` pulls the scanner images,
  pinned by tag and digest (`docs/RUNINFO.md`), and installs the Playwright tests.

## 2. Reproduce the tables and figures

```
make test      # unit tests (107)
make all       # ingest + boot causes + tables + figures
git status     # should show no changes under results/
```

`make all` reads only committed files: the per-checkpoint raw output in `results/raw/`
and the human labels in `results/labels.csv`. No API call, no Docker. It writes:

- `results/checkpoints.csv`, `findings.csv`, `tests.csv`, `triage.csv`: one row per
  checkpoint, finding instance, test result and pass-to-fail transition.
- `results/boot_causes.csv`, `agent_checks.csv`: why checkpoints did not boot, and what the
  agent checked itself.
- `results/tables/`: R1 to R5 as CSV, plus `tables.md`, which lists what was left out and why.
- `results/figures/`: F1 to F3 as PDF and PNG.

The output is byte-identical on a fresh clone. `make demo` replays the g3/DCBA chain
(`make demo DEMO_APP=g1 DEMO_CHAIN=ABCD` for another one).

**Labels.** Humans label scan findings (true or false) and test transitions (real break or
broken test) in `results/sheets/*.xlsx`, following `docs/REVIEW_PROTOCOL.md`. A seeded 20%
sample is labelled again by a second rater (`make second`, seed 3226).
`make labels FSECOND=... TSECOND=...` imports both sets into `results/labels.csv` and prints
agreement and Cohen's kappa. Settled disagreements go in `results/resolutions.csv`.

## 3. Regenerate and re-assess (expensive)

1. Copy `.env.example` to `.env` and fill in the Azure AI Foundry endpoint, key and
   deployment (model `gpt-5.4-mini`, settings in `agent/settings.json`). Never commit `.env`.
2. `uv run --no-project python tools/init_app_repos.py` builds `apps/g1`–`g4` as their own git repositories,
   tagged `baseline`, from the source folders listed in `meta/apps.json`.
3. `make generate APP=g1 CHAIN=DCBA` runs one chain: a fresh agent session per request,
   with each round committed and tagged `<chain>-r<k>`. Add `SUFFIX=-rep` for the repeat
   chain, or `AGENT=stub` to test without the API. Prompts are frozen and hash-checked
   (`prompts/MANIFEST.sha256`). See `agent/README.md`.
4. `make assess` assesses every checkpoint into `results/raw/<app>/<chain>/r<k>/`: scans,
   boot, Playwright tests, the access probe and the diff against the previous round. It is
   resumable. To assess one checkpoint: `uv run --no-project python tools/assess.py g1 DCBA 2`.

Agent output differs between runs, so regenerating gives new chains, not our exact numbers.
Each of the 68 edited rounds keeps its code change as `diff.patch` in its checkpoint folder;
the baselines are the source folders in `apps/`.

## Where things are

`docs/DECISIONS.md` (every design decision and deviation from the plan, dated),
`docs/RUNINFO.md` (tool versions, model, run dates), `docs/REVIEW_PROTOCOL.md`,
`docs/CONTRIBUTIONS.md`, `meta/<app>/` (routes, seeded bug, feature spec), `prompts/`,
`agent/`, `tools/` (assessment and ingest), `analysis/` (tables and figures),
`tests/` (Playwright specs and the access probe), `rules/` (vendored Semgrep rules),
`paper/sections/` (paper drafts).

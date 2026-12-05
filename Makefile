# Vibe Audit workflow. Target names and meanings are fixed (plan Wuth-1, step 2).
# Targets whose scripts do not exist yet say so and fail, rather than doing nothing.

PY      ?= uv run --no-project python
PYPLOT  ?= uv run --no-project --with-requirements analysis/requirements.txt python
PYSHEET ?= uv run --no-project --with-requirements tools/requirements.txt python
PYTEST  ?= uv run --no-project --with pytest --with-requirements analysis/requirements.txt --with-requirements tools/requirements.txt python -m pytest -p no:cacheprovider
RAW     ?= results/raw
OUT     ?= results

.PHONY: setup test generate assess evidence causes ingest sheets second labels tables figures all demo

## setup: pull the pinned scanner images (versions in docs/RUNINFO.md)
setup:
	docker pull semgrep/semgrep:1.184.0
	docker pull ghcr.io/gitleaks/gitleaks:v8.30.1
	docker pull node:20.20.2-alpine
	cd tests && npm ci

## test: unit tests for keys, measures, parser, ingest and the transition lister
test:
	$(PYTEST) -q tools/tests analysis/tests

## generate: one chain through the agent: make generate APP=g1 CHAIN=DCBA [AGENT=stub] [SUFFIX=-rep]
## (resumable: re-run the same command after a crash; see tools/run_chain.py)
AGENT   ?= real
SUFFIX  ?=
AGENTPY ?= uv run --no-project --with-requirements agent/requirements.txt python
generate:
	@test -n "$(APP)" -a -n "$(CHAIN)" || { echo "usage: make generate APP=g1 CHAIN=DCBA [AGENT=stub] [SUFFIX=-rep]" >&2; exit 1; }
	$(AGENTPY) tools/run_chain.py $(APP) $(CHAIN) --agent $(AGENT) $(if $(SUFFIX),--suffix=$(SUFFIX))

## assess: official assessment batch over every checkpoint (Wuth)
## (every round tag of g1-g4 plus r0 per chain; resumable; on WSL: make assess PY=python3)
## one checkpoint: $(PY) tools/assess.py <app> <chain> <round>
assess:
	$(PY) tools/assess_batch.py --raw $(RAW) $(if $(APPS),--apps $(APPS)) $(if $(CHAINS),--chains $(CHAINS))

## evidence: diff.patch, diffstat.txt, config_drift.json for every checkpoint (tools/evidence.py)
## (assess writes them too; this backfills an earlier run without booting anything)
evidence:
	$(PY) tools/assess_batch.py --raw $(RAW) --evidence-only $(if $(APPS),--apps $(APPS)) $(if $(CHAINS),--chains $(CHAINS))

## causes: why checkpoints did not boot, and what the agent checked itself
## -> results/boot_causes.csv, results/agent_checks.csv
causes:
	$(PY) analysis/boot_causes.py --results $(OUT) --raw $(RAW)
	$(PY) analysis/agent_checks.py --results $(OUT) --raw $(RAW)

## ingest: raw results -> checkpoints.csv, findings.csv, tests.csv, then triage.csv
ingest:
	$(PY) tools/ingest.py --raw $(RAW) --out $(OUT)
	$(PY) tools/transitions.py --results $(OUT)

## sheets: blank labelling sheets into results/sheets/ (tools/make_label_sheets.py)
sheets:
	$(PYSHEET) tools/make_label_sheets.py findings --findings $(OUT)/findings.csv --raw $(RAW) --out $(OUT)/sheets/findings.xlsx
	$(PYSHEET) tools/make_label_sheets.py transitions --triage $(OUT)/triage.csv --out $(OUT)/sheets/transitions.xlsx

## second: seeded, stratified 20% second-rater sheets (tools/sample_second.py, N-8)
## seed recorded in docs/DECISIONS.md; change it only with a new decision entry
SEED    ?= 3226
second:
	$(PYSHEET) tools/sample_second.py --sheet $(OUT)/sheets/findings.xlsx --seed $(SEED) --keys-out $(OUT)/sheets/sample_findings.csv --out $(OUT)/sheets/findings_second.xlsx
	$(PYSHEET) tools/sample_second.py --sheet $(OUT)/sheets/transitions.xlsx --seed $(SEED) --keys-out $(OUT)/sheets/sample_transitions.csv --out $(OUT)/sheets/transitions_second.xlsx

## labels: completed sheets -> results/labels.csv (tools/import_labels.py)
## second-rater sheets: make labels FSECOND=<sheet>.xlsx TSECOND=<sheet>.xlsx
## settled disagreements and resolved unsures go in results/resolutions.csv
labels:
	$(PYSHEET) tools/import_labels.py --findings $(OUT)/sheets/findings.xlsx --transitions $(OUT)/sheets/transitions.xlsx $(if $(FSECOND),--findings-second $(FSECOND)) $(if $(TSECOND),--transitions-second $(TSECOND)) --resolutions $(OUT)/resolutions.csv --out $(OUT)/labels.csv

## tables: R1 to R3 from the CSVs into results/tables/ (analysis/tables.py, Wuth-6)
## R4 (agreement) from analysis/agreement.py; R5 (repeat run) from analysis/repeat_run.py
tables:
	$(PY) analysis/tables.py --results $(OUT) --out $(OUT)/tables
	$(PY) analysis/agreement.py --results $(OUT) --out $(OUT)/tables
	$(PY) analysis/repeat_run.py --results $(OUT) --out $(OUT)/tables

## figures: F1 to F3 as PDF and PNG into results/figures/ (analysis/figures.py, Wuth-6)
figures:
	$(PYPLOT) analysis/figures.py --results $(OUT) --out $(OUT)/figures

## all: ingest + tables + figures from existing raw results and labels
all: ingest causes tables figures

## demo: replay one chain's stored results, no API call or Docker (tools/demo.py, Wuth-7)
## make demo [DEMO_APP=g3] [DEMO_CHAIN=DCBA] [DEMO_ROUND=1]  (round defaults to the D round)
DEMO_APP   ?= g3
DEMO_CHAIN ?= DCBA
DEMO_ROUND ?=
demo:
	$(PYSHEET) tools/demo.py --raw $(RAW) --results $(OUT) --app $(DEMO_APP) --chain $(DEMO_CHAIN) $(if $(DEMO_ROUND),--round $(DEMO_ROUND))

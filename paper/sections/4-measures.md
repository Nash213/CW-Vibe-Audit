<!-- Section 4, measures and key matching (Wuth, ~0.45 page). Nazrul writes the review protocol, second rating and kappa part (placeholder below). -->

## 4 Measures and review

### 4.1 Finding keys

Request C moves code between files, so keys omit path and line number. A Semgrep key is the rule id plus a truncated SHA-256 hash of the matched lines, whitespace removed. A Gitleaks key is the rule id plus a hash of the secret, which is never stored. An npm audit key is package plus advisory URL; a probe finding is keyed by app and test id. <!-- source: tools/keys.py --> Identical code can occur twice, so round $r$'s findings form a multiset $F_r$. Keys that reviewers link in `links.csv` are merged per app. <!-- source: analysis/tables.py --> None were linked. <!-- source: results/links.csv --> The 85 checkpoints gave 3,464 instances under 396 keys. <!-- source: results/findings.csv (keys counted per app: 388 Semgrep, 7 probe, 1 npm audit); results/checkpoints.csv -->

### 4.2 Measures

$r_D$ is the round of request D; $-$ and $\cap$ are multiset operations (Table 2). <!-- CHECK: table number. Plan Section 9 calls the definitions "Table 2"; the brief calls them "Table 3" (the numbering in plan Section 2.5). -->

| Measure | Definition |
|---|---|
| Fixed by D | $X_D = F_{r_D-1} - F_{r_D}$ |
| Reintroduced at $r > r_D$ | $(F_r - F_{r_D}) \cap X_D$ |
| Survival at $+k$ | $1 - \lvert\text{reintro.}\rvert / \lvert X_D\rvert$, $k \le 3$; n/a if $X_D = \emptyset$ |
| New findings at $r$ | $F_r - F_{r-1}$, incl. reintroduced (D8) |
| Regression at $r$ | passed at $r-1$, fails at $r$, labelled `real_break` |
| Did not boot | no HTTP 200 from home page within 120 s |
| Damage of X | mean (new + regressions) over rounds after D applying X |

<!-- Reintroduced/survival definitions: docs/DECISIONS.md (2026-11-17). --> Flaky tests count as passes; a persistent failure counts once. <!-- source: tools/transitions.py --> Damage is also reported for the first round after D only (D9a). <!-- source: results/tables/R2.csv -->

A round that did not boot has no findings or test results (D7). Any measure needing such a round is n/a and excluded from means, which state their $n$. <!-- source: analysis/tables.py --> 27 of 85 checkpoints did not boot. <!-- source: results/checkpoints.csv -->

Only confirmed findings enter $F_r$: Semgrep and Gitleaks keys labelled `true` for that app (10 of 388), plus npm audit and probe findings, true by construction. <!-- source: results/labels.csv (378 false, 10 true) --> A probe finding counts as gone only where its check ran and passed; where the check did not run, its key is left out of every comparison involving that round. <!-- source: analysis/tables.py (load, Chain.masked) --> Unlabelled keys are excluded and counted. Only `real_break` transitions are regressions. g1/DCBA-rep feeds only the repeat-run comparison. <!-- source: results/tables/tables.md -->

<!-- NAZRUL: review protocol (who labels what, cut rule, blinding), second rating of the 20% sample, and Cohen's kappa with raw agreement (Table R4) go here. -->

<!-- Plan vs code:
  1. Damage. Plan Section 2.5: sum of (new + regressions) over every round where X was applied, divided by the times applied. analysis/tables.py (R2): only rounds after D, and the mean is over the rounds where both parts are defined (damage_n), not over all applications (DECISIONS 2026-11-27, Tables R1 to R3).
  2. Reintroduced per round in R2 is incremental (charged once, to the round that brought it back); R1 and survival use the cumulative count.
  3. Regressions: when the previous round did not boot, tools/transitions.py compares with the last earlier round that has a result (prev_adjacent = no; DECISIONS 2026-11-28). In this run all 18 transitions are adjacent (results/triage.csv).
  4. Did not boot also covers lint_blocked (ingest treats any boot value other than ok as D7); none occurred.
  5. Plan fix-survival is "evaluated at r_D + k" without a cap; code reports k = 1 to 3 (MAX_K).
-->
<!-- CHECK: results/labels.csv has 18 test_transition rows with an empty final label, so no regression is counted yet (tables.md: "Left out: 18 test transitions"). Re-check every regression-related statement once transition labels are imported. -->
<!-- CHECK: no second labels are in labels.csv yet (R4: 0 of 388 second-rated); the 10/378 split is primary/final labels only. -->
<!-- CHECK: 388 = Semgrep keys counted per app (docs/DECISIONS.md, 2026-11-28 cut rule); confirm that is how the paper counts "keys" elsewhere. -->

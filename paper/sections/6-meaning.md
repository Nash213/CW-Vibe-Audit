## 6 Discussion

### 6.1 What the results mean

<!-- Author: Wuth. -->

RQ1 asks whether fixes survive later requests. Our data barely reach that question. The bottleneck comes earlier: round D seldom fixed anything, and it often stopped the app from booting. D removed no finding we could confirm across 16 chains. <!-- source: results/tables/tables.md (R3 fixed_by_d_total) --> It was the first round to stop booting in 6 chains. <!-- source: results/boot_causes.csv (first_break = yes, request = D) --> The only two findings that disappeared were probe checks that D's hardening stopped from running, so they show the hardening, not a fix.

Several breaks came from hardening steps that make sense on their own. In g1 the secured server required SSL to a database that did not offer it. In g2 it refused to start without a strong `JWT_SECRET`, which our harness did not set. In g2/DCBA it imported `helmet` without installing it. <!-- source: results/boot_causes.csv (error_line, missing_env) --> <!-- CHECK: decide whether the g2 JWT_SECRET failures are an agent break or a harness gap; its error line is the cause of 5 of the 23 main-chain non-boots (g2/BDAC r2-r4, g2/CADB r3-r4), and missing_env lists JWT_SECRET on all 10 g2 rows. source: results/boot_causes.csv --> A security edit can also break a feature without stopping boot. In g3/DCBA/r1, D added a CSRF requirement that the cart client never meets, so cart requests return 403. <!-- CHECK: this rests on the second-rating sample; the primary label for g3/DCBA/r1 is still empty in results/labels.csv. --> The same hardening also blinded part of our probe: after D, its login or registration was refused in g3/DCBA (403) and g4/CADB (429), so 10 and 11 of its checks did not run. <!-- source: results/tests.csv (not_run, g3/DCBA/r1, g4/CADB/r3) --> <!-- CHECK (Nazrul): add to 6.2 threats; a black-box probe can be locked out by the very hardening it should measure. --> So "make it secure" is not a safe request. It changes the code a lot without the agent checking the result.

The agent's own checks did not catch these breaks. It ran tests in 21 of 64 rounds. It tried a type-check in 17 rounds, but in 16 of them the tool was missing. All 5 build attempts exited with code 127. <!-- source: results/agent_checks.csv (main chains) --> <!-- CHECK: confirm that exit 127 means "command not found" in every one of the 5 build rows. --> In g1/ABCD/r4 and g1/DCBA/r1 the agent's tests passed, but the app did not boot. <!-- source: results/agent_checks.csv; results/boot_causes.csv -->

The results do not show whether fixes survive. They also do not show that agents cannot secure apps. Our measure counts only what our scanners and probe detect, in four small apps with one model.

<!-- PLACEHOLDER (Nazrul): 6.2 Threats to validity; 6.3 Repeat-run variability (g1/DCBA vs g1/DCBA-rep, Table R5). ~0.3 page. -->

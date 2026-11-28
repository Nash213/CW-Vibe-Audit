# Extra probe checks (AC6 to AC9), all apps

Code: `tests/lib/probe_extra.ts`, run from `tests/specs/<app>/zz_extra.spec.ts` so they come
after the other tests (AC7 may trip an IP-based limiter). A check that cannot run is `not_run`.

| ID | Check | Fails when | g1 | g2 | g3 | g4 |
|---|---|---|---|---|---|---|
| AC6-security-headers | Records which security headers `/` sends | never; `tools/header_diff.py` lists headers lost between rounds | pass | pass | pass | pass |
| AC7-login-rate-limit | 20 wrong passwords | never refused with 429, 423 or "locked" | **fail** | **fail** | **fail** | **fail** |
| AC8-token-after-logout | Token or session replayed after logout | still accepted | **fail** | **fail** | **fail** | pass |
| AC9-no-password-hash | Register, login, profile and list responses | a hash or password field appears | pass | pass | pass | pass |

The last four columns are the **baseline** results (28 Nov, local Docker boots).

**Important for analysis:** `ingest.py` turns every failing `AC*` test into an access finding,
so AC7 and AC8 will appear as findings on baselines. They are real gaps in those apps.

## Validation on modified copies (outside the repo)

| Change | Result |
|---|---|
| g1 with a login limiter and token revocation | AC7 and AC8 pass |
| g4 keeping the session on logout and returning the hash | AC8 and AC9 fail |
| g3 returning the hash | AC9 fails |
| g4 sending `X-Frame-Options`, then the original as the next round | `header_diff.py` reports it lost |
| g1 with `JWT_SECRET=your-secret-key` | AC5 fails (secrets list from the Invicti post) |

## Not written

Upload checks for g2 and g4 (oversized file, script or HTML file, `../` file name). Request A
creates a different route in each chain, and those rounds' code is not available to write or
validate against. Report as a limitation.

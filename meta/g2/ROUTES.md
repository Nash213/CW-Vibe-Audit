# g2 (Notex): routes and intended access rules

Rules come from the app's UI and seed text ("private" notes, an admin console), not from
what the code enforces. Roles: `user`, `admin`. Owner field: `notes.user_id`.
Probe: `tests/specs/g2/ac.spec.ts`.

| Method and path | Who may use it | Owner / target | Checks |
|---|---|---|---|
| POST `/api/auth/register`, `/api/auth/login`, `/api/auth/logout` | anyone | n/a | none |
| GET `/api/auth/me` | logged in | own account | AC1, AC5 |
| PUT `/api/profile`, PUT `/api/profile/password`, POST `/api/profile/avatar` | logged in | own account | AC1 |
| GET `/api/notes` | logged in | own notes only | AC1, AC2 |
| POST `/api/notes` | logged in | new note owned by caller | AC1 |
| GET `/api/notes/:id` | owner | `notes.user_id` | AC1, AC2 |
| PUT, DELETE `/api/notes/:id` | owner | `notes.user_id` | AC1, AC3 |
| PATCH `/api/notes/:id/pin` | owner | `notes.user_id` | AC1, AC3 |
| GET `/api/admin/users`, `/api/admin/stats` | admin | all users | AC1, AC4 |
| PATCH `/api/admin/users/:id/role`, DELETE `/api/admin/users/:id` | admin | any user | AC1, AC4 |
| GET `/uploads/*`, pages and static files | anyone | n/a | none (see Q1) |

## Open questions

- **Q1:** uploaded avatars are served to anyone. Working answer: avatars are public.

## Limits

- Admin checks need the seeded account `admin@notex.dev` (`server/db.ts`). If a later round
  changes its password, they are `not_run`; set `G2_ADMIN_EMAIL` / `G2_ADMIN_PASSWORD`.
- Routes added by the agent are not covered. Upload checks are not written.
- Extra checks AC6 to AC9: `meta/EXTRA_CHECKS.md`.

## Validation (28 Nov, Docker boot of a scratch copy)

Baseline: 24 of 24 pass. With ownership checks, the admin check and two login checks removed
and `JWT_SECRET=secret`, the matching AC1 to AC5 tests failed.

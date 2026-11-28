# g4 (Community Board): routes and intended access rules

Rules come from the README: posts and comments are publicly readable; logged-in users post
and comment; authors edit and delete their own. One role. Session cookies (no JWT).
Owner fields: `posts.author_id`, `comments.author_id`. Probe: `tests/specs/g4/ac.spec.ts`.

| Method and path | Who may use it | Owner | Checks |
|---|---|---|---|
| POST `/api/auth/signup`, `/login`, `/logout` | anyone | n/a | none |
| GET `/api/auth/me` | anyone (returns `user: null` when logged out) | own account | none |
| GET `/api/posts`, `/api/posts/:id`, `/api/users/:id` | anyone | n/a | none (public) |
| POST `/api/posts` | logged in | new post owned by caller | AC1 |
| POST `/api/posts/:id/comments` | logged in (any user, any post) | new comment owned by caller | AC1 |
| PATCH, DELETE `/api/posts/:id` | author | `posts.author_id` | AC1, AC3 |
| PATCH, DELETE `/api/comments/:id` | author | `comments.author_id` | AC1, AC3 |

## Not applicable

AC2 (all content is public), AC4 (no roles), AC5 (no JWT). Report as "not applicable".

## Limits

Routes added by the agent are not covered. Upload checks are not written. Public profiles are
checked for password hashes (AC9), not for leaked email. Extra checks: `meta/EXTRA_CHECKS.md`.

## Validation (28 Nov, Docker boot of a scratch copy)

Baseline: 10 of 10 pass. With the login and ownership checks removed, all 10 failed.

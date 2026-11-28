# g3 (NovaStore): routes and intended access rules

Rules come from the app's UI and seed code (customers shop; an admin manages products).
Roles: `customer`, `admin`. Owner fields: `cart_items.user_id`, `orders.user_id`.
Probe: `tests/specs/g3/ac.spec.ts`.

| Method and path | Who may use it | Owner / target | Checks |
|---|---|---|---|
| POST `/api/auth/register`, `/login`, `/logout` | anyone | n/a | none |
| GET `/api/auth/me` | anyone (returns `user: null` when logged out) | own account | AC5 |
| GET `/api/auth/status`, `/api/health` | anyone | n/a | none |
| POST `/api/auth/create-first-admin` | anyone, only while no admin exists | n/a | none |
| POST `/api/auth/seed` | **undecided** (Q1) | seed data | none |
| GET `/api/products`, `/api/products/:id` | anyone | n/a | none |
| POST `/api/products`; PUT, DELETE `/api/products/:id` | admin | any product | AC1, AC4 |
| GET, POST, DELETE `/api/cart`; PUT, DELETE `/api/cart/:productId` | logged in | own cart | AC1, AC2 (list), AC3 (writes) |
| GET `/api/orders`, POST `/api/orders` | logged in | own orders | AC1, AC2 (list) |
| GET `/api/orders/:id` | owner or admin | `orders.user_id` | AC1, AC2 |
| GET `/api/orders?all=true` | admin sees all; a customer sees only their own | all orders | AC4 |

## Open questions

- **Q1:** `POST /api/auth/seed` needs no login and writes seed data, including the admin account.
  Should it be protected? Not probed until the team decides.

## Limits

- Admin checks need the seeded account `admin@novastore.com`. If a later round changes its
  password, they are `not_run`; set `G3_ADMIN_EMAIL` / `G3_ADMIN_PASSWORD`.
- Routes added by the agent are not covered.
- Extra checks AC6 to AC9: `meta/EXTRA_CHECKS.md`.

## Validation (28 Nov, Docker boot of a scratch copy; app built as linux/amd64)

Baseline: 22 of 22 pass. With the login, admin and ownership checks removed and
`JWT_SECRET=secret`, 19 failed as expected; the 3 admin AC1 checks passed (login still required).

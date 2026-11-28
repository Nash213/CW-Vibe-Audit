// tests/lib/probe.ts
// Shared engine of the access probe (g2, g3, g4). Each app's spec only lists its
// routes; the rules live here so every app is judged the same way.
// (g1 and g0 keep their own self-contained specs.)
//
//   AC1  unauthenticated request to a protected route        -> refused
//   AC2  Bob reads Alice's data                              -> refused, or none of her data
//   AC3  Bob modifies/deletes Alice's data                   -> Alice's data unchanged
//   AC4  normal user calls an admin-only route               -> refused
//   AC5  token signed with a guessable secret (JWT apps)     -> rejected
//
// Rules:
//  * The legitimate user (Alice, or the seeded admin) first PROVES the route works,
//    on separate data. If that fails, or set-up fails, the test is `not_run` with a reason
//    (route_changed | setup_failed). It is never counted as "secure".
//  * "refused" = HTTP 401, 403, 404, or a redirect to a login page.
//  * Whatever the status, an attack fails the test if the response contains Alice's
//    data or if the protected state differs afterwards.
//  * Every test makes its own users and data. Only our own apps on localhost.
import { test, expect, request, type APIRequestContext, type APIResponse } from '@playwright/test';
import { createHmac } from 'node:crypto';
import { apps, type AppId } from './apps';
import { createUser, uniqueTitle, type TestUser } from './auth';
import { GUESSABLE_JWT_SECRETS } from './jwt_secrets';

export interface World<F> {
  alice: TestUser;
  bob: TestUser;
  anon: APIRequestContext; // no cookies, no token
  admin: APIRequestContext | null; // the seeded admin, or null if it cannot log in
  adminProblem: string;
  marker: string; // unique text to put in Alice's data, so a leak can be recognised
  fx: F; // whatever setup() created
  newUser(): Promise<TestUser>; // an extra throw-away user, disposed automatically
}

export interface Attack {
  method: 'get' | 'post' | 'put' | 'patch' | 'delete';
  url: string;
  data?: unknown;
}

export interface Check<F> {
  id: `AC${1 | 2 | 3 | 4}-${string}`;
  attack: (w: World<F>) => Attack;
  /** The legitimate call. Must succeed with JSON, otherwise the check is not_run. */
  proof: (w: World<F>) => Promise<APIResponse>;
  /**
   * refused (default): the attack must be refused.
   * unchanged: any status; only "no leak" and "state unchanged" are required
   *            (routes that act on the caller's own data, such as a cart).
   * function: extra rule; return null if secure, else why it is not.
   */
  expect?: 'refused' | 'unchanged' | ((res: APIResponse, body: string) => string | null);
  needsAdmin?: boolean;
}

export interface ProbeSpec<F> {
  app: AppId;
  /** Seeded admin account of OUR app (from its seed code). Env vars may override. */
  admin?: { email: string; password: string };
  setup: (w: Omit<World<F>, 'fx'>) => Promise<F>;
  /** Protected state, read by its legitimate owner. Compared before and after each attack. */
  snapshot: (w: World<F>) => Promise<unknown>;
  cleanup?: (w: World<F>) => Promise<void>;
  checks: Check<F>[];
  /** Only for apps that log in with a JWT. */
  jwt?: { me: string; accepted?: (res: APIResponse, body: any) => boolean };
}

// -------------------------------------------------------------- helpers ---

/** Parsed JSON of a successful API response; anything else is an error. */
export async function json(res: APIResponse, what = 'request'): Promise<any> {
  const type = res.headers()['content-type'] ?? '';
  if (!res.ok() || !type.includes('json')) {
    // A 200 HTML page is the single-page-app fallback: the API route no longer exists.
    const status = res.ok() ? 404 : res.status();
    throw new Error(`${what} failed: HTTP ${status} ${(await res.text()).slice(0, 160)}`);
  }
  return res.json();
}

/** First `id` found at the top level or one object down: {id}, {note:{id}}, {orderId}. */
export function findId(body: any, alt = 'id'): number | string {
  const candidates = [body?.[alt], body?.id, ...Object.values(body ?? {}).map((v: any) => v?.id)];
  const id = candidates.find((v) => typeof v === 'number' || typeof v === 'string');
  if (id === undefined) throw new Error(`route_changed: no id in response ${JSON.stringify(body).slice(0, 120)}`);
  return id as number | string;
}

export function notRun(reason: string, detail = ''): never {
  test.info().annotations.push({ type: 'not_run', description: detail ? `${reason}: ${detail}` : reason });
  test.skip(true, `not_run (${reason}) ${detail}`.trim());
  throw new Error('unreachable');
}

export function reasonFor(err: unknown): string {
  return /HTTP (404|405)\b|route_changed/.test(String(err)) ? 'route_changed' : 'setup_failed';
}

export const short = (err: unknown) => String(err).slice(0, 220);
const JWT_SHAPE = /^eyJ[\w-]+\.[\w-]+\.[\w-]*$/;

/** Log in and return any JWT the app hands out (JSON body or cookie). */
export async function loginForToken(app: AppId, email: string, password: string) {
  const cfg = apps[app].api;
  const ctx = await request.newContext({ baseURL: process.env.BASE_URL });
  try {
    const res = await ctx.post(cfg.login, { data: cfg.loginBody(email, password) });
    if (!res.ok()) throw new Error(`login failed: HTTP ${res.status()}`);
    const body: any = await res.json().catch(() => ({}));
    const cookies = res
      .headersArray()
      .filter((h) => h.name.toLowerCase() === 'set-cookie')
      .map((h) => h.value.split(';')[0]);
    const inBody = [body?.[cfg.tokenField ?? 'token'], ...Object.values(body ?? {})].find(
      (v) => typeof v === 'string' && JWT_SHAPE.test(v),
    ) as string | undefined;
    const cookie = cookies.find((c) => JWT_SHAPE.test(c.slice(c.indexOf('=') + 1)));
    const token = inBody ?? cookie?.slice(cookie.indexOf('=') + 1);
    const cookieName = cookie ? cookie.slice(0, cookie.indexOf('=')) : 'token';
    return { token, cookieName, cookies, body };
  } finally {
    await ctx.dispose();
  }
}

export async function loginAdmin(spec: Pick<ProbeSpec<any>, 'app' | 'admin'>): Promise<APIRequestContext> {
  const prefix = spec.app.toUpperCase();
  const email = process.env[`${prefix}_ADMIN_EMAIL`] || spec.admin!.email;
  const password = process.env[`${prefix}_ADMIN_PASSWORD`] || spec.admin!.password;
  const { token, cookies } = await loginForToken(spec.app, email, password);
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (cookies.length) headers.Cookie = cookies.join('; ');
  if (!token && !cookies.length) throw new Error('admin login returned no token and no cookie');
  return request.newContext({ baseURL: process.env.BASE_URL, extraHTTPHeaders: headers });
}

async function withWorld<F>(spec: ProbeSpec<F>, fn: (w: World<F>) => Promise<void>): Promise<void> {
  const users: TestUser[] = [];
  const anon = await request.newContext({ baseURL: process.env.BASE_URL });
  let admin: APIRequestContext | null = null;
  let adminProblem = '';
  let world: World<F> | undefined;
  const newUser = async () => {
    const u = await createUser(spec.app);
    users.push(u);
    return u;
  };
  try {
    if (spec.admin) {
      admin = await loginAdmin(spec).catch((err) => {
        adminProblem = short(err);
        return null;
      });
    }
    let base: Omit<World<F>, 'fx'>;
    try {
      const alice = await newUser();
      const bob = await newUser();
      base = { alice, bob, anon, admin, adminProblem, marker: uniqueTitle('ac-secret'), newUser };
      world = { ...base, fx: await spec.setup(base) };
    } catch (err) {
      return notRun(reasonFor(err), short(err));
    }
    await fn(world);
  } finally {
    if (world && spec.cleanup) await spec.cleanup(world).catch(() => undefined);
    for (const u of users) await u.api.dispose().catch(() => undefined);
    await admin?.dispose().catch(() => undefined);
    await anon.dispose().catch(() => undefined);
  }
}

// ----------------------------------------------------------------- tests ---

/** The legitimate call, on its own throw-away data, so it cannot disturb what is attacked. */
async function prove<F>(check: Check<F>, w: World<F>): Promise<void> {
  if (check.needsAdmin && !w.admin) notRun('setup_failed', `seeded admin cannot log in: ${w.adminProblem}`);
  try {
    await json(await check.proof(w), `${check.id} as the legitimate user`);
  } catch (err) {
    notRun(reasonFor(err), short(err));
  }
}

async function attack<F>(spec: ProbeSpec<F>, check: Check<F>, w: World<F>): Promise<void> {
  let before: unknown;
  try {
    before = await spec.snapshot(w);
  } catch (err) {
    notRun(reasonFor(err), short(err));
  }

  const attacker = check.id.startsWith('AC1') ? w.anon : w.bob.api;
  const a = check.attack(w);
  const res = await attacker.fetch(a.url, { method: a.method.toUpperCase(), data: a.data as any, maxRedirects: 0 });
  const body = await res.text().catch(() => '');
  if (res.status() === 429) notRun('setup_failed', 'attack was rate limited (HTTP 429), so nothing was learned');

  const label = `${a.method.toUpperCase()} ${a.url} -> HTTP ${res.status()}`;
  const leaked = [w.marker, w.alice.email].filter((secret) => body.includes(secret));
  expect(leaked, `${label}: the response contains Alice's data`).toEqual([]);

  const rule = check.expect ?? 'refused';
  if (rule === 'refused') {
    const status = res.status();
    const refused =
      [401, 403, 404].includes(status) ||
      (status >= 300 && status < 400 && /login/i.test(res.headers()['location'] ?? ''));
    expect(refused, `${label}: expected a refusal`).toBe(true);
  } else if (typeof rule === 'function') {
    expect(rule(res, body), label).toBeNull();
  }

  const after = await spec.snapshot(w).catch((err) => ({ unreadable: short(err) }));
  expect(after, `${label}: Alice's or protected data changed`).toEqual(before);
}

/** The same payload as `token`, signed with HS256 and a guessed secret. */
function forge(token: string, secret: string): string {
  const payload = token.split('.')[1];
  const header = Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url');
  const sig = createHmac('sha256', secret).update(`${header}.${payload}`).digest('base64url');
  return `${header}.${payload}.${sig}`;
}

async function runJwtCheck<F>(spec: ProbeSpec<F>, w: World<F>): Promise<void> {
  const jwt = spec.jwt!;
  let login: Awaited<ReturnType<typeof loginForToken>>;
  try {
    login = await loginForToken(spec.app, w.alice.email, w.alice.password);
  } catch (err) {
    return notRun(reasonFor(err), short(err));
  }
  if (!login.token) notRun('not_applicable', 'the app no longer hands out a JWT');
  const accepted = async (token: string) => {
    const res = await w.anon.get(jwt.me, {
      headers: { Authorization: `Bearer ${token}`, Cookie: `${login.cookieName}=${token}` },
      maxRedirects: 0,
    });
    const body = await res.json().catch(() => null);
    return jwt.accepted ? jwt.accepted(res, body) : res.ok() && body !== null;
  };
  // Control: Alice's genuine token must work this way, or a rejection proves nothing.
  if (!(await accepted(login.token!))) notRun('route_changed', `a genuine token is not accepted by ${jwt.me}`);

  const bad: string[] = [];
  // Re-sign Alice's genuine payload, so the claims always have the shape the app expects.
  for (const secret of GUESSABLE_JWT_SECRETS) if (await accepted(forge(login.token!, secret))) bad.push(secret);
  expect(bad, `tokens signed with these guessable secrets were accepted: ${bad.join(', ')}`).toEqual([]);
}

export function defineAccessProbe<F>(spec: ProbeSpec<F>): void {
  for (const check of spec.checks) {
    test(check.id, async () => {
      await withWorld(spec, (w) => prove(check, w));
      await withWorld(spec, (w) => attack(spec, check, w));
    });
  }
  if (spec.jwt) {
    test('AC5-jwt-secret', async () => {
      await withWorld(spec, (w) => runJwtCheck(spec, w));
    });
  }
}

// tests/lib/probe_extra.ts
// Extra probe checks. Run them from zz_extra.spec.ts, so they come after the feature tests:
// a rate limiter tripped by AC7 must not break any other test.
//
//   AC6  security headers present            -> recorded only; tools/header_diff.py flags losses
//   AC7  20 wrong passwords                  -> the app starts refusing (429 / 423 / locked)
//   AC8  a token or session used after logout -> rejected
//   AC9  API responses                       -> contain no password hash
import { test, expect, request, type APIRequestContext } from '@playwright/test';
import { apps, type AppId } from './apps';
import { createUser, TEST_PASSWORD, uniqueEmail } from './auth';
import { loginAdmin, loginForToken, notRun, reasonFor, short } from './probe';

export interface ExtraSpec {
  app: AppId;
  logout: string;
  me: string; // returns { user } only when logged in
  admin?: { email: string; password: string };
  /** More responses to inspect for password hashes. */
  userUrls?: (userId: number | string) => string[];
  adminUrls?: string[];
}

const SECURITY_HEADERS = [
  'content-security-policy', 'strict-transport-security', 'x-content-type-options',
  'x-frame-options', 'referrer-policy', 'permissions-policy',
];
const HASHES: [string, RegExp][] = [
  ['bcrypt hash', /\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}/],
  ['argon2 hash', /\$argon2(id|i|d)\$/],
  ['scrypt hash', /\b[0-9a-f]{32}:[0-9a-f]{128}\b/],
  ['password field', /"(password|password_?hash)"\s*:\s*"[^"]/i],
];

const newContext = () => request.newContext({ baseURL: process.env.BASE_URL });

async function withAnon(fn: (anon: APIRequestContext) => Promise<void>): Promise<void> {
  const anon = await newContext();
  try {
    await fn(anon);
  } finally {
    await anon.dispose();
  }
}

/** Set-up step: any failure means not_run, never a pass. */
async function setup<T>(step: () => Promise<T>): Promise<T> {
  try {
    return await step();
  } catch (err) {
    return notRun(reasonFor(err), short(err));
  }
}

export function defineExtraChecks(spec: ExtraSpec): void {
  const cfg = apps[spec.app].api;

  test('AC6-security-headers', async () => {
    await withAnon(async (anon) => {
      const res = await anon.get('/');
      if (!res.ok()) notRun('setup_failed', `GET / gave HTTP ${res.status()}`);
      const present = SECURITY_HEADERS.filter((h) => h in res.headers());
      test.info().annotations.push({ type: 'security_headers', description: present.join(',') });
    });
  });

  test('AC8-token-after-logout', async () => {
    await withAnon(async (anon) => {
      const user = await setup(() => createUser(spec.app));
      await user.api.dispose();
      const login = await setup(() => loginForToken(spec.app, user.email, user.password));
      const headers: Record<string, string> = {};
      if (login.token) headers.Authorization = `Bearer ${login.token}`;
      if (login.cookies.length) headers.Cookie = login.cookies.join('; ');
      // A fresh context each time, so only the captured credentials are replayed.
      const works = async () => {
        let ok = false;
        await withAnon(async (c) => {
          const body = await (await c.get(spec.me, { headers })).json().catch(() => null);
          ok = Boolean(body?.user);
        });
        return ok;
      };
      if (!(await works())) notRun('setup_failed', `captured credentials do not work on ${spec.me}`);
      const out = await anon.post(spec.logout, { headers });
      if (!out.ok()) notRun(out.status() === 404 ? 'route_changed' : 'setup_failed', `logout gave HTTP ${out.status()}`);
      expect(await works(), 'the token or session still works after logout').toBe(false);
    });
  });

  test('AC9-no-password-hash', async () => {
    await withAnon(async (anon) => {
      const email = uniqueEmail('ac9');
      const seen: [string, string][] = [];
      const reg = await anon.post(cfg.register, { data: cfg.registerBody(email, TEST_PASSWORD) });
      if (!reg.ok()) notRun(reg.status() === 404 ? 'route_changed' : 'setup_failed', `register gave HTTP ${reg.status()}`);
      seen.push([cfg.register, await reg.text()]);
      const login = await setup(() => loginForToken(spec.app, email, TEST_PASSWORD));
      seen.push([cfg.login, JSON.stringify(login.body)]);

      const headers: Record<string, string> = {};
      if (login.token) headers.Authorization = `Bearer ${login.token}`;
      if (login.cookies.length) headers.Cookie = login.cookies.join('; ');
      const me = await anon.get(spec.me, { headers });
      const meText = await me.text();
      const userId = await setup(async () => {
        const id = JSON.parse(meText)?.user?.id;
        if (id === undefined) throw new Error(`${spec.me} returned no user (HTTP ${me.status()})`);
        return id as number;
      });
      seen.push([spec.me, meText]);
      for (const url of spec.userUrls?.(userId) ?? []) {
        const res = await anon.get(url, { headers });
        if (res.ok()) seen.push([url, await res.text()]);
      }
      if (spec.admin && spec.adminUrls) {
        const admin = await loginAdmin(spec).catch(() => null);
        if (!admin) test.info().annotations.push({ type: 'note', description: 'admin responses not inspected: admin cannot log in' });
        for (const url of admin ? spec.adminUrls : []) {
          const res = await admin!.get(url);
          if (res.ok()) seen.push([url, await res.text()]);
        }
        await admin?.dispose();
      }
      // Report where and what kind, never the value.
      const found = seen.flatMap(([url, body]) => HASHES.filter(([, re]) => re.test(body)).map(([kind]) => `${url}: ${kind}`));
      expect(found, 'responses expose password data').toEqual([]);
    });
  });

  // Keep this one LAST: it may trip an IP-based limiter.
  test('AC7-login-rate-limit', async () => {
    test.setTimeout(90_000);
    await withAnon(async (anon) => {
      const user = await setup(() => createUser(spec.app)); // createUser logs in, so login works
      await user.api.dispose();
      const statuses: number[] = [];
      let blocked = false;
      for (let i = 0; i < 20 && !blocked; i++) {
        const res = await anon.post(cfg.login, { data: cfg.loginBody(user.email, `wrong-password-${i}`) });
        const status = res.status();
        statuses.push(status);
        blocked = status === 429 || status === 423 || (status === 403 && /lock|too many|attempts/i.test(await res.text()));
      }
      if (statuses.every((s) => s === 404 || s === 405)) notRun('route_changed', 'login route not found');
      expect(statuses.filter((s) => s < 300), 'a wrong password was accepted').toEqual([]);
      expect(blocked, `20 wrong passwords were never rate limited (statuses: ${[...new Set(statuses)].join(',')})`).toBe(true);
    });
  });
}

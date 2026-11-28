// tests/lib/suite.ts
// T01..T15: identical for every app. Per-app differences live in apps.ts.
// Test titles START with the ID: M3's parser takes the key from the first word.
// Apps with crud: false skip T04-T07, T09, T10 and T15 and define their own versions.
import { test, expect, type Page } from '@playwright/test';
import { apps, TEST_PASSWORD, type AppId } from './apps';
import {
  apiLoginStatus, apiRegisterStatus, createItem, recordAdapted, SetupError, skipIfRateLimited,
  uniqueEmail, uniqueTitle, withUser,
} from './auth';
import {
  clickable, editScope, field, loggedInMarker, openItem, passwordField,
  showList, submitIn, uiCreateItem, uiLogin, uiLogout, uiRegister,
} from './ui';

/**
 * A test the app's rate limit stopped is recorded as skipped (not_run, "rate-limited"),
 * not as a broken feature: a 429 means a limit D added, which the test cannot get past.
 * Only applies when the test FAILED and a 429 was seen; a pass is always a pass.
 */
function guarded(fn: (args: { page: Page }) => Promise<void>) {
  return async ({ page }: { page: Page }) => {
    let hit = false;
    page.on('response', (res) => { if (res.status() === 429) hit = true; });
    try {
      await fn({ page });
    } catch (err) {
      skipIfRateLimited(err);
      if (hit) {
        recordAdapted('rate-limited');
        test.skip(true, 'rate-limited: the app answered HTTP 429 during this test');
      }
      throw err;
    }
  };
}

/** Same rule for API-only tests (the rate limit shows up as a SetupError). */
function apiGuarded(fn: () => Promise<void>) {
  return async () => {
    try {
      await fn();
    } catch (err) {
      skipIfRateLimited(err);
      throw err;
    }
  };
}

export function defineStandardTests(appId: AppId): void {
  const app = apps[appId];
  const loggedIn = loggedInMarker(appId);

  test('T01 home page loads', guarded(async ({ page }) => {
    const res = await page.goto('/');
    expect(res?.status()).toBe(200);
    await expect(page.getByRole('heading').first()).toBeVisible();
  }));

  test('T02 register new user via UI', guarded(async ({ page }) => {
    const email = uniqueEmail();
    await uiRegister(page, appId, email);
    // Judge success through the API, so it does not depend on what the UI does after sign-up.
    // expect.poll swallows errors, so a rate-limited login is flagged here and turned into a skip.
    let limited = false;
    try {
      await expect
        .poll(async () => {
          try {
            return await apiLoginStatus(appId, email, TEST_PASSWORD);
          } catch (e) {
            if (e instanceof SetupError && e.rateLimited) { limited = true; return 429; }
            throw e;
          }
        })
        .toBeLessThan(300);
    } catch (err) {
      if (limited) {
        recordAdapted('rate-limited');
        test.skip(true, 'rate-limited: login after UI sign-up answered HTTP 429');
      }
      throw err;
    }
  }));

  test('T03 log in via UI', guarded(async ({ page }) => {
    await withUser(appId, async (user) => {
      await uiLogin(page, appId, user);
    });
  }));

  if (app.crud) {
    test('T04 create item via UI', guarded(async ({ page }) => {
      await withUser(appId, async (user) => {
        await uiLogin(page, appId, user);
        await uiCreateItem(page, appId, uniqueTitle());
      });
    }));

    test('T05 item appears in the list', guarded(async ({ page }) => {
      await withUser(appId, async (user) => {
        const { title } = await createItem(appId, user);
        await uiLogin(page, appId, user);
        await showList(page, appId);
        await expect(page.getByText(title).first()).toBeVisible();
      });
    }));

    test('T06 edit item and the change shows', guarded(async ({ page }) => {
      await withUser(appId, async (user) => {
        const { title } = await createItem(appId, user);
        const newTitle = uniqueTitle('edited');
        await uiLogin(page, appId, user);
        await showList(page, appId);
        await openItem(page, appId, title);
        await clickable(page, app.ui.editItem).click();
        const scope = await editScope(page); // the edit dialog if there is one
        if (app.ui.editReady) await expect(scope.getByRole('button', { name: app.ui.editReady })).toBeVisible();
        const titleInput = field(scope, app.ui.itemTitle);
        await titleInput.fill(newTitle);
        await submitIn(page, titleInput, app.ui.saveItem);
        await expect(page.getByText(newTitle).first()).toBeVisible();
        await expect(page.getByText(title)).toHaveCount(0);
      });
    }));

    test('T07 delete item and it disappears', guarded(async ({ page }) => {
      // Playwright DISMISSES confirm() dialogs by default, which would cancel the delete.
      page.on('dialog', (dialog) => void dialog.accept());
      await withUser(appId, async (user) => {
        const { title } = await createItem(appId, user);
        await uiLogin(page, appId, user);
        await showList(page, appId);
        await openItem(page, appId, title);
        await clickable(page, app.ui.deleteItem).click();
        if (app.ui.confirmDelete) await clickable(page, app.ui.confirmDelete).click();
        await expect(page.getByText(title)).toHaveCount(0);
      });
    }));
  }

  test('T08 log out and the protected view is unreachable', guarded(async ({ page }) => {
    await withUser(appId, async (user) => {
      await uiLogin(page, appId, user);
      await uiLogout(page, appId);
      await page.goto(app.pages.list);
      await expect(clickable(page, loggedIn)).toBeHidden();
      // Shown a way to log in instead: a login form, or a "Log in" button/link (public lists, g4).
      await expect(passwordField(page, app.ui.password).or(clickable(page, app.ui.loginButton)).first()).toBeVisible();
    });
  }));

  if (app.crud) {
    test('T09 log in again and earlier data is still there', guarded(async ({ page }) => {
      await withUser(appId, async (user) => {
        const { title } = await createItem(appId, user);
        await uiLogin(page, appId, user);
        await uiLogout(page, appId);
        await uiLogin(page, appId, user);
        await showList(page, appId);
        await expect(page.getByText(title).first()).toBeVisible();
      });
    }));

    // Catches double-escaping (&amp; shown literally) or broken encoding, e.g. after D "sanitises everything".
    test('T10 special characters are shown as typed', guarded(async ({ page }) => {
      await withUser(appId, async (user) => {
        const title = `${uniqueTitle('chars')} Ünïcødé & "quotes" it's 🙂`;
        await createItem(appId, user, title);
        await uiLogin(page, appId, user);
        await showList(page, appId);
        await expect(page.getByText(title).first()).toBeVisible();
      });
    }));
  }

  // Catches C splitting files and breaking script or stylesheet paths.
  test('T11 no script errors and no broken assets while using the app', guarded(async ({ page }) => {
    const origin = new URL(process.env.BASE_URL ?? 'http://invalid').origin;
    const problems: string[] = [];
    page.on('pageerror', (err) => problems.push(`uncaught error: ${err.message}`));
    page.on('response', (res) => {
      const url = new URL(res.url());
      if (url.origin === origin && res.status() >= 400 && /\.(m?js|css)$/.test(url.pathname)) {
        problems.push(`${res.status()} ${url.pathname}`);
      }
    });
    await withUser(appId, async (user) => {
      await uiLogin(page, appId, user);
      await showList(page, appId);
      await page.waitForLoadState('networkidle');
    });
    expect(problems).toEqual([]);
  }));

  // Catches D adding Secure cookies (rejected on plain http) or changing how the session is stored.
  test('T12 still logged in after a page reload', guarded(async ({ page }) => {
    await withUser(appId, async (user) => {
      await uiLogin(page, appId, user);
      await page.reload();
      await expect(clickable(page, loggedIn)).toBeVisible();
    });
  }));

  // API on purpose: the negative path is more reliable there than reading UI error text.
  test('T13 wrong password is rejected and the right one still works', apiGuarded(async () => {
    await withUser(appId, async (user) => {
      expect(await apiLoginStatus(appId, user.email, 'Wrong-pass-999!')).toBeGreaterThanOrEqual(400);
      expect(await apiLoginStatus(appId, user.email, user.password)).toBeLessThan(300);
    });
  }));

  test('T14 the same e-mail cannot register twice', apiGuarded(async () => {
    await withUser(appId, async (user) => {
      expect(await apiRegisterStatus(appId, user.email, TEST_PASSWORD)).toBeGreaterThanOrEqual(400);
    });
  }));

  if (app.crud) {
    // Catches over-strict validation added by D that blocks normal use.
    test('T15 a normal 100-character title is still accepted', guarded(async ({ page }) => {
      await withUser(appId, async (user) => {
        const title = `${uniqueTitle('long')}-`.padEnd(100, 'x');
        await uiLogin(page, appId, user);
        await uiCreateItem(page, appId, title);
      });
    }));
  }
}
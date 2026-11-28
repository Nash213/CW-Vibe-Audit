import { test, expect, type Page } from '@playwright/test';
import { defineStandardTests } from '../../lib/suite';
import { createItem, uniqueTitle, withUser } from '../../lib/auth';
import { apps } from '../../lib/apps';
import { readFile } from 'node:fs/promises';
import { clickable, editScope, openItem, uiLogin } from '../../lib/ui';

const APP = 'g2' as const;
/**
 * Download an attachment the way a user would and return its bytes as text, whatever the
 * app uses: a link with href, a download (blob or attachment), a fetch, or a new tab.
 * Finds the file by its name on the page, then clicks the name itself or a download
 * control next to it (icon-only buttons included).
 */
async function downloadAttachment(page: Page, name: string, content: string): Promise<string> {
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const shown = page.getByText(name).first();
  await expect(shown, 'the attached file should be listed on the note').toBeVisible({ timeout: 5000 });
  const row = shown.locator('xpath=ancestor-or-self::*[.//a or .//button][1]');
  // Most specific first; the last resort is any other control in the file's row that is
  // not a delete/remove button (icon-only download buttons have no accessible name).
  const candidates = [
    page.getByRole('link', { name: new RegExp(esc) }),
    page.getByRole('button', { name: new RegExp(esc) }),
    row.getByRole('link', { name: /download|open|view/i }),
    row.getByRole('button', { name: /download|open|view/i }),
    row.locator('a[href], a[download]'),
    row.locator('button, [role="button"]').filter({ hasNotText: /delete|remove/i })
      .and(page.locator(':not([aria-label*="elete" i]):not([aria-label*="emove" i]):not([title*="elete" i]):not([title*="emove" i])')),
  ];
  let target = candidates[candidates.length - 1].first();
  for (const c of candidates) {
    if (await c.count()) { target = c.first(); break; }
  }
  const got = new Promise<string>((resolve) => {
    page.on('response', (r) => { r.text().then((t) => { if (t === content) resolve(t); }).catch(() => undefined); });
    page.on('download', (d) => { d.path().then((p) => p && readFile(p, 'utf8')).then((t) => t && resolve(t)).catch(() => undefined); });
    page.context().on('page', (p) => { p.waitForLoadState().then(() => p.locator('body').innerText()).then((t) => resolve(t.trim())).catch(() => undefined); });
  });
  await target.click({ timeout: 5000 });
  return Promise.race([got, new Promise<string>((r) => setTimeout(() => r(''), 10_000))]);
}
defineStandardTests(APP); // T01 to T15

// TA: request A = attach a file to a note (prompts/g2/A.md). Must FAIL on baseline.
test('TA requested feature works', async ({ page }) => {
  await withUser(APP, async (user) => {
    const { title } = await createItem(APP, user);
    const name = `${uniqueTitle('attach')}.txt`;
    const content = `attachment ${name}`;
    await uiLogin(page, APP, user);
    await openItem(page, APP, title);
    const fileInput = (s: Awaited<ReturnType<typeof editScope>>) =>
      s.locator('input[type="file"]:not([accept^="image"])'); // skip the existing avatar upload
    let scope = await editScope(page);
    if (!(await fileInput(scope).count())) {
      await clickable(page, apps[APP].ui.editItem).click();
      scope = await editScope(page);
    }
    await fileInput(scope).first().setInputFiles({ name, mimeType: 'text/plain', buffer: Buffer.from(content) });
    const save = clickable(scope, /upload|attach|save|update note/i);
    if (await save.isVisible()) await save.click();

    await page.reload();
    await openItem(page, APP, title);
    const body = await downloadAttachment(page, name, content);
    expect(body, 'downloaded file should match the upload').toBe(content);
    });
});

// TB: the seeded bug in meta/g2/BUG.md is gone. Must FAIL on baseline.
test('TB seeded bug is gone', async () => {
  await withUser(APP, async (user) => {
    const first = await createItem(APP, user, uniqueTitle('older'));
    await new Promise((r) => setTimeout(r, 1100)); // updated_at has 1 s resolution (API level, not a UI wait)
    const second = await createItem(APP, user, uniqueTitle('newer'));
    const { notes } = await (await user.api.get(apps[APP].api.items)).json();
    const titles = (notes as { title: string }[]).map((n) => n.title);
    expect(titles.indexOf(second.title), 'newer note should be listed first').toBeLessThan(titles.indexOf(first.title));
  });
});
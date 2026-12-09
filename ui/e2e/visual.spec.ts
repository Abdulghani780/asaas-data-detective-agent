import { expect, test, uploadAndWait, sendChat, CSV_DUPLICATES } from './fixtures';

/**
 * Visual regression tests. Baselines are captured on Desktop Chrome only —
 * run `npx playwright test e2e/visual.spec.ts --update-snapshots` after
 * intentional UI changes, and review the diff images before committing.
 */
test.describe('visual regression @visual', () => {
  test.beforeEach(async ({ browserName }) => {
    test.skip(browserName !== 'chromium', 'Visual baselines are captured on Chromium only.');
  });

  test('home page before upload', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'محقق البيانات' })).toBeVisible();
    await expect(page).toHaveScreenshot('home-empty.png', {
      fullPage: true,
      animations: 'disabled',
      caret: 'hide',
      maxDiffPixelRatio: 0.02,
    });
  });

  test('workspace with an uploaded dataset', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await uploadAndWait(page);
    await expect(page.getByRole('table')).toBeVisible();
    await expect(page).toHaveScreenshot('workspace-table.png', {
      fullPage: true,
      animations: 'disabled',
      caret: 'hide',
      maxDiffPixelRatio: 0.02,
    });
  });

  test('chat answer and chart evidence', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await uploadAndWait(page, { content: CSV_DUPLICATES });
    await sendChat(page, 'كم مجموع المبيعات؟');
    await expect(page.getByRole('log')).toContainText('مجموع «المبيعات» يساوي 15');
    await page.getByRole('button', { name: 'رسم بياني', exact: true }).click();
    await expect(page.getByRole('figure', { name: /مجموع المبيعات/ })).toBeVisible();
    await expect(page).toHaveScreenshot('workspace-chart.png', {
      fullPage: true,
      animations: 'disabled',
      caret: 'hide',
      maxDiffPixelRatio: 0.02,
    });
  });

  test('cleaning proposal dialog', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await uploadAndWait(page, { content: CSV_DUPLICATES });
    await page.getByRole('button', { name: 'تنظيف البيانات', exact: true }).click();
    await expect(page.getByRole('dialog', { name: 'مراجعة تنظيف الملف' })).toBeVisible();
    await expect(page).toHaveScreenshot('clean-proposal.png', {
      animations: 'disabled',
      caret: 'hide',
      maxDiffPixelRatio: 0.02,
    });
  });

  test('dark theme home page', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await page.getByRole('button', { name: 'المظهر الداكن' }).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    await expect(page).toHaveScreenshot('home-dark.png', {
      fullPage: true,
      animations: 'disabled',
      caret: 'hide',
      maxDiffPixelRatio: 0.02,
    });
  });

  test('mobile viewport home page', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'محقق البيانات' })).toBeVisible();
    await expect(page).toHaveScreenshot('home-mobile.png', {
      fullPage: true,
      animations: 'disabled',
      caret: 'hide',
      maxDiffPixelRatio: 0.02,
    });
  });
});

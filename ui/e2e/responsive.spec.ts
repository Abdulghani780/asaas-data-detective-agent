import { expect, test, uploadAndWait, expectNoHorizontalOverflow } from './fixtures';

const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'laptop', width: 1280, height: 800 },
  { name: 'tablet', width: 834, height: 1112 },
  { name: 'mobile', width: 390, height: 844 },
  { name: 'small-mobile', width: 320, height: 568 },
] as const;

test.describe('responsive layout @responsive', () => {
  for (const viewport of VIEWPORTS) {
    test(`fits the ${viewport.name} viewport (${viewport.width}px) without horizontal scroll`, async ({ page }) => {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      await page.goto('/');
      await expect(page.getByRole('heading', { name: 'محقق البيانات' })).toBeVisible();
      await expectNoHorizontalOverflow(page);
    });
  }

  test('desktop widths show the navigation inline without a menu button', async ({ page }) => {
    for (const width of [1440, 1280, 1024]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto('/');
      await expect(page.getByRole('link', { name: 'الرئيسية' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'القائمة', exact: true })).toBeHidden();
      await expectNoHorizontalOverflow(page);
    }
  });

  test('tablet and mobile widths fold navigation into the menu', async ({ page }) => {
    for (const width of [900, 768, 640, 390]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto('/');
      const menu = page.getByRole('button', { name: 'القائمة', exact: true });
      await expect(menu).toBeVisible();
      await menu.click();
      await expect(page.getByRole('link', { name: 'توثيق API' })).toBeVisible();
      await page.keyboard.press('Escape');
      await expect(menu).toBeFocused();
      await expectNoHorizontalOverflow(page);
    }
  });

  test('the workspace stays usable on a phone after uploading data', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/');
    await uploadAndWait(page);

    // Core controls remain reachable.
    await expect(page.getByRole('table')).toBeVisible();
    await expect(page.getByLabel('اسأل عن بياناتك')).toBeEnabled();
    await expect(page.getByRole('button', { name: 'تنظيف البيانات', exact: true })).toBeEnabled();
    await expect(page.getByRole('link', { name: 'تحميل CSV', exact: true })).toBeVisible();
    await expectNoHorizontalOverflow(page);

    // A quick analysis still works end-to-end on the small screen.
    await page.getByRole('button', { name: 'استكشاف البيانات', exact: true }).click();
    await expect(page.getByRole('log')).toContainText('عدد الصفوف: 4');
    await expectNoHorizontalOverflow(page);
  });

  test('a wide table scrolls inside its own container, not the page', async ({ page, isMobile }) => {
    // Mobile emulation (isMobile) lays out against the meta-viewport and can
    // size the wrap differently; the explicit-viewport projects cover this.
    test.skip(isMobile, 'covered by the explicit-viewport projects');
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/');
    // Long unbroken cell values force the table wider than the phone viewport.
    const wideCsv = 'c1;c2;c3;c4;c5;c6\n' + Array.from({ length: 6 }, (_, i) =>
      `row-${i}-with-a-very-long-unbroken-token;${'x'.repeat(40)};${'y'.repeat(40)};${'z'.repeat(40)};${'w'.repeat(40)};${'v'.repeat(40)}`).join('\n') + '\n';
    await uploadAndWait(page, { content: wideCsv });

    const wrap = page.locator('#tableWrap');
    await expect(wrap).toBeVisible();
    // The wrap may scroll internally…
    const inner = await wrap.evaluate((el) => ({ scroll: el.scrollWidth, client: el.clientWidth }));
    expect(inner.scroll).toBeGreaterThan(inner.client);
    // …but the document itself must not.
    await expectNoHorizontalOverflow(page);
  });
});

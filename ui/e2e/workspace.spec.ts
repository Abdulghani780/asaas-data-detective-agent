import { readFile } from 'node:fs/promises';
import { expect, test, type Page } from '@playwright/test';

const fixture = '\ufeffالفرع;المبيعات\nعدن;10\nعدن;10\nصنعاء;-5\nتعز;0\n';

async function upload(page: Page, content = fixture) {
  await page.getByLabel('اختيار ملف بيانات CSV أو Excel').setInputFiles({
    name: 'مبيعات.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(content),
  });
  await page.getByRole('button', { name: 'رفع الملف وبدء التحليل' }).click();
}

test('uploads, analyzes, cleans, restores and exports the uploaded data', async ({ page }) => {
  const unexpectedErrors: string[] = [];
  page.on('pageerror', (error) => unexpectedErrors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'فحص الجودة' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'تحميل CSV' })).toBeDisabled();

  await upload(page);
  const table = page.getByRole('table');
  const rowCount = page.locator('#datasetStatus dd').first();
  const log = page.getByRole('log');
  await expect(table.getByRole('columnheader')).toHaveText(['الفرع', 'المبيعات']);
  await expect(rowCount).toHaveText(/^[\u2066]?4[\u2069]?$/);

  await page.getByLabel('اسأل عن بياناتك').fill('كم عدد الصفوف المكررة؟');
  await page.getByLabel('اسأل عن بياناتك').press('Enter');
  await expect(log).toContainText('الصفوف المكررة: 1');
  await expect(rowCount).toHaveText(/^[\u2066]?4[\u2069]?$/);
  await expect(page.getByRole('button', { name: 'تراجع عن آخر تنظيف' })).toBeDisabled();

  await page.getByLabel('اسأل عن بياناتك').fill('كم مجموع المبيعات؟');
  await page.getByLabel('اسأل عن بياناتك').press('Enter');
  await expect(log).toContainText('مجموع «المبيعات» يساوي 15');

  await page.getByRole('button', { name: 'رسم بياني', exact: true }).click();
  const chart = page.getByRole('figure', { name: /مجموع المبيعات/ });
  await expect(chart.getByRole('listitem')).toHaveText([/عدن[\s\u2066]*20/, /صنعاء[\s\u2066]*−5/, /تعز[\s\u2066]*0/]);
  // The chart track is dir="ltr", so inset-inline-start maps to `left`;
  // the negative bar starts at the track's left edge (0px).
  await expect(chart.getByRole('listitem').nth(1).locator('.chart-fill')).toHaveCSS('left', '0px');

  await page.getByRole('button', { name: 'تنظيف البيانات' }).click();
  const proposal = page.getByRole('dialog', { name: 'مراجعة تنظيف الملف' });
  await expect(proposal).toBeVisible();
  await expect(rowCount).toHaveText(/^[\u2066]?4[\u2069]?$/);
  await page.keyboard.press('Escape');
  await expect(proposal).toBeHidden();
  await expect(rowCount).toHaveText(/^[\u2066]?4[\u2069]?$/);
  await page.getByRole('button', { name: 'تنظيف البيانات' }).click();
  await proposal.getByRole('button', { name: 'تأكيد التنظيف' }).click();
  await expect(log).toContainText('الصفوف قبل التنظيف 4 وبعده 3');
  await expect(rowCount).toHaveText(/^[\u2066]?3[\u2069]?$/);
  await expect(table.getByRole('row')).toHaveCount(4);
  await expect(page.getByRole('button', { name: 'الرسم', exact: true })).toBeDisabled();

  await page.getByRole('button', { name: 'تراجع عن آخر تنظيف' }).click();
  await expect(log).toContainText('استُعيدت البيانات');
  await expect(rowCount).toHaveText(/^[\u2066]?4[\u2069]?$/);
  await expect(table.getByRole('row')).toHaveCount(5);
  await expect(page.getByRole('button', { name: 'تراجع عن آخر تنظيف' })).toBeDisabled();

  const csvDownload = page.waitForEvent('download');
  await page.getByRole('link', { name: 'تحميل CSV' }).click();
  const csvFile = await csvDownload;
  expect(csvFile.suggestedFilename()).toMatch(/\.csv$/);
  const csv = await readFile(await csvFile.path(), 'utf8');
  expect(csv.trim().split(/\r?\n/)).toEqual(['الفرع,المبيعات', 'عدن,10', 'عدن,10', 'صنعاء,-5', 'تعز,0']);

  for (const [label, signature] of [['تحميل Excel', 'PK'], ['تقرير PDF', '%PDF']]) {
    const download = page.waitForEvent('download');
    await page.getByRole('link', { name: label }).click();
    const file = await download;
    expect((await readFile(await file.path())).subarray(0, signature.length).toString()).toBe(signature);
  }
  expect(unexpectedErrors).toEqual([]);
});

test('keeps the active dataset when an upload is rejected', async ({ page }) => {
  await page.goto('/');
  await upload(page);
  await expect(page.getByRole('table')).toBeVisible();
  await upload(page, 'a,b\n1,2\n3,4,5\n');
  await expect(page.getByRole('alert')).toContainText('تعذّرت قراءة الملف');
  await expect(page.getByRole('table').getByRole('columnheader')).toHaveText(['الفرع', 'المبيعات']);
  await expect(page.getByRole('link', { name: 'تحميل CSV' })).toBeEnabled();
});

test('shows provider connection errors and keeps local tools available', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('link', { name: 'التحليل المحلي' }).click();
  await page.getByLabel('المزوّد', { exact: true }).selectOption('custom');
  await page.getByLabel('رابط API', { exact: true }).fill('http://127.0.0.1:1/v1');
  await page.getByRole('button', { name: 'ربط وجلب النماذج' }).click();
  await expect(page.getByRole('alert')).toContainText('تعذر الوصول');
  await upload(page);
  await page.getByRole('button', { name: 'استكشاف البيانات' }).click();
  await expect(page.getByRole('log')).toContainText('عدد الصفوف: 4');
});

test('fits a narrow RTL viewport and persists the theme', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
  await expect(page.getByRole('heading', { name: 'محقق البيانات' })).toBeVisible();
  const menu = page.getByRole('button', { name: 'القائمة', exact: true });
  await menu.click();
  await expect(page.getByRole('link', { name: 'توثيق API' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
  await expect(page.getByRole('link', { name: 'توثيق API' })).toBeHidden();
  await page.getByRole('button', { name: 'المظهر الداكن' }).click();
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await upload(page);
  await expect(page.getByRole('table')).toBeVisible();
  const dimensions = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    content: document.documentElement.scrollWidth,
  }));
  expect(dimensions.content).toBeLessThanOrEqual(dimensions.viewport);

  for (const width of [320, 768]) {
    await page.setViewportSize({ width, height: 812 });
    await expect(menu).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

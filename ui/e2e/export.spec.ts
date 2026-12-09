import { readFile } from 'node:fs/promises';
import { expect, test, uploadAndWait, CSV_DUPLICATES } from './fixtures';

const EXPORTS = [
  { label: 'تحميل CSV', extension: '.csv' },
  { label: 'تحميل Excel', extension: '.xlsx' },
  { label: 'تقرير PDF', extension: '.pdf' },
] as const;

test.describe('data export @export', () => {
  test('exports stay inert until a dataset is uploaded, then become download links', async ({ page }) => {
    await page.goto('/');
    for (const { label } of EXPORTS) {
      await expect(page.getByRole('button', { name: label, exact: true })).toBeDisabled();
    }

    await uploadAndWait(page);
    for (const { label } of EXPORTS) {
      const link = page.getByRole('link', { name: label, exact: true });
      await expect(link).toBeVisible();
      await expect(link).toHaveAttribute('download', '');
      await expect(link).toHaveAttribute('href', new RegExp(`/api/v1/sessions/[^/]+/export/`));
    }
  });

  test('CSV export contains the uploaded rows with converted delimiters', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page, { content: CSV_DUPLICATES });

    const downloadPromise = page.waitForEvent('download');
    await page.getByRole('link', { name: 'تحميل CSV', exact: true }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/_cleaned\.csv$/);

    const csv = await readFile(await download.path(), 'utf8');
    expect(csv.trim().split(/\r?\n/)).toEqual([
      'الفرع,المبيعات',
      'عدن,10',
      'عدن,10',
      'صنعاء,-5',
      'تعز,0',
    ]);
  });

  test('Excel and PDF exports produce files with valid signatures', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);

    const signatures: Record<string, string> = { 'تحميل Excel': 'PK', 'تقرير PDF': '%PDF' };
    for (const [label, signature] of Object.entries(signatures)) {
      const downloadPromise = page.waitForEvent('download');
      await page.getByRole('link', { name: label, exact: true }).click();
      const download = await downloadPromise;
      const expected = EXPORTS.find((item) => item.label === label)?.extension;
      expect(download.suggestedFilename()).toMatch(new RegExp(`${expected.replace('.', '\\.')}$`));
      const bytes = await readFile(await download.path());
      expect(bytes.subarray(0, signature.length).toString()).toBe(signature);
    }
  });

  test('exports reflect the cleaned dataset after a confirmed cleaning', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page, { content: CSV_DUPLICATES });

    await page.getByRole('button', { name: 'تنظيف البيانات', exact: true }).click();
    await page.getByRole('dialog', { name: 'مراجعة تنظيف الملف' })
      .getByRole('button', { name: 'تأكيد التنظيف' }).click();
    await expect(page.getByRole('log')).toContainText('الصفوف قبل التنظيف 4 وبعده 3');

    const downloadPromise = page.waitForEvent('download');
    await page.getByRole('link', { name: 'تحميل CSV', exact: true }).click();
    const download = await downloadPromise;
    const csv = await readFile(await download.path(), 'utf8');
    // Header + 3 cleaned rows; the duplicate «عدن;10» row is gone.
    expect(csv.trim().split(/\r?\n/)).toEqual(['الفرع,المبيعات', 'عدن,10', 'صنعاء,-5', 'تعز,0']);
  });
});

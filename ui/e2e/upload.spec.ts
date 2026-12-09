import { expect, test, upload, uploadAndWait, CSV_CLEAN, CSV_EMPTY } from './fixtures';

test.describe('file upload @upload', () => {
  test('keeps upload, chat, tools and export controls inert before a file is chosen', async ({ page }) => {
    await page.goto('/');

    await expect(page.getByRole('button', { name: 'رفع الملف وبدء التحليل' })).toBeDisabled();
    await expect(page.getByLabel('اسأل عن بياناتك')).toBeDisabled();
    await expect(page.getByRole('button', { name: 'إرسال' })).toBeDisabled();
    for (const name of ['استكشاف البيانات', 'فحص الجودة', 'تنظيف البيانات', 'رسم بياني']) {
      await expect(page.getByRole('button', { name, exact: true })).toBeDisabled();
    }
    await expect(page.getByRole('button', { name: 'تراجع عن آخر تنظيف' })).toBeDisabled();
    // Before a dataset exists the exports render as disabled buttons, not links.
    for (const name of ['تحميل CSV', 'تحميل Excel', 'تقرير PDF']) {
      await expect(page.getByRole('button', { name, exact: true })).toBeDisabled();
      await expect(page.getByRole('link', { name, exact: true })).toHaveCount(0);
    }
    await expect(page.getByText('لم يُرفع ملف بعد')).toBeVisible();
    await expect(page.getByText('ستظهر معاينة البيانات هنا')).toBeVisible();
  });

  test('enables the submit button once a file is selected', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('اختيار ملف بيانات CSV أو Excel').setInputFiles({
      name: 'data.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from('a;b\n1;2\n'),
    });
    await expect(page.getByRole('button', { name: 'رفع الملف وبدء التحليل' })).toBeEnabled();
  });

  test('accepts a file picked through the visible file-picker control', async ({ page }) => {
    await page.goto('/');
    const chooser = page.waitForEvent('filechooser');
    await page.locator('.file-picker').click();
    const fileChooser = await chooser;
    await fileChooser.setFiles({
      name: 'picked.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from(CSV_CLEAN, 'utf8'),
    });
    await expect(page.getByRole('button', { name: 'رفع الملف وبدء التحليل' })).toBeEnabled();
    await page.getByRole('button', { name: 'رفع الملف وبدء التحليل' }).click();
    await expect(page.getByRole('table')).toBeVisible();
    await expect(page.locator('#datasetStatus')).toContainText('picked.csv');
  });

  test('rejects an unsupported file extension with a clear alert', async ({ page }) => {
    await page.goto('/');
    await upload(page, { name: 'notes.txt', mimeType: 'text/plain', content: 'just some text' });
    await expect(page.getByRole('alert')).toContainText('صيغة الملف غير مدعومة');
    await expect(page.getByRole('table')).toHaveCount(0);
    await expect(page.getByText('لم يُرفع ملف بعد')).toBeVisible();
  });

  test('rejects a malformed CSV and keeps the workspace empty', async ({ page }) => {
    await page.goto('/');
    await upload(page, { content: 'a,b\n"unclosed,2\n' });
    await expect(page.getByRole('alert')).toContainText('تعذّرت قراءة الملف');
    await expect(page.getByRole('table')).toHaveCount(0);
  });

  test('shows column headers, row and column counts after upload', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);

    const table = page.getByRole('table');
    await expect(table.getByRole('columnheader')).toHaveText(['الفرع', 'المبيعات']);
    await expect(table.getByRole('row')).toHaveCount(5); // header + 4 data rows
    await expect(page.locator('#datasetStatus')).toContainText('dataset.csv');
  });

  test('replaces the dataset and clears the conversation on a second upload', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page, { name: 'first.csv', content: 'x;y\n1;2\n' });
    await expect(page.getByRole('columnheader')).toHaveText(['x', 'y']);

    await page.getByRole('button', { name: 'استكشاف البيانات', exact: true }).click();
    await expect(page.getByRole('log')).toContainText('عدد الصفوف: 1');

    await uploadAndWait(page, { name: 'second.csv', content: CSV_CLEAN });
    await expect(page.getByRole('columnheader')).toHaveText(['الاسم', 'الدرجة']);
    await expect(page.locator('#datasetStatus')).toContainText('second.csv');
    // The conversation resets with the new dataset.
    await expect(page.getByRole('log')).toContainText('اسأل عن الملف أو اختر أداة تحليل من القائمة');
    await expect(page.getByRole('log').getByText('عدد الصفوف: 1')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'تراجع عن آخر تنظيف' })).toBeDisabled();
  });

  test('handles a header-only CSV without data rows', async ({ page }) => {
    await page.goto('/');
    await upload(page, { content: CSV_EMPTY });
    // No table is rendered for an empty dataset; the empty state explains why.
    await expect(page.getByText('الملف لا يحتوي على صفوف للمعاينة')).toBeVisible();
    await expect(page.locator('#datasetStatus dd').first()).toHaveText(/^[⁦]?0[⁩]?$/);
  });
});

import { expect, test, uploadAndWait, rowCount, CSV_CLEAN } from './fixtures';

test.describe('data cleaning @clean', () => {
  test('proposes a cleaning plan and cancelling leaves the data untouched', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);
    await expect(rowCount(page)).toHaveText(/^[\u2066]?4[\u2069]?$/);

    await page.getByRole('button', { name: 'تنظيف البيانات', exact: true }).click();
    const proposal = page.getByRole('dialog', { name: 'مراجعة تنظيف الملف' });
    await expect(proposal).toBeVisible();
    await expect(proposal).toContainText('يزيل الصفوف الفارغة والمكررة');

    await proposal.getByRole('button', { name: 'إلغاء' }).click();
    await expect(proposal).toBeHidden();
    await expect(rowCount(page)).toHaveText(/^[\u2066]?4[\u2069]?$/);
    await expect(page.getByRole('button', { name: 'تراجع عن آخر تنظيف' })).toBeDisabled();
    await expect(page.getByRole('log')).not.toContainText('الصفوف قبل التنظيف');
  });

  test('Escape dismisses the proposal without applying it', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);
    await page.getByRole('button', { name: 'تنظيف البيانات', exact: true }).click();
    const proposal = page.getByRole('dialog', { name: 'مراجعة تنظيف الملف' });
    await expect(proposal).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(proposal).toBeHidden();
    await expect(rowCount(page)).toHaveText(/^[\u2066]?4[\u2069]?$/);
  });

  test('confirming the proposal mutates the dataset and enables undo', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);

    await page.getByRole('button', { name: 'تنظيف البيانات', exact: true }).click();
    const proposal = page.getByRole('dialog', { name: 'مراجعة تنظيف الملف' });
    await proposal.getByRole('button', { name: 'تأكيد التنظيف' }).click();
    await expect(proposal).toBeHidden();

    const log = page.getByRole('log');
    await expect(log).toContainText('الصفوف قبل التنظيف 4 وبعده 3');
    await expect(log).toContainText('اكتمل تنظيف الملف');
    await expect(rowCount(page)).toHaveText(/^[\u2066]?3[\u2069]?$/);
    await expect(page.getByRole('table').getByRole('row')).toHaveCount(4);
    await expect(page.getByRole('button', { name: 'تراجع عن آخر تنظيف' })).toBeEnabled();
  });

  test('undo restores the pre-clean snapshot and disables itself again', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);
    await page.getByRole('button', { name: 'تنظيف البيانات', exact: true }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'تأكيد التنظيف' }).click();
    await expect(rowCount(page)).toHaveText(/^[\u2066]?3[\u2069]?$/);

    await page.getByRole('button', { name: 'تراجع عن آخر تنظيف' }).click();
    await expect(page.getByRole('log')).toContainText('استُعيدت البيانات');
    await expect(rowCount(page)).toHaveText(/^[\u2066]?4[\u2069]?$/);
    await expect(page.getByRole('table').getByRole('row')).toHaveCount(5);
    await expect(page.getByRole('button', { name: 'تراجع عن آخر تنظيف' })).toBeDisabled();
  });

  test('cleaning an already-tidy file reports no changes and keeps undo off', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page, { content: CSV_CLEAN });

    await page.getByRole('button', { name: 'تنظيف البيانات', exact: true }).click();
    await page.getByRole('dialog', { name: 'مراجعة تنظيف الملف' })
      .getByRole('button', { name: 'تأكيد التنظيف' }).click();

    await expect(page.getByRole('log')).toContainText('لم يحتج الملف إلى تغييرات');
    await expect(rowCount(page)).toHaveText(/^[\u2066]?3[\u2069]?$/);
    await expect(page.getByRole('button', { name: 'تراجع عن آخر تنظيف' })).toBeDisabled();
  });
});

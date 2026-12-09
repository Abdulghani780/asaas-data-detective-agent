import { expect, test } from './fixtures';

test.describe('theme and RTL layout @theme', () => {
  test('the document is Arabic RTL in both themes', async ({ page }) => {
    await page.goto('/');
    const html = page.locator('html');
    await expect(html).toHaveAttribute('lang', 'ar');
    await expect(html).toHaveAttribute('dir', 'rtl');
    await expect(html).toHaveAttribute('data-theme', 'light');

    await page.getByRole('button', { name: 'المظهر الداكن' }).click();
    await expect(html).toHaveAttribute('data-theme', 'dark');
    await expect(html).toHaveAttribute('dir', 'rtl');
  });

  test('defaults to light theme and persists the chosen theme across reloads', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');

    const toggle = page.getByRole('button', { name: 'المظهر الداكن' });
    await toggle.click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    await expect(page.getByRole('button', { name: 'المظهر الفاتح' })).toBeVisible();

    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    await expect(page.getByRole('button', { name: 'المظهر الفاتح' })).toBeVisible();

    await page.getByRole('button', { name: 'المظهر الفاتح' }).click();
    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  });

  test('the header logo swaps between dark and light assets per theme', async ({ page }) => {
    await page.goto('/');
    const brand = page.locator('.site-header__brand img');
    await expect(brand).toHaveAttribute('src', '/logo-dark.png');

    await page.getByRole('button', { name: 'المظهر الداكن' }).click();
    await expect(brand).toHaveAttribute('src', '/logo-light.png');
  });

  test('RTL keeps logical layout: regions inherit right-to-left direction', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
    const direction = await page.getByRole('log').evaluate((el) => getComputedStyle(el).direction);
    expect(direction).toBe('rtl');
    const headerDirection = await page.locator('.site-header').evaluate((el) => getComputedStyle(el).direction);
    expect(headerDirection).toBe('rtl');
  });
});

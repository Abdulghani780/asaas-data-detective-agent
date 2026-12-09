import { expect, test, uploadAndWait, openProvider } from './fixtures';

const CONNECTED_STATUS = {
  connected: true,
  base_url: 'http://127.0.0.1:9/v1',
  active_model: 'mock-fast',
  models: ['mock-fast', 'mock-heavy'],
};

test.describe('LLM provider settings @llm', () => {
  test('provider panel opens from the hero link and presets fill the API URL', async ({ page }) => {
    await page.goto('/');
    await openProvider(page);

    const baseUrl = page.getByLabel('رابط API', { exact: true });
    // The default preset is OpenRouter.
    await expect(baseUrl).toHaveValue('https://openrouter.ai/api/v1');

    await page.getByLabel('المزوّد', { exact: true }).selectOption('openai');
    await expect(baseUrl).toHaveValue('https://api.openai.com/v1');

    await page.getByLabel('المزوّد', { exact: true }).selectOption('ollama');
    await expect(baseUrl).toHaveValue('http://127.0.0.1:11434/v1');

    await page.getByLabel('المزوّد', { exact: true }).selectOption('custom');
    await expect(baseUrl).toHaveValue('');
  });

  test('editing the provider form clears a previous connection error', async ({ page }) => {
    await page.goto('/');
    await openProvider(page);
    const baseUrl = page.getByLabel('رابط API', { exact: true });
    await baseUrl.fill('http://example.com/v1'); // plain http on a remote host is rejected
    await page.getByRole('button', { name: 'ربط وجلب النماذج' }).click();
    await expect(page.getByRole('alert')).toContainText('HTTPS');

    await baseUrl.fill('http://127.0.0.1:1/v1');
    await expect(page.getByRole('alert')).toHaveCount(0);
  });

  test('an unreachable provider shows an error and local analysis keeps working', async ({ page }) => {
    await page.goto('/');
    await openProvider(page);
    await page.getByLabel('المزوّد', { exact: true }).selectOption('custom');
    await page.getByLabel('رابط API', { exact: true }).fill('http://127.0.0.1:1/v1');
    await page.getByLabel('مفتاح API', { exact: true }).fill('test-key');
    await page.getByRole('button', { name: 'ربط وجلب النماذج' }).click();

    await expect(page.getByRole('alert')).toContainText('تعذر الوصول');
    // The hero still offers local analysis and uploads work without a provider.
    await expect(page.getByRole('link', { name: 'التحليل المحلي' })).toBeVisible();
    await uploadAndWait(page);
    await page.getByRole('button', { name: 'استكشاف البيانات', exact: true }).click();
    await expect(page.getByRole('log')).toContainText('عدد الصفوف: 4');
  });

  test('a successful connection shows the connected state and a model picker', async ({ page }) => {
    await page.goto('/');
    await openProvider(page);

    // Mock the provider-management endpoints so the UI path is exercised
    // without depending on a real external LLM service.
    await page.route('**/api/v1/llm/connect', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(CONNECTED_STATUS) }));
    await page.route('**/api/v1/llm/select-model', (route) => {
      const requested = route.request().postDataJSON() as { model_name?: string };
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ ...CONNECTED_STATUS, active_model: requested.model_name ?? 'mock-fast' }),
      });
    });

    await page.getByLabel('المزوّد', { exact: true }).selectOption('custom');
    await page.getByLabel('رابط API', { exact: true }).fill('http://127.0.0.1:9/v1');
    await page.getByLabel('مفتاح API', { exact: true }).fill('test-key');
    await page.getByRole('button', { name: 'ربط وجلب النماذج' }).click();

    // The hero action flips to the connected label and the status line shows the model.
    await expect(page.getByRole('link', { name: 'مزوّد النماذج متصل' })).toBeVisible();
    await expect(page.locator('.provider__status')).toContainText('mock-fast');

    // The model picker appears with the provider's model list.
    const modelSelect = page.getByLabel('النموذج', { exact: true });
    await expect(modelSelect).toBeVisible();
    await expect(modelSelect.locator('option')).toHaveText(['mock-fast', 'mock-heavy']);

    const selectResponse = page.waitForResponse('**/api/v1/llm/select-model');
    await modelSelect.selectOption('mock-heavy');
    await selectResponse;
    await expect(page.locator('.provider__status')).toContainText('mock-heavy');
  });
});

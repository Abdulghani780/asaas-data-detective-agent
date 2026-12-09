import { test as base, expect, type Page } from '@playwright/test';

export { expect };

/**
 * Shared fixtures for the Data Detective E2E suite.
 *
 * `pageErrors` is an auto fixture: every test that imports `test` from this
 * module fails if the page throws an uncaught error, and the messages are
 * attached to the report for debugging.
 */
export const test = base.extend<{ pageErrors: string[] }>({
  pageErrors: [
    async ({ page }, use, testInfo) => {
      const errors: string[] = [];
      page.on('pageerror', (error) => errors.push(error.message));
      await use(errors);
      if (errors.length > 0) {
        await testInfo.attach('uncaught-page-errors', {
          body: errors.join('\n'),
          contentType: 'text/plain',
        });
      }
      expect(errors, 'the page threw uncaught errors').toEqual([]);
    },
    { auto: true },
  ],
});

// ---------------------------------------------------------------------------
// Dataset fixtures (CSV, semicolon-separated like the app's Arabic exports)
// ---------------------------------------------------------------------------

/** Four rows, one exact duplicate pair, a negative and a zero value. */
export const CSV_DUPLICATES = '﻿الفرع;المبيعات\nعدن;10\nعدن;10\nصنعاء;-5\nتعز;0\n';

/** A tidy file: no duplicates, no missing cells — cleaning should change nothing. */
export const CSV_CLEAN = 'الاسم;الدرجة\nأحمد;90\nسارة;80\nليلى;70\n';

/** Two rows with one empty numeric cell (quality check counts it as missing). */
export const CSV_MISSING = 'name;value\na;\nb;5\n';

/** Header-only file: parses fine but has no data rows. */
export const CSV_EMPTY = 'name;value\n';

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

export interface UploadOptions {
  name?: string;
  mimeType?: string;
  content?: string;
}

/** Chooses a file in the upload input without submitting the form. */
export async function chooseFile(page: Page, options: UploadOptions = {}): Promise<void> {
  const { name = 'dataset.csv', mimeType = 'text/csv', content = CSV_DUPLICATES } = options;
  await page.getByLabel('اختيار ملف بيانات CSV أو Excel').setInputFiles({
    name,
    mimeType,
    buffer: Buffer.from(content, 'utf8'),
  });
}

/** Chooses a file and submits the upload form. */
export async function upload(page: Page, options: UploadOptions = {}): Promise<void> {
  await chooseFile(page, options);
  await page.getByRole('button', { name: 'رفع الملف وبدء التحليل' }).click();
}

/** Uploads a file and waits until the evidence table is rendered. */
export async function uploadAndWait(page: Page, options: UploadOptions = {}): Promise<void> {
  await upload(page, options);
  await expect(page.getByRole('table')).toBeVisible();
}

/** The big row counter in the dataset status card. */
export function rowCount(page: Page) {
  return page.locator('#datasetStatus dd').first();
}

/** The column counter in the dataset status card. */
export function columnCount(page: Page) {
  return page.locator('#datasetStatus dd').nth(1);
}

/** The chat log region. */
export function chatLog(page: Page) {
  return page.getByRole('log');
}

/** The chat composer textarea. */
export function chatInput(page: Page) {
  return page.getByLabel('اسأل عن بياناتك');
}

/** Sends a chat message through the composer (Enter submits). */
export async function sendChat(page: Page, message: string): Promise<void> {
  await chatInput(page).fill(message);
  await chatInput(page).press('Enter');
}

/** Opens the provider settings panel via the hero link. */
export async function openProvider(page: Page): Promise<void> {
  await page.getByRole('link', { name: /التحليل المحلي|مزوّد النماذج متصل/ }).click();
  await expect(page.locator('#provider')).toHaveJSProperty('open', true);
}

/** Asserts the page does not scroll horizontally. */
export async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const dimensions = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    content: document.documentElement.scrollWidth,
  }));
  expect(dimensions.content, `scrollWidth ${dimensions.content} > viewport ${dimensions.viewport}`).toBeLessThanOrEqual(
    dimensions.viewport,
  );
}

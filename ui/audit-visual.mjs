import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const OUT_DIR = 'audit-visual';
fs.mkdirSync(OUT_DIR, { recursive: true });

const BASE_URL = 'http://127.0.0.1:8010';
const SAMPLE_CSV = `\ufeffالفرع;المبيعات\nعدن;10\nعدن;10\nصنعاء;-5\nتعز;0\n`;

async function capture() {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    locale: 'ar-SA',
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();

  const errors = [];
  const consoleLogs = [];
  page.on('console', msg => consoleLogs.push(`${msg.type()}: ${msg.text()}`));
  page.on('pageerror', err => errors.push(err.message));
  page.on('requestfailed', req => errors.push(`Request failed: ${req.url()} ${req.failure()?.errorText}`));

  console.log('=== Capturing visual states ===\n');

  // 1. Empty state
  await page.goto(BASE_URL, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1000);
  await page.screenshot({ path: path.join(OUT_DIR, '01-empty-light.png'), fullPage: true });
  console.log('✓ 01-empty-light.png');

  // 2. Upload data
  const fileInput = page.locator('input[type="file"]').first();
  await fileInput.setInputFiles({
    name: 'مبيعات.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(SAMPLE_CSV),
  });
  await page.getByRole('button', { name: 'رفع الملف وبدء التحليل' }).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(OUT_DIR, '02-with-data-light.png'), fullPage: true });
  console.log('✓ 02-with-data-light.png');

  // 3. Chart view
  await page.getByRole('button', { name: 'رسم بياني' }).click();
  await page.waitForTimeout(1500);
  await page.getByRole('button', { name: 'الرسم', exact: true }).click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, '03-chart-light.png'), fullPage: true });
  console.log('✓ 03-chart-light.png');

  // 4. Chat interaction
  await page.getByRole('button', { name: 'المعاينة' }).click();
  await page.waitForTimeout(500);
  await page.getByLabel('اسأل عن بياناتك').fill('كم عدد الصفوف المكررة؟');
  await page.getByLabel('اسأل عن بياناتك').press('Enter');
  await page.waitForTimeout(2000);
  await page.screenshot({ path: path.join(OUT_DIR, '04-chat-light.png'), fullPage: true });
  console.log('✓ 04-chat-light.png');

  // 5. Dark mode
  await page.getByRole('button', { name: /المظهر/ }).click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, '05-dark-mode.png'), fullPage: true });
  console.log('✓ 05-dark-mode.png');

  // 6. Dark mode with data
  await page.getByRole('button', { name: 'الرسم', exact: true }).click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, '06-dark-chart.png'), fullPage: true });
  console.log('✓ 06-dark-chart.png');

  // 7. Mobile viewport (375px)
  await page.setViewportSize({ width: 375, height: 812 });
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, '07-mobile-light.png'), fullPage: true });
  console.log('✓ 07-mobile-light.png');

  // 8. Mobile menu
  await page.getByRole('button', { name: 'القائمة', exact: true }).click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, '08-mobile-menu.png'), fullPage: true });
  console.log('✓ 08-mobile-menu.png');

  // 9. Provider panel
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole('link', { name: /التحليل المحلي|التحليل/ }).click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, '09-provider-panel.png'), fullPage: true });
  console.log('✓ 09-provider-panel.png');

  // 10. Confirm dialog
  await page.getByRole('button', { name: 'تنظيف البيانات' }).click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, '10-confirm-dialog.png'), fullPage: true });
  console.log('✓ 10-confirm-dialog.png');

  // 11. Table view after cleanup (reset)
  await page.keyboard.press('Escape');
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, '11-after-cleanup.png'), fullPage: true });
  console.log('✓ 11-after-cleanup.png');

  await browser.close();

  console.log(`\n📊 Console logs: ${consoleLogs.length}`);
  console.log(`\n🚨 Errors: ${errors.length}`);
  errors.forEach(e => console.log(`  ❌ ${e}`));

  console.log(`\n📁 Screenshots saved to: ${OUT_DIR}/`);
}

capture().catch(console.error);
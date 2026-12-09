import { chromium, firefox } from 'playwright';
import fs from 'fs';
import path from 'path';

const OUT_DIR = 'unslop-audit';
fs.mkdirSync(OUT_DIR, { recursive: true });

const BASE_URL = 'http://127.0.0.1:8010';

// Sample CSV data for testing
const SAMPLE_CSV = `\ufeffالفرع;المبيعات\nعدن;10\nعدن;10\nصنعاء;-5\nتعز;0\n`;

async function audit(browserType, browserName) {
  const browser = await browserType.launch();
  const context = await browser.newContext({
    locale: 'ar-SA',
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();

  const errors = [];
  page.on('console', msg => {
    if (msg.type() === 'error') errors.push(msg.text());
  });
  page.on('pageerror', err => errors.push(err.message));

  console.log(`\n=== ${browserName} Audit ===`);

  // 1. Initial load - empty state
  await page.goto(BASE_URL, { waitUntil: 'networkidle' });
  await page.waitForLoadState('domcontentloaded');
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-01-empty.png`), fullPage: true });
  console.log('  ✓ Empty state captured');

  // Check RTL
  const dir = await page.getAttribute('html', 'dir');
  const lang = await page.getAttribute('html', 'lang');
  console.log(`  dir="${dir}" lang="${lang}"`);

  // 2. Upload file
  const fileInput = page.locator('input[type="file"]').first();
  await fileInput.setInputFiles({
    name: 'مبيعات.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(SAMPLE_CSV),
  });
  await page.getByRole('button', { name: 'رفع الملف وبدء التحليل' }).click();
  await page.waitForTimeout(1000);
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-02-with-data.png`), fullPage: true });
  console.log('  ✓ With data captured');

  // 3. Test chart view - first trigger chart generation
  await page.getByRole('button', { name: 'رسم بياني' }).click();
  await page.waitForTimeout(1500);
  await page.getByRole('button', { name: 'الرسم', exact: true }).click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-03-chart.png`), fullPage: true });
  console.log('  ✓ Chart view captured');

  // 4. Test chat
  await page.getByRole('button', { name: 'المعاينة' }).click();
  await page.getByLabel('اسأل عن بياناتك').fill('كم عدد الصفوف المكررة؟');
  await page.getByLabel('اسأل عن بياناتك').press('Enter');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-04-chat.png`), fullPage: true });
  console.log('  ✓ Chat response captured');

  // 5. Dark mode
  await page.getByRole('button', { name: /المظهر/ }).click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-05-dark.png`), fullPage: true });
  console.log('  ✓ Dark mode captured');

  // 6. Dark mode with data
  await page.getByRole('button', { name: 'الرسم', exact: true }).click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-06-dark-chart.png`), fullPage: true });
  console.log('  ✓ Dark chart captured');

  // 7. Mobile viewport
  await page.setViewportSize({ width: 375, height: 812 });
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-07-mobile.png`), fullPage: true });
  console.log('  ✓ Mobile viewport captured');

  // 8. Mobile menu
  await page.getByRole('button', { name: 'القائمة', exact: true }).click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-08-mobile-menu.png`), fullPage: true });
  console.log('  ✓ Mobile menu captured');

  // 9. Provider panel
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole('link', { name: /التحليل المحلي|التحليل/ }).click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-09-provider.png`), fullPage: true });
  console.log('  ✓ Provider panel captured');

  // 10. Export dialog (trigger clean to get confirm dialog)
  await page.getByRole('button', { name: 'تنظيف البيانات' }).click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT_DIR, `${browserName}-10-confirm-dialog.png`), fullPage: true });
  console.log('  ✓ Confirm dialog captured');
  await page.keyboard.press('Escape');

  await browser.close();

  // Audit checks
  console.log(`\n  ${browserName} Issues Found:`);
  if (errors.length > 0) {
    errors.forEach(e => console.log(`    ❌ Console Error: ${e}`));
  } else {
    console.log('    ✅ No console errors');
  }

  return { browserName, errors };
}

async function main() {
  console.log('Starting unslop audit...');
  const results = await Promise.all([
    audit(chromium, 'chromium'),
    audit(firefox, 'firefox'),
  ]);

  console.log('\n=== Summary ===');
  results.forEach(r => {
    console.log(`${r.browserName}: ${r.errors.length === 0 ? '✅ Clean' : `❌ ${r.errors.length} errors`}`);
  });

  // Generate report
  const report = `# Unslop Audit Report

Generated: ${new Date().toISOString()}

## Screenshots Captured

### Chromium
- Empty state
- With data (table view)
- Chart view
- Chat response
- Dark mode
- Dark chart
- Mobile (375px)
- Mobile menu
- Provider panel
- Confirm dialog

### Firefox
- Same set

## Console Errors
${results.map(r => `### ${r.browserName}\n${r.errors.length === 0 ? 'None' : r.errors.map(e => `- ${e}`).join('\n')}`).join('\n\n')}

## Visual Audit Checklist (per unslop)

### Spacing
- [ ] 4px grid rhythm
- [ ] Equal spacing for equal elements
- [ ] Sidebar density check

### Color
- [ ] Single neutral ramp (sand/ink)
- [ ] Three text roles (ink-1, ink-2, ink-3)
- [ ] One accent (gold) used sparingly
- [ ] No hue gradients on surfaces
- [ ] No gradient text
- [ ] No colored glows/shadows

### Icons
- [ ] No emoji in interface
- [ ] Single icon set (lucide)
- [ ] Consistent size (18px) and stroke (1.5)

### Copy
- [ ] No exclamation marks
- [ ] No greeting headlines
- [ ] Short labels
- [ ] No hype words
- [ ] Tabular numbers

### Type
- [ ] Thmanyah Sans for UI
- [ ] Thmanyah Serif Display for headings
- [ ] Thmanyah Serif Text for prose
- [ ] Weights 400-600 only
- [ ] No uppercase tracked labels
- [ ] No italic for emphasis

### RTL
- [ ] dir="rtl" on html
- [ ] lang="ar"
- [ ] Logical properties used
- [ ] Directional icons flipped

### Layout
- [ ] App proportions (sidebar ~320px)
- [ ] Container capped at 1200px
- [ ] No dead empty bands
- [ ] Mobile stacks in reading order

### Motion
- [ ] No looping animations
- [ ] No transition-all
- [ ] Reduced motion respected
`;

  fs.writeFileSync(path.join(OUT_DIR, 'report.md'), report);
  console.log(`\nReport saved to ${OUT_DIR}/report.md`);
}

main().catch(console.error);
import { expect, test, uploadAndWait, chatInput, chatLog, sendChat, CSV_DUPLICATES, CSV_MISSING } from './fixtures';

test.describe('analysis chat @chat', () => {
  test('guides the user before any dataset is uploaded', async ({ page }) => {
    await page.goto('/');
    await expect(chatLog(page)).toContainText('ارفع ملف بيانات لبدء المحادثة');
    await expect(chatInput(page)).toBeDisabled();
    await expect(chatInput(page)).toHaveAttribute('placeholder', 'ارفع ملفًا أولًا');
    await expect(page.getByRole('button', { name: 'إرسال' })).toBeDisabled();
  });

  test('shows the data-ready hint and enables the composer after upload', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);
    await expect(chatLog(page)).toContainText('اسأل عن الملف أو اختر أداة تحليل من القائمة');
    await expect(chatInput(page)).toBeEnabled();
    await expect(chatInput(page)).toHaveAttribute('placeholder', 'كم عدد الصفوف المكررة؟');
  });

  test('sends a message with Enter and shows both sides of the conversation', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);

    await sendChat(page, 'مرحبا');
    const log = chatLog(page);
    await expect(log).toContainText('مرحبا');
    await expect(log).toContainText('يمكنني مساعدتك في معاينة ملفك');
    // User and agent turns are labelled.
    await expect(log.getByText('أنت', { exact: true })).toBeVisible();
    await expect(log.getByText('محقق البيانات', { exact: true })).toBeVisible();
    // The composer is cleared for the next question.
    await expect(chatInput(page)).toHaveValue('');
  });

  test('keeps Shift+Enter as a newline instead of submitting', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);

    await chatInput(page).fill('السطر الأول');
    await chatInput(page).press('Shift+Enter');
    await chatInput(page).pressSequentially('السطر الثاني');
    await expect(chatInput(page)).toHaveValue('السطر الأول\nالسطر الثاني');
    await expect(chatLog(page).getByText('السطر الأول')).toHaveCount(0);
  });

  test('keeps the send button disabled while the draft is empty or blank', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);
    const send = page.getByRole('button', { name: 'إرسال' });
    await expect(send).toBeDisabled();
    await chatInput(page).fill('   ');
    await expect(send).toBeDisabled();
    await chatInput(page).fill('سؤال');
    await expect(send).toBeEnabled();
  });

  test('explore quick action reports real row and column counts', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);
    await page.getByRole('button', { name: 'استكشاف البيانات', exact: true }).click();
    const log = chatLog(page);
    await expect(log).toContainText('عدد الصفوف: 4');
    await expect(log).toContainText('عدد الأعمدة: 2');
    await expect(log).toContainText('الفرع');
    await expect(log).toContainText('المبيعات');
  });

  test('quality quick action reports duplicates and missing cells', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page, { content: CSV_DUPLICATES });
    await page.getByRole('button', { name: 'فحص الجودة', exact: true }).click();
    await expect(chatLog(page)).toContainText('الصفوف المكررة: 1');
    await expect(chatLog(page)).toContainText('إزالة 1 صفاً مكرراً');
  });

  test('quality check counts empty cells as missing', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page, { content: CSV_MISSING });
    await page.getByRole('button', { name: 'فحص الجودة', exact: true }).click();
    await expect(chatLog(page)).toContainText('الصفوف المكررة: 0');
    await expect(chatLog(page)).toContainText('الخلايا المفقودة: 1');
    await expect(chatLog(page)).toContainText('معالجة 1 خلية مفقودة');
  });

  test('aggregate questions are answered from the file, not invented', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page, { content: CSV_DUPLICATES });
    await sendChat(page, 'كم مجموع المبيعات؟');
    await expect(chatLog(page)).toContainText('مجموع «المبيعات» يساوي 15');
  });

  test('an unmatched prompt gets the local fallback reply', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);
    await sendChat(page, 'احكي لي نكتة');
    await expect(chatLog(page)).toContainText('لم أجد أداة تنفّذ هذا الطلب');
  });

  test('the chart quick action renders chart evidence and switches the view', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);
    await page.getByRole('button', { name: 'رسم بياني', exact: true }).click();

    const chart = page.getByRole('figure', { name: /مجموع المبيعات/ });
    await expect(chart).toBeVisible();
    await expect(chart.getByRole('listitem')).toHaveText([/عدن[\s⁦]*20/, /صنعاء[\s⁦]*−5/, /تعز[\s⁦]*0/]);
    await expect(page.getByRole('button', { name: 'الرسم', exact: true })).toHaveAttribute('aria-pressed', 'true');

    await page.getByRole('button', { name: 'المعاينة', exact: true }).click();
    await expect(page.getByRole('table')).toBeVisible();
    await expect(page.getByRole('button', { name: 'المعاينة', exact: true })).toHaveAttribute('aria-pressed', 'true');
  });

  test('a dropped connection shows an error alert and keeps the conversation', async ({ page }) => {
    await page.goto('/');
    await uploadAndWait(page);
    await page.route('**/api/v1/sessions/*/chat/stream', (route) => route.abort('failed'));

    await sendChat(page, 'كم عدد الصفوف؟');
    await expect(page.getByRole('alert')).toContainText('تعذر الوصول للمساعد');
    // The user turn stays in the log; the composer is usable again.
    await expect(chatLog(page)).toContainText('كم عدد الصفوف؟');
    await expect(chatInput(page)).toBeEnabled();
  });
});

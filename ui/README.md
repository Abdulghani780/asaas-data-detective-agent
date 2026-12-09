# ui — واجهة محقق البيانات

React 19 + TypeScript + Vite، عربية RTL (`dir="rtl"`) مع دعم الثيمين الفاتح والداكن.
تعتمد الواجهة على حزمة `asaas-ui` المحلية في `src/asaas-ui` (مكوّنات SiteHeader،
الأزرار، البطاقات، الجداول، ومكوّن المساعد) وملفّات المحتوى في `src/content/ar.ts`.

## الأوامر

```bash
npm ci
npm run dev        # خادم تطوير Vite مع بروكسي API إلى 127.0.0.1:8010
npm run build      # tsc -b ثم vite build إلى dist/
npm run lint       # oxlint
npm run test:e2e   # يبني الواجهة ثم يشغّل Playwright (Chromium + Firefox + mobile)
```

## البنية

- `src/pages/HomePage.tsx` — شاشة العمل الوحيدة: رأس الصفحة، لوحة مجموعة البيانات،
  لوحة الأدلة (جدول/رسم)، وpanel المحادثة.
- `src/lib/workspace.ts` — كل حالة البيانات ونداءات API.
- `src/lib/api.ts` — عميل API مع الأنواع.
- `src/components/` — DatasetPanel وEvidencePanel وChatPanel.
- `src/asaas-ui/` — حزمة المكوّنات المحلية (لا تُنشر؛ تُنسخ من قالب asaas-ui).
- `e2e/` — اختبارات Playwright حسب الميزة (`@upload` `@chat` `@clean` `@export`
  `@llm` `@responsive` `@theme` `@visual`).

## ملاحظات

- في الإنتاج يقدّم FastAPI الواجهة من `ui/dist`؛ يجب `npm run build` قبل تشغيل الخادم.
- `playwright.config.ts` يشغّل خادم FastAPI حقيقيًا بقاعدة SQLite ومجلدات مؤقتة،
  لذا `npm run test:e2e` يشترط وجود اعتماديات Python في `requirements.txt`.

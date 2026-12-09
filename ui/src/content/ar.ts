/**
 * Arabic interface dictionary for Data Detective Agent.
 * Every fixed interface string lives here; components call `t('key')`.
 * The kit's own words (close, retry, loading…) follow `<html lang>`.
 */
export const ar = {
  // Document / header
  'doc.title': 'محقق البيانات | أساس الذكاء الاصطناعي',
  'doc.description': 'مساحة محقق البيانات لفحص ملفات CSV وExcel وتحليلها ومراجعة نتائجها.',

  // Header
  'brand.name': 'أساس الذكاء الاصطناعي',
  'brand.tagline': 'أساس الذكاء الاصطناعي · لذكاء أكثر سيادة',
  'brand.seal': 'موثّق من أساس الذكاء الاصطناعي',
  'nav.home': 'الرئيسية',
  'nav.docs': 'توثيق',
  'theme.toLight': 'المظهر الفاتح',
  'theme.toDark': 'المظهر الداكن',

  // Hero
  'hero.title': 'محقق البيانات',
  'hero.lead': 'افحص بياناتك، وراجع نتائج التحليل والتغييرات على ملفك',
  'hero.providerConnected': 'مزوّد النماذج متصل',
  'hero.localAnalysis': 'التحليل المحلي',

  // Dataset panel
  'file.title': 'ملف البيانات',
  'file.choose': 'اختر ملف',
  'file.browse': 'تصفّح',
  'file.hint': 'الحد الأقصى للملف 25 ميجابايت',
  'file.inputLabel': 'اختيار ملف بيانات CSV أو Excel',
  'file.submit': 'رفع الملف وبدء التحليل',
  'file.uploading': 'جارٍ رفع الملف…',
  'file.empty': 'لم يُرفع ملف بعد',
  'file.rows': 'الصفوف',
  'file.columns': 'الأعمدة',

  // Tools
  'tools.title': 'أدوات التحليل',
  'tools.explore': 'استكشاف البيانات',
  'tools.quality': 'فحص الجودة',
  'tools.clean': 'تنظيف البيانات',
  'tools.chart': 'رسم بياني',
  'tools.undo': 'تراجع عن آخر تنظيف',
  'tools.undoing': 'جارٍ استعادة البيانات…',

  // Exports
  'exports.title': 'تصدير البيانات',
  'exports.csv': 'تحميل CSV',
  'exports.excel': 'تحميل Excel',
  'exports.pdf': 'تقرير PDF',

  // Provider settings
  'provider.title': 'إعدادات مزوّد النماذج',
  'provider.label': 'المزوّد',
  'provider.baseUrl': 'رابط API',
  'provider.apiKey': 'مفتاح API',
  'provider.connect': 'ربط وجلب النماذج',
  'provider.connecting': 'جارٍ الاتصال…',
  'provider.model': 'النموذج',
  'provider.connectedWith': 'النموذج الحالي',
  'provider.localNote': 'الملف والأدوات الأساسية يعملان محليًا',
  'provider.privacy': 'عند الربط، قد يُرسل نص سؤالك للمزوّد لاختيار الأداة. لا تُرسل صفوف الملف تلقائيًا.',
  'provider.custom': 'رابط مخصص',

  // Evidence
  'evidence.title': 'أدلة التحليل',
  'evidence.viewTable': 'المعاينة',
  'evidence.viewChart': 'الرسم',
  'evidence.viewLabel': 'عرض الأدلة',
  'evidence.loading': 'جارٍ قراءة أعمدة الملف…',
  'evidence.empty': 'ستظهر معاينة البيانات هنا',
  'evidence.noRows': 'الملف لا يحتوي على صفوف للمعاينة',
  'evidence.noRowsHint': 'اختر ملفًا من لوحة ملف البيانات لعرض الأعمدة والصفوف',
  'evidence.captionPrefix': 'أول',
  'evidence.captionSuffix': 'صفوف من الملف',
  'evidence.emptyCell': 'فارغة',
  'evidence.chartSum': 'مجموع',
  'evidence.chartValues': 'قيم',
  'evidence.chartBy': 'حسب',

  // Chat
  'chat.title': 'المحادثة',
  'chat.hint': 'نتائج من أدوات التحليل',
  'chat.emptyWithData': 'اسأل عن الملف أو اختر أداة تحليل من القائمة',
  'chat.emptyNoData': 'ارفع ملف بيانات لبدء المحادثة',
  'chat.you': 'أنت',
  'chat.agent': 'محقق البيانات',
  'chat.placeholderWithData': 'كم عدد الصفوف المكررة؟',
  'chat.placeholderNoData': 'ارفع ملفًا أولًا',
  'chat.inputLabel': 'اسأل عن بياناتك',
  'chat.send': 'إرسال',
  'chat.working': 'جارٍ تنفيذ التحليل…',
  'chat.undoEvidence': 'استعادة البيانات',
  'chat.failedEvidence': 'تعذّر تنفيذ الطلب',

  // Tool names
  'tool.explore_data': 'استكشاف البيانات',
  'tool.check_quality': 'فحص الجودة',
  'tool.clean_data': 'تنظيف البيانات',
  'tool.propose_clean': 'اقتراح تنظيف',
  'tool.generate_chart_spec': 'رسم بياني',
  'tool.summarize_numeric': 'حساب من الملف',
  'tool.sandbox_python': 'تحليل بايثون',

  // Actions (quick prompts)
  'action.explore': 'استكشف البيانات',
  'action.quality': 'افحص جودة البيانات',
  'action.clean': 'نظف البيانات واحذف المكرر',
  'action.chart': 'اعرض رسم بياني للبيانات',

  // Clean proposal dialog
  'proposal.confirm': 'تأكيد التنظيف',

  // Errors
  'error.network': 'تعذّر الوصول إلى الخادم. أعد المحاولة بعد استعادة الاتصال.',
  'error.generic': 'تعذّر إكمال الطلب. حاول مجددًا.',
  'error.unreadable': 'أعاد الخادم استجابة غير قابلة للقراءة',
  'error.analysisIncomplete': 'لم تكتمل نتيجة التحليل. حاول مرة أخرى.',

  // Boundary
  'boundary.title': 'تعذّر فتح مساحة العمل',
  'boundary.retry': 'إعادة فتح محقق البيانات',
} as const;

export type ArKey = keyof typeof ar;

export function t(key: ArKey): string {
  return ar[key];
}

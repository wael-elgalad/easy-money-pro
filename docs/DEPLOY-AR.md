# دليل النشر — Easy Money Pro

نشر التطبيق على الإنترنت مجاناً في ~15 دقيقة، من جزأين:

| الجزء | التقنية | الاستضافة | وظيفته |
|---|---|---|---|
| الواجهة (UI) | Next.js | **Vercel** (مجاني) | شاشات التطبيق، الرسوم، TradingView |
| المحرك | FastAPI (Python) | **Render** (مجاني) | الأسعار الحية من Bybit + توليد الإشارات + WebSocket |

لماذا جزأان؟ لأن Vercel لا يشغّل عمليات Python طويلة الأمد ولا يدعم WebSocket، بينما Render يدعمهما عبر Docker.

---

## الخطوة 1 — رفع الكود إلى GitHub (منتهية تلقائياً)

الكود مرفوع على: `https://github.com/wael-elgalad/easy-money-pro`.

## الخطوة 2 — نشر المحرك على Render

1. ادخل [render.com](https://render.com) وسجّل بحساب GitHub.
2. **New → Blueprint** واختر مستودع `easy-money-pro`.
3. سيعرض Render الخدمة `easymoney-engine` المعرفة في `render.yaml` — اضغط **Apply**.
4. انتظر البناء (~5 دقائق). ستحصل على رابط مثل: `https://easymoney-engine.onrender.com`
5. تحقق: افتح `https://easymoney-engine.onrender.com/api/health` — يجب أن يرجع JSON فيه حالة السوق.

### إعدادات المحرك بعد أول نشر (Render → easymoney-engine → Environment)

| المتغير | القيمة | ملاحظة |
|---|---|---|
| `CORS_ORIGINS` | رابط Vercel من الخطوة 3 (مثل `https://easymoney.vercel.app`) | يمنع مواقع أخرى من استدعاء محركك |
| `API_KEY` | سر عشوائي طويل (اختياري لكن مستحسن) | إن فعّلته، ضع نفس القيمة في Vercel كـ `NEXT_PUBLIC_API_KEY` |

ملاحظة مجانية: خطة Render المجانية "تنام" بعد 15 دقيقة بلا استخدام، وأول طلب بعد النوم يستغرق ~50 ثانية للإقلاع. لخدمة تعمل 24/7 بدون نوم استخدم الخطة المدفوعة لاحقاً.

## الخطوة 3 — نشر الواجهة على Vercel

1. ادخل [vercel.com](https://vercel.com) وسجّل بحساب GitHub.
2. **Add New → Project** واختر مستودع `easy-money-pro`.
3. Vercel يكتشف Next.js تلقائياً — لا تغيّر إعدادات البناء.
4. قبل الضغط على Deploy أضف متغير البيئة (Environment Variable):

| المتغير | القيمة |
|---|---|
| `NEXT_PUBLIC_ENGINE_URL` | رابط المحرك من الخطوة 2 (مثل `https://easymoney-engine.onrender.com`) |

5. اضغط **Deploy**. ستحصل على رابط مثل: `https://easymoney.vercel.app`
6. **مهم:** بعد معرفة الرابط النهائي، ارجع لـ Render وضَع نفس الرابط في `CORS_ORIGINS` ثم اضغط Manual Deploy → Deploy latest branch (إعادة نشر واحدة).

## الخطوة 4 — التحقق النهائي

افتح رابط Vercel من الموبايل وتأكد من:
- الحالة **LIVE** (أخضر) ويتحرك السعر لحظياً — الاتصال WebSocket مباشر بمحرك Render.
- مخطط TradingView يعمل (BYBIT:XAUUSDT.P).
- صفحة الإشارات تعرض بيانات والتنبيهات تصل.

## لاحقاً — تحويله APK للموبايل

بعد ما يشتغل الرابط جيداً على كروم الموبايل:
1. **PWA فوري:** افتح الرابط من كروم الموبايل → قائمة ⋮ → **Add to Home screen** — يتحول لتطبيق بأيقونة خاصة على الشاشة الرئيسية (بدون أي أدوات إضافية).
2. **APK حقيقي للتوزيع:** ادخل [pwabuilder.com](https://www.pwabuilder.com) وضع رابط Vercel → Package for Stores → Android — يولد APK/AAB جاهزاً (المشروع يحتوي أصلاً `manifest.webmanifest` + أيقونات + service worker جاهزة لهذا الغرض).
3. **Google Play:** من مخرجات PWABuilder خُذ حزمة TWA وارفعها، أو استخدم Bubblewrap CLI.

## تحديث التطبيق مستقبلاً

أي تعديل في الكود يُدفع إلى GitHub → Vercel يعيد النشر تلقائياً خلال دقيقة → التحديث يصل لكل المستخدمين فوراً **بدون** بناء APK جديد (لأن التطبيق يقرأ من الرابط). لتحديث المحرك: Render يعيد النشر تلقائياً مع كل push أيضاً.

## بنية المستودع

```
├── src/                    ← واجهة Next.js (تُنشر على Vercel)
│   ├── app/                ← الصفحات و API
│   ├── components/easymoney/ ← شاشات التطبيق (Dashboard/Signals/Chart/...)
│   └── lib/easymoney/      ← عميل REST + WebSocket للمحرك
├── mini-services/trading-engine/ ← محرك الإشارات Python (يُنشر على Render)
│   ├── app/providers/bybit.py ← مصدر الأسعار: Bybit XAUUSDT (المصدر الوحيد)
│   ├── app/engines/        ← محركات التحليل (structure/liquidity/trend/...)
│   └── Dockerfile          ← حاوية النشر على Render
├── render.yaml             ← مخطط Render (Blueprint)
├── public/manifest.webmanifest ← إعدادات PWA (للتثبيت/APK)
└── docker-compose.yml      ← تشغيل محلي متكامل (اختياري)
```

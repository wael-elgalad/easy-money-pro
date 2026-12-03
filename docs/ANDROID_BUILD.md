# Easy Money Pro — Android / iOS Build (Capacitor)

الواجهة PWA جاهزة للتثبيت على الشاشة الرئيسية فورًا، وبطبقة Capacitor كاملة لبناء APK/IPA أصلي.

## 0) الحقيقة أولًا

- بيئة الـ sandbox **لا تحتوي Android SDK / Java**، لذلك الـ APK الفعلي يُبنى على جهازك. كل الإعداد والملفات هنا جاهزة ومختبرة منطقيًا.
- Push Notifications على أجهزة حقيقية تتطلب: Web Push (VAPID) على السيرفر + اختبار فعلي على Android وiOS **قبل الإعلان عن دعمها**.

## 1) تجهيز حزمة الويب

```bash
cd /path/to/easy-money-pro
bun install
bun run build            # ينتج .next/standalone (سيرفر Next) + public/
```

Capacitor يغلّف صفحات ويب — التطبيق هنا معماري كـ **remote app shell** (يشير إلى URL السيرفر المنشور)، وهو الأنسب لأن محرك التداول والـ WebSocket يعيشان على السيرفر وليس داخل الـ APK.

## 2) إعداد Capacitor (أول مرة على جهازك)

```bash
bun add @capacitor/core @capacitor/cli @capacitor/android @capacitor/ios
cp capacitor.config.ts .            # موجود بالفعل في جذر المستودع
# عدّل server.url في capacitor.config.ts إلى URL تطبيقك المنشور (HTTPS)
bunx cap add android
bunx cap add ios        # على macOS فقط
```

## 3) بناء APK

```bash
bunx cap sync android
cd android
./gradlew assembleDebug       # → android/app/build/outputs/apk/debug/app-debug.apk
# للإصدار (store):
./gradlew bundleRelease       # يتطلب signing config في android/app/build.gradle
```

المتطلبات: JDK 17 + Android SDK (API 34). في Android Studio: `Build → Generate Signed Bundle/APK`.

## 4) Push Notifications (سيرفر)

1. ولّد VAPID keys وضعها في `.env`:
   ```bash
   pip install py_vapid pywebpush
   ```
   ثم أضف `WEB_PUSH_PUBLIC_KEY` / `WEB_PUSH_PRIVATE_KEY` وأعد تشغيل المحرك.
2. الواجهة: Service Worker (`public/sw.js`) يحتوي معالجات `push` و`notificationclick` جاهزة. أضف زر "Enable alerts" يستدعي `Notification.requestPermission()` ويُسجّل الاشتراك عند الـ backend (نقطة `/api/push/subscribe` تُضاف عند تفعيل الميزة).
3. Capacitor على Android: استخدم `@capacitor/push-notifications` (مُهيأ في capacitor.config.ts) مع FCM.

## 5) اختبار الموبايل (مطلوب قبل النشر)

- [ ] التثبيت كـ PWA على Chrome/Android وSafari/iOS (Add to Home Screen)
- [ ] التشغيل بدون إنترنت يفتح الـ shell (service worker cache) مع حالة "offline" صادقة
- [ ] الشارت: pinch-zoom وpan بإصبعين/إصبع واحد على أحجام 360px → 430px → tablet → desktop
- [ ] لا يوجد Horizontal Overflow في أي صفحة (الـ shell يمنعه بالتصميم: `max-w-lg` + `overflow-x-auto` للشرائط فقط)
- [ ] الإشعارات داخل التطبيق تعمل والـ badge يتحدث
- [ ] (بعد ربط VAPID) الإشعارات تصل والتطبيق **مغلق تمامًا** — على Android وiOS على حدة
- [ ] Bottom nav آمن مع safe-area (iPhone notch)

## 6) ملاحظات معمارية

- `server.url` في capacitor.config.ts يعني أن تحديثات الواجهة لا تتطلب إصدار APK جديد (الـ shell يحمّل من السيرفر). لو أردت bundle محلي كامل، غيّر الاستراتيجية إلى `webDir` بعد بناء نسخة static من الواجهة وتوجيه API عبر HTTPS domain.
- `androidScheme: https` + `cleartext: false` — لا HTTP داخل التطبيق.

# EASY MONEY PRO
## AI-Powered Trading Signal Platform — Mobile-First

منصة تحليل أسواق وتوليد إشارات تداول مبنية على **بيانات سوق حقيقية** وقواعد **قابلة للاختبار**، بتصميم **Mobile-First** (Dark Trading Interface). الإصدار الأول يقدم التحليل والإشارات وخطط التداول فقط — **لا ينفّذ صفقات حقيقية**.

**السوق المستهدف:** XAUUSDT (الذهب) على Bybit USDT Perpetual — مع مزود بديل حقيقي (OKX · XAUT-USDT) يُستخدم تلقائيًا عندما تكون نطاقات Bybit غير قابلة للوصول من الشبكة (وهو الوضع في بيئة الـ sandbox).

---

## 1. ما الذي يفعله التطبيق فعليًا؟

| القدرة | التنفيذ |
|---|---|
| بيانات لحظية | Bybit v5 (REST + WebSocket) أو OKX v5 كـ fallback — شموع 1m/5m/15m/1h/4h/1d |
| تحقق من مواصفات العقد | يُجلب Tick Size / Qty Step / Min Qty / Min Notional / حالة التداول **من الـ API مباشرة** — لا افتراضات |
| تحديد حالة السوق | Market Regime Engine (ADX + DI + ATR percentile — لا مؤشر واحد) |
| البنية السعرية | Market Structure Engine: Swings مؤكدة، HH/HL/LH/LL، BOS، CHoCH، MSS (تعريف رياضي موثق) |
| السيولة | Liquidity Engine: EQH/EQL، BSL/SSL، Sweeps، PDH/PDL، جلسات آسيا/لندن/نيويورك |
| Trend Following | Trend Engine: محاذاة HTF → Pullback → Displacement → BOS → مناطق دخول/أهداف |
| Early Reversal | Reversal Engine: التسلسل العشري الكامل (Sweep → Reclaim → Watch → MSS → Retest → Entry → Invalidation) |
| تقييم الإشارات | نظام 100 نقطة بعشرة عوامل موزونة + **بوابات إلزامية** لا يمكن تجاوزها |
| دورة حياة الإشارة | آلة حالات كاملة من SETUP_DETECTED حتى TARGET_2_HIT / STOP_LOSS_HIT |
| إدارة المخاطر | Risk Engine: حجم الصفقة على مواصفات العقد الحقيقية، Tick/Step rounding، رسوم، صافي R، Partial TP، Break-Even، Trailing |
| Backtesting | محرك تاريخي بلا Lookahead/Repainting، SL-first التحفظي، Walk-Forward + Out-of-Sample |
| Journal & Analytics | سجل كامل + Win Rate / PF / Max DD / Expectancy / Monthly / Long-Short / Trend-Reversal |
| تنبيهات | In-app + WebSocket فوري + Webhook + scaffolding جاهز لـ Web Push (VAPID) |
| الموبايل | PWA مثبتة على الشاشة الرئيسية + Capacitor config جاهز للبناء على Android/iOS |

**تم التحقق فعليًا في هذه الجلسة:** 41 اختبار آلي ناجح، بيانات حية من OKX (ذهب ~3656$)، إشارة انعكاس حقيقية مكتشفة (LONG REVERSAL · score 79 · RR 1.50)، وتقرير Backtest على 1500 شمعة حقيقية.

---

## 2. بنية المستودع

```
├── src/                              # واجهة Next.js 16 (React 19 + TypeScript + Tailwind 4)
│   ├── app/                          #   صفحة واحدة (/) — shell تطبيق الموبايل
│   ├── components/easymoney/         #   Dashboard / Signals / Chart / Journal / Analytics / Settings
│   └── lib/easymoney/                #   API client (XTransformPort) + WS hook + Zustand store
├── mini-services/trading-engine/     # المحرك — Python FastAPI (منفذ 3010)
│   ├── app/
│   │   ├── providers/                #   bybit.py (أساسي) · okx.py (بديل) · manager.py
│   │   ├── market/                   #   CandleStore + MarketFeed (WS upstream, gap repair)
│   │   ├── engines/                  #   indicators, regime, structure, liquidity,
│   │   │                             #   trend, reversal, scoring, risk, backtest, analytics
│   │   ├── services/                 #   Orchestrator (آلة الحالات) + Notifications
│   │   ├── api/routes.py             #   REST endpoints
│   │   └── main.py                   #   FastAPI app + /ws endpoint
│   ├── tests/                        #   41 اختبار (unit + regression + integration)
│   ├── alembic/                      #   ترحيلات قاعدة البيانات
│   ├── requirements.txt · Dockerfile · start.sh
├── docs/                             # ARCHITECTURE · API_DESIGN · DATABASE_SCHEMA · ANDROID_BUILD
├── docker-compose.yml                # PostgreSQL 16 + المحرك
├── capacitor.config.ts               # إعداد بناء Android/iOS
├── .github/workflows/ci.yml          # CI: pytest + eslint
└── .env.example
```

## 3. التشغيل

### من GitHub (على جهازك أو داخل Codespaces)

```bash
git clone https://github.com/wael-elgalad/easy-money-pro.git
cd easy-money-pro

# توليد أيقونات PWA (ملفات PNG ثنائية لا تُخزَّن في git)
python3 scripts/gen_icons.py

# 1) المحرك
cd mini-services/trading-engine
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../../.env.example .env        # MARKET_DATA_PROVIDER=bybit على سيرفرك
bash start.sh                     # uvicorn على :3010

# 2) الواجهة (نافذة ثانية)
cd ../..
bun install || npm install
npm run dev                       # Next.js على :3000
```

> لا يوجد ملف `bun.lock` في المستودع البعيد — `bun install` / `npm install` يولّده تلقائيًا.
> بديل بلا تثبيت محلي: افتح الـ repo على GitHub → **Code → Codespaces → Create codespace** → نفّذ نفس الأوامر داخل المتصفح.

### في بيئة الـ sandbox (الحالية)
النظام يشغّل `bun run dev` تلقائيًا — وسكربت الـ dev يشغّل محرك التداول أولًا (`mini-services/trading-engine/start.sh`). افتح الـ Preview Panel.

- الواجهة: `/` عبر الـ gateway
- المحرك: يُوجَّه تلقائيًا عبر `?XTransformPort=3010` (لا منافذ مطلقة في الكود)

### على جهازك/سيرفرك

```bash
# 1) Backend
cd mini-services/trading-engine
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../../.env.example .env      # عدّل EMP_DATABASE_URL و MARKET_DATA_PROVIDER=bybit
alembic upgrade head            # أو دع create_all يعمل عند أول تشغيل
bash start.sh                   # uvicorn على :3010

# 2) Frontend
cd ../..
bun install
bun run dev                     # Next.js على :3000 — يوجّه /api و /ws للمحرك تلقائيًا؟
```

> **ربط الواجهة بالمحرك خارج الـ sandbox:** في الـ sandbox يتم التوجيه عبر Caddy (`XTransformPort`). على سيرفرك استخدم أي reverse proxy يحوّل `/api/*` و `/ws` إلى `localhost:3010`، أو عدّل `src/lib/easymoney/api.ts` (`ENGINE_PORT`) ليناسب بيئتك.

### Docker (production)

```bash
cp .env.example .env    # عيّن POSTGRES_PASSWORD و API_KEY
docker compose up -d --build
```

يشغّل PostgreSQL 16 + المحرك مع ترحيلات Alembic تلقائيًا.

## 4. الاختبارات

```bash
cd mini-services/trading-engine
python -m pytest tests -q      # 41 passed في هذه الجلسة
```

- **Unit:** مؤشرات (ATR/ADX/EMA/Pivots)، بنية، سيولة، مخاطر، تقييم
- **Regression:** تسلسل الانعكاس العشري كاملًا، الإبطال، سياسة الدخول المتأخر، قاعدة SL-first، منع التكرار
- **Integration:** دورة API كاملة بمزود اختبار حتمي + Backtest endpoint

## 5. ملاحظات أمان

- لا يوجد أي API Secret في الواجهة — التطبيق يقرأ بيانات عامة فقط (Public Market Data)
- مفتاح `API_KEY` (اختياري) يحمي نقاط التعديل عبر `X-API-Key`
- كل الحسابات تقديرية وتُعرض بوضوح؛ لا تنفيذ أوامر حقيقي في الإصدار الأول إطلاقًا
- الأسرار عبر Environment Variables فقط؛ لا تسجيل للأسرار في الـ logs

## 6. التوثيق التفصيلي

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — الهندسة، تعريفات المحركات الرياضية، آلة الحالات، سياسات Bias
- [docs/API_DESIGN.md](docs/API_DESIGN.md) — كل الـ endpoints و WebSocket
- [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) — جداول Schema والعلاقات
- [docs/ANDROID_BUILD.md](docs/ANDROID_BUILD.md) — Capacitor / Android APK / Web Push

## 7. حدود الإصدار الأول (بصراحة)

- Bybit محجوب من شبكة الـ sandbox (CloudFront 403) — المظاهرة الحية تعمل على OKX · XAUT-USDT (ذهب حقيقي 1 token = 1 oz). على سيرفرك: `MARKET_DATA_PROVIDER=bybit` → XAUUSDT حرفيًا.
- بناء APK فعلي يتطلب Android SDK/Java على جهازك (الـ sandbox لا يحتويها) — الإعداد كامل وجاهز في docs/ANDROID_BUILD.md.
- Web Push يتطلب VAPID keys + اختبار على أجهزة حقيقية قبل الإعلان عن دعمه — scaffolding جاهز فقط.
- استراتيجيات الإصدار الأول بإعدادات محافظة ونتيجة Backtest غير مربحة بعد (Expectancy −0.2R على العينة الحالية) — التحسين جاري بالـ Walk-Forward وليس بالـ curve-fitting.

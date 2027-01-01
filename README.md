# CAVT × School 42 · AI Documentation Officer

مساعد ذكاء اصطناعي ثنائي اللغة (**العربية والإنجليزية**) موثّق بالمصادر يعمل كطبقة قراءة فقط (**Read-Only AI Layer**) فوق عينات **الديوان (`DIWAN`)** و**المجلدات المشتركة (`SHARED_FOLDERS`)** لكلية التدريب المهني المتقدم (**CAVT**) — مع فرض الصلاحيات قبل الاسترجاع، التمييز بين الإصدارات المعتمدة والمسودات، كشف التناقضات، اقتراح التصنيف والحفظ بموافقة بشرية صريحة، والشفافية الكاملة في جودة المسح الضوئي العربي (`OCR`).

> **مبدأ أساسي:** الأنظمة الأصلية (`DIWAN` والمجلدات المشتركة) تبقى المرجع المعتمد الوحيد، وكل إجراءات التصنيف والحفظ في هذه النسخة عبارة عن **محاكاة آمنة (`simulated=True, source_modified=False`)** تتطلب تأكيدًا بشريًا صريحًا.

[لوحة الفريق](https://github.com/users/0xFuzzyCactus/projects/1/views/2) · [فهرس المهام](docs/issue-index.md) · [سيناريو العرض الحي](docs/demo.md) · [سجل نتائج الاختبارات](docs/results.md) · [خطة الستة أشهر](docs/roadmap.md)

---

## 1) الهدف وحالات الاستخدام الأربع (MVP Functional Scope)

1. **UC1 · الإجراء المعتمد (`T1`):** الإجابة عن *"ما أحدث إجراء مشتريات معتمد؟"* باختيار الإصدار المعتمد الأحدث (`v3`) فوق المسودة الأحدث غير المعتمدة (`v4`) والإصدارات الملغاة (`v2`) مع ذكر المرجع والإصدارات السابقة والزمن.
2. **UC2 · تلخيص الاتفاقيات المؤسسية وكشف التناقض (`T2`):** تلخيص مراسلات ومحاضر وقرارات الشريك (`Partner X`) بترتيب زمني مع استشهادات موثقة، كشف التناقض مع المسودات الأولية (`30` مقابل `45` متدربًا)، والامتناع الصريح عند غياب الدليل.
3. **UC3 · اقتراح التصنيف والحفظ مع تعديل المراجع (`T4` و `T5`):** اقتراح الفئة والقسم المسؤول والمجلد والوسوم استنادًا إلى بند صريح في دليل التصنيف (`GUIDE-SEC-3.2`) مع دعم تعديل المراجع أو الرفض والتأكيد الصريح وسجل تدقيق بدون تعديل المصادر الأصلية.
4. **UC4 · استخراج المتابعات المعلقة:** تحديد المراسلات التي تحتاج متابعة (`DOC-013`) مع فصل الحالات المؤكدة عن الحالات غير المحسومة (`DOC-014`, `status=unknown`)، بالإضافة إلى دعم البحث ثنائي اللغة (`AR ↔ EN`) والتنبيه عند انخفاض جودة `OCR` العربي.

---

## 2) أعضاء الفريق ومساهماتهم

| العضو | حساب GitHub والفرع | نطاق العمل والمسؤوليات المنجزة |
| --- | --- | --- |
| **A · Ahmad** (AI Engineer) | `YAZALAMEEH` (`Ahmad`) | اختيار نماذج Gemini (`gemini-helium` و `gemini-embedding-001` بأبعاد `768` مع L2 Normalization)، البحث ثنائي اللغة وإعادة الترتيب ([src/agent/](src/agent/))، حَكَم الإصدارات والتحقق الصارم من الاستشهادات (`T1`)، تلخيص الاتفاقيات وكشف التعارض (`T2`)، اقتراح التصنيف وتعديل المراجع (`T4`)، استخراج المتابعات المعلقة وتمييز الحالات غير المحسومة، اختبارات [tests/retrieval/](tests/retrieval/) و [tests/filing/](tests/filing/)، وتوثيق هذا الدليل و [docs/roadmap.md](docs/roadmap.md). |
| **B · Hadi** (Systems, Security & DevOps) | `0xFuzzyCactus` (`hadi`) | بيئة التطوير الموحدة (`Makefile`, `pgserver`, Docker Compose, CI)، العقود الصارمة (`extra="forbid"`, fail-closed ACLs في [src/api/schemas.py](src/api/schemas.py) و [contracts/](contracts/))، موصلات القراءة فقط لـ `DIWAN` و `SHARED_FOLDERS` ([src/connectors/](src/connectors/))، إدارة الجلسات وفرض الصلاحيات قبل الاسترجاع ([src/api/auth.py](src/api/auth.py), [src/api/access.py](src/api/access.py))، محاكاة المراجعة البشرية وسجل التدقيق (`T5` في [src/api/reviews.py](src/api/reviews.py) و [tests/actions/](tests/actions/))، واختبارات الحمل والسعة والمعمارية. |
| **C · abu_wardeh** (Data, UX & QA) | `AbuWardeh07` (`abu_wardeh`) | تجهيز العينة الاصطناعية المعتمدة (**108 سجلات**: 54 ديوان + 54 مجلدات مشتركة، 67 عربي + 41 إنجليزي) في [data/fixtures/mvp_corpus.json](data/fixtures/mvp_corpus.json)، معالجة PDF و `OCR` العربي وتقييم جودته وبناء فهرس `pgvector` ([src/ingestion/](src/ingestion/))، واجهة Streamlit ثنائية اللغة (`RTL/LTR`) مع شاشة المراجعة البشرية ومستعرض الوثيقة وسجل التدقيق ([src/ui/](src/ui/))، اختبارات `T3` لمنع التسريب ([tests/permissions/](tests/permissions/))، وتوثيق [docs/results.md](docs/results.md) و [docs/demo.md](docs/demo.md). |

---

## 3) التبعيات والتقنيات المعتمدة

- **اللغة وإدارة الحزم:** Python `3.12` (مقفل عبر `uv.lock` ومتزامن مع [requirements.txt](requirements.txt) و [pyproject.toml](pyproject.toml)).
- **الذكاء الاصطناعي والتضمين:** المكتبة الرسمية `google-genai>=3.8,<4` — نموذج التوليد `gemini-helium` (`thinking_level="low"`, `store=False`, Structured JSON) ونموذج التضمين `gemini-embedding-001` بأبعاد `768` مطبّعة (L2-normalized).
- **الخدمة والواجهة:** `FastAPI` + `Uvicorn` + `Pydantic v2` + `Streamlit` (دعم كامل للعربية `RTL` والإنجليزية `LTR`).
- **التخزين والبحث المتجهي:** `PostgreSQL` + `pgvector` (`vector(768)` عبر `pgserver` محليًا بدون Docker أو عبر Docker Compose).
- **معالجة الوثائق و `OCR`:** `PyMuPDF` + `Pillow` + `Tesseract tessdata_fast` (`ara` + `eng` محفوظة محليًا في `.local/tessdata`).
- **الجودة والاختبارات:** `pytest`، `ruff` (lint + format)، و `locust` لاختبارات الحمل.

---

## 4) الإعداد والتشغيل من نسخة نظيفة (Clean Clone)

```sh
git clone git@github.com:0xFuzzyCactus/CAVT-AI-Agent.git
cd CAVT-AI-Agent
```

### المسار الأول: التشغيل المحلي المباشر (بدون Docker — مناسب لجميع الأجهزة)

يتطلب Git و Make و Python 3 (مع `venv` و `pip`). الإعداد الأول يتصل بالإنترنت لتنزيل `uv` و Python 3.12 والحزم المقفلة وبيانات `Tesseract` (`ara` و `eng`).

```sh
make setup
make check
make smoke
make dev
```

- افتح واجهة الاستخدام: `http://127.0.0.1:8501`
- افتح توثيق الـ API التفاعلي (OpenAPI): `http://127.0.0.1:8000/docs`
- أوقف الخدمات بـ `Ctrl+C`. في المرات اللاحقة يكفي `make dev`، وأعد `make setup` بعد أي تغيير في التبعيات.
- *(اختياري للاختبارات الحية مع Gemini API)*: أضف `GEMINI_API_KEY=...` داخل ملف `.env` المحلي (**ممنوع رفع `.env` أو أي مفاتيح إلى Git**).

| الأمر | الوظيفة |
| --- | --- |
| `make setup` | يثبّت `.venv` المقفلة، يولّد `.env` بكلمات مرور محلية عشوائية أول مرة، ويحمّل بيانات `OCR` (`ara` و `eng`) |
| `make check` | يفحص توافق `uv.lock` مع `requirements.txt` ويشغّل `ruff check` و `ruff format --check` ثم `pytest` |
| `make test` | يشغّل حزمة اختبارات `pytest` فقط |
| `make smoke` | يشغّل PostgreSQL/pgvector و FastAPI و Streamlit على منافذ حرة مؤقتة ويتحقق من الجاهزية ثم يغلقها |
| `make dev` | يشغّل القاعدة المحلية المستمرة و FastAPI (`8000`) و Streamlit (`8501`) |
| `make lock` | يحدّث `uv.lock` ويصدّر `requirements.txt` بعد تعديل `pyproject.toml` |

### المسار الثاني: التشغيل عبر Docker Compose

```sh
make up      # يشغّل scripts/setup_env.py --env-only ثم docker compose up -d --build --wait
make down    # يوقف الحاويات
```

أو بدون `make`:

```sh
python3 scripts/setup_env.py --env-only
docker compose up -d --build --wait --wait-timeout 120
```

---

## 5) تحميل البيانات الآمنة وبناء الفهرس

- جميع البيانات المستخدمة في المستودع **اصطناعية ومعتمدة بالكامل** (لا توجد أي وثائق حقيقية لـ CAVT أو بيانات شخصية) — راجع [data/README.md](data/README.md):
  - `data/fixtures/initial_samples.json`: العينة الأولية الأساسية (`8` سجلات).
  - `data/fixtures/mvp_corpus.json`: العينة الموسّعة للـ MVP (**`108` سجلًا** قبل التقطيع: `54` من `DIWAN` و `54` من `SHARED_FOLDERS`، تشمل `67` عربية و `41` إنجليزية، و `16` سجلًا مقيّدًا بالصلاحيات، و `10` سجلات ممسوحة ضوئيًا بدرجات `ocr_quality` متفاوتة).
  - `data/fixtures/expected_qa.json`: حالات الاختبار المرجعية لـ `T1`–`T4`.
- **بناء الفهرس المتجهي (`pgvector`):** تتولى وحدة [src/ingestion/indexing.py](src/ingestion/indexing.py) تقطيع الوثائق (مع الحفاظ على `id, family_id, version, source, source_ref, page, status, access_roles, ocr_quality`) وتخزين متجهات مطبّعة بأبعاد **`768`** متطابقة مع [src/agent/embeddings.py](src/agent/embeddings.py) (`gemini-embedding-001`)، مع `HashEmbeddingProvider` حتمي لاختبارات الـ CI بدون إنترنت.

---

## 6) تشغيل الاختبارات والتحقق

- **الفحص الكامل (CI & محلي بدون مفاتيح خارجية):**
  ```sh
  make check
  ```
  النتيجة الفعلية المرصودة على أحدث `main`: **`115 passed, 5 skipped`** (`ruff check` و `ruff format --check` و `uv lock --check` كلها ناجحة؛ الاختبارات الخمسة المتخطاة هي اختبارات Gemini الحية عند عدم ضبط `GEMINI_API_KEY`).
- **اختبارات مخصصة حسب المعيار (`T1`–`T5`):**
  ```sh
  .venv/bin/python -m pytest -q tests/retrieval/ tests/filing/               # البحث ثنائي اللغة + T1 + T2 + T4 + المتابعات
  .venv/bin/python -m pytest -q tests/permissions/test_t3_permissions.py    # T3 منع تسريب الصلاحيات (13 حالة على 108 سجل)
  .venv/bin/python -m pytest -q tests/actions/test_t5_safe_actions.py       # T5 الموافقة البشرية وسجل التدقيق
  .venv/bin/python -m pytest -q tests/ingestion/ tests/integration/         # OCR العربي + الفهرسة + الواجهة ثنائية اللغة
  ```
- **تشغيل الاختبارات الحية مع Gemini API (`gemini-embedding-001` + `gemini-helium`):**
  بعد إضافة `GEMINI_API_KEY` إلى `.env` المحلي، شغّل:
  ```sh
  .venv/bin/python -m pytest -q -s tests/retrieval/ tests/filing/
  ```

---

## 7) أدوار العرض ونقاط خدمة الـ API

تُستخرج الهوية والدور **حصريًا على الخادم** من جلسة موثّقة (`Authorization: Bearer <token>`) ويُرفض أي دور مرسل من العميل (`extra="forbid"`):

| الدور التجريبي | الصلاحيات في العرض |
| --- | --- |
| **`staff.demo`** | يرى الوثائق العامة المصرح بها للموظفين فقط؛ محجوب بالكامل عن `DOC-005` / `DOC-017` / `DOC-006` / `DOC-018` وممنوع من اعتماد المراجعات (`403`). |
| **`manager.demo`** | يرى الوثائق المصنفة للمديرين (`DOC-005`, `DOC-017`) ويمكنه تنفيذ المراجعة البشرية (`approve` / `override` / `reject`) مع تأكيد صريح؛ يظل محجوبًا عن وثائق `admin` (`DOC-006`, `DOC-018`). |
| **`admin.demo`** | يرى السجلات المقيدة بالإدارة العليا (`DOC-006`, `DOC-018`) ويستعرض سجل التدقيق ضمن صلاحياته. |

**نقاط الـ API المطبّقة فعليًا في [src/api/main.py](src/api/main.py):**
- `GET /health` — فحص جاهزية الخدمة بدون اتصال خارجي.
- `GET /ready` — فحص `pgvector` بحساب التطبيق `cavt_app` ووجود ملفي `Tesseract` (`ara` + `eng`).
- `POST /query` — الاستعلام ثنائي اللغة المصرح به (إعادة `answer, citations, warnings, filing_suggestion`).
- `GET /documents/{document_id}` — فتح الوثيقة المصرح بها فقط (إرجاع `404` موحّد للوثائق المحجوبة أو غير الموجودة لمنع كشف وجودها).
- `POST /reviews` و `GET /reviews/audit` — محاكاة قرار المراجع البشري (`confirmed=true` إجباري) واستعراض سجل التدقيق المختصر.

---

## 8) روابط الوثائق والتسليم

| الوثيقة | الغرض |
| --- | --- |
| [AGENTS.md](AGENTS.md) | تعليمات العمل والحدود المعمارية والأمنية وقواعد المراجعة |
| [TEAM-PLAN.md](TEAM-PLAN.md) و [TASKS.csv](TASKS.csv) | خطة الفريق وتوزيع المهام وقائمة التسليم |
| [CONTRIBUTING.md](CONTRIBUTING.md) | مسار الفروع وطلبات الدمج والفحوصات الآلية |
| [contracts/README.md](contracts/README.md) | عقود البيانات والطلبات والردود والأخطاء |
| [data/README.md](data/README.md) | سياسة البيانات الآمنة وبنية العينة (108 سجلًا) |
| [src/agent/README.md](src/agent/README.md) | توثيق اختيار نماذج Gemini ومنطق الاسترجاع والترتيب |
| [docs/demo.md](docs/demo.md) | سيناريو العرض الحي (7 دقائق) وخطة الطوارئ |
| [docs/results.md](docs/results.md) | سجل نتائج الاختبارات الفعلية (`T1`–`T6`) وتقييم `OCR` العربي |
| [docs/roadmap.md](docs/roadmap.md) | القيود الحالية وخطة التطوير للإنتاج خلال 6 أشهر |
| `docs/architecture.md` و `docs/capacity-costs.md` | المخطط المعماري من صفحة واحدة وورقة السعة والتكاليف الشهرية *(قيد الإنجاز ضمن مهمة 16 / Issue `#17` للمسؤول B)* |

---

## 9) القيود الحالية والضوابط المعلنة بوضوح

1. **بيانات تجريبية فقط:** يعمل الـ MVP على بيانات اصطناعية معتمدة (`mvp_corpus.json`)؛ لا يجوز إرسال أي وثائق حقيقية لـ CAVT إلى واجهات خارجية قبل الحصول على تفويض رسمي وتطبيق ضوابط إقامة البيانات الموضحة في [docs/roadmap.md](docs/roadmap.md).
2. **محاكاة آمنة للكتابة:** إجراءات التصنيف والحفظ في `POST /reviews` محاكاة مسجلة في سجل تدقيق فقط (`simulated=True, source_modified=False`) ولا تعدّل أو تنقل أو تحذف أي ملف في `DIWAN` أو المجلدات المشتركة.
3. **جودة المسح الضوئي العربي (`OCR`):** تحقق المسوحات الواضحة دقة عالية (`1.54% CER`)، بينما قد تنتج المسوحات الرديئة المائلة أخطاء قراءة (مثل قراءة `2026` كـ `2926` عند `85 DPI`)؛ لذا يفعّل النظام تحذيرًا صريحًا يطلب مراجعة الأصل، مع خطة لتوحيد عتبة التحذير بين `ocr.py` (`0.65`) و `access.py`/`versioning.py` (`0.75`).
4. **الربط النهائي والقياس:** وحدات الذكاء الاصطناعي الحية بـ Gemini (`src/agent/`) مختبرة ومنجزة، بينما يعمل مسار `/query` الافتراضي في `main` ببوابة استرجاع محلية حتمية لضمان عمل الاختبارات والعرض بدون اعتماد قسري على الإنترنت؛ وسيتم ربط التبديل الحي وتحديث أرقام `T6` (3 مستخدمين متزامنين) والتكاليف ضمن مهام الإغلاق النهائية (`#16` و `#17`).

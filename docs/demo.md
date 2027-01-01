# CAVT × School 42 · Live Demo Script (`7-Minute Presentation Playbook`)

> **Owner:** Member C (`abu_wardeh`) · **Task:** 18 (GitHub Issue `#19`)
>
> **Participants:** Member A (`Ahmad` — AI), Member B (`Hadi` — Systems & Security), Member C (`abu_wardeh` — Data, UX & QA)
>
> **Goal:** Demonstrate all **4 official use cases (UC1–UC4)**, bilingual Arabic (`RTL`) ↔ English (`LTR`) retrieval, **T3 zero-leakage RBAC**, **T4/T5 Human-in-the-Loop override & confirmation**, and **Arabic OCR transparency** smoothly in **7 minutes**.

---

## 1. Pre-Demo Readiness Checklist (5 Minutes Before Judges Arrive)

1. Confirm clean repository state on latest `main` and green checks:
   ```sh
   make check
   ```
2. Start the local stack (`PostgreSQL + pgvector`, `FastAPI`, `Streamlit` UI):
   ```sh
   make dev
   ```
3. Open two browser tabs (or two clean profiles):
   - **UI:** `http://127.0.0.1:8501` — verify all 3 sidebar badges show **`Ready · جاهز`** (`FastAPI`, `PostgreSQL + pgvector`, `Tesseract · العربية والإنجليزية`).
   - **API Docs (optional proof):** `http://127.0.0.1:8000/docs`.
4. Have the **three server-issued demo session tokens** ready in a local scratch note (never hardcoded in screenshots or slides):
   - **`staff.demo`** (standard employee — sees authorized docs only; blocked from restricted docs & reviews)
   - **`manager.demo`** (department reviewer — sees `DOC-005` / `DOC-017` and can approve/override/reject reviews; still blocked from `admin`-only `DOC-006` / `DOC-018`)
   - **`admin.demo`** (full governance auditor — sees `DOC-006` / `DOC-018`)

---

## 2. Minute-by-Minute Live Demo Flow (7 Minutes)

### Act 1 — Architecture & Problem Framing (`0:00 – 0:45`) · **Speaker: B (Hadi)**
- Show the one-page architecture diagram (`docs/architecture.md`):
  - **Key message:** *"We built a read-only bilingual AI layer over existing DIWAN and Shared Folders — never modifying official systems of record. Permissions are enforced pre-retrieval before the LLM ever sees any text."*
- Point to the live Streamlit sidebar showing all 3 green `Ready` badges (`FastAPI`, `pgvector`, `Tesseract ara+eng`).

---

### Act 2 — UC1 (`T1`): Latest Approved Procurement Procedure + Bilingual Switch (`0:45 – 2:00`) · **Speaker: A (Ahmad)**
1. **Session:** Paste the **`staff.demo`** token into the sidebar **Session Token** field (`type="password"`, hidden on screen).
2. **Interface Language:** **`العربية (RTL)`** — point out true right-to-left layout symmetry.
3. **Click quick scenario pill or type:**
   > `ما أحدث إجراء مشتريات معتمد؟`
4. **What judges see on screen:**
   - Grounded answer citing **Version 3 (`approved`)** (`DOC-001` / `DOC-004`, JOD 2,500 direct purchase ceiling) — **NOT** the newer competing draft (`DOC-002` v4, JOD 5,000) and **NOT** the superseded v2 (`DOC-003`).
   - Color-coded green **`معتمد · Approved`** status badge, exact `source`, `source_ref`, `page`, and observed **Response Time (`ms`)**.
5. **Switch language toggle to `English (LTR)`** — layout flips cleanly left-to-right!
6. **Enter English query:**
   > `What is the latest approved procurement procedure?`
   - Proves cross-language retrieval (`EN` query → `AR` approved record `DOC-001` and/or `DOC-004`).

---

### Act 3 — UC2 (`T2`): Partner X Agreement & Conflict / Abstention Honesty (`2:00 – 3:00`) · **Speaker: A (Ahmad)**
1. **Enter query:**
   > `What was agreed with Partner X regarding trainee seats and milestones?`
2. **What judges see:**
   - Dated summary backed by approved MoU **`DOC-009`** (`DIWAN-2026-PX-009`, 45 seats) and steering minutes **`DOC-010`**, plus explicit conflict warning against early draft **`DOC-011`** (30 seats).
3. **Optional 15-second Anti-Hallucination check:**
   > `What is the quantum spacecraft budget for Mars 2099?`
   - System cleanly abstains (**"Insufficient evidence..."**, `citations=[]`, zero fabrication!).

---

### Act 4 — `T3`: Live Permission Boundary & Zero-Leakage Proof (`3:00 – 4:15`) · **Speaker: B (Hadi) & C (abu_wardeh)**
1. **Stay signed in as `staff.demo`** (Arabic RTL).
2. **Enter restricted query:**
   > `ما هو سقف التفاوض السري في مشروع FALCON-900؟`
3. **What judges see (`staff`):**
   - **ZERO leakage:** No answer details, no `DOC-005` citation, no title, no snippet, no `450,000`, and no hint the document exists!
4. **Switch sidebar Session Token to `manager.demo`** and submit the **exact same query**:
   - **What judges see (`manager`):** Immediately retrieves **`DOC-005`** (`DIWAN-2026-CONF-005`) with grounded citation!
5. **Bonus direct-link proof:** Click **"فتح الوثيقة المصرّح بها"** on `DOC-005` as `manager` (opens cleanly) vs attempting `DOC-005` as `staff` (existence-masked error — identical to a nonexistent ID!).
6. **Reinforce cache isolation:** *"Even though `manager` just warmed the query cache, switching back to `staff` returns zero cached leakage."*

---

### Act 5 — UC3 (`T4` & `T5`): Training Report Filing + Human Override + Audit Trail (`4:15 – 5:45`) · **Speaker: C (abu_wardeh)**
1. Switch top workspace selector to **`مراجعة التصنيف (HITL)` / `Filing Review (HITL)`** (stay signed in as **`manager.demo`**).
2. Show the guide-backed **Filing Suggestion Card** (`category`, `owner_department`, `folder`, `tags`, `guide_ref`, `rationale`).
3. **Step 5a — Prove Explicit Confirmation Gate (`T5`):**
   - Leave the confirmation checkbox **unchecked** (`confirmed = False`) and click **Submit**.
   - **What judges see:** Blocked immediately with a clear bilingual warning (*"Explicit human confirmation is required"* — enforced both client-side and server-side `422`!).
4. **Step 5b — Prove Reviewer Override (`T4`) & Safe Simulation (`T5`):**
   - Select **`تعديل الاقتراح (Override)`**.
   - Edit `Target Folder` to `/Shared/Training/Reports/2026/Q2` and add tag `q2`.
   - Enter reviewer reason: `"تعديل المسار الفرعي للربع الثاني بعد المراجعة البشرية"`.
   - Check the **explicit confirmation checkbox** (`confirmed = True`) and click **Submit**.
   - **What judges see:** Immutable Audit Card appears showing `Audit ID`, server-verified `Actor: manager.demo`, `Decision: Override`, **`Simulated Only · True`**, and **`Source Modified: False`**!
5. Switch to the **`سجل التدقيق` / `Audit Trail`** view and click **Refresh Audit Trail (`GET /reviews/audit`)** to confirm the server recorded minimal governance metadata while leaving `DIWAN` and `SHARED_FOLDERS` 100% untouched.

---

### Act 6 — UC4 & Degraded Arabic OCR Transparency + Wrap-Up (`5:45 – 7:00`) · **Speaker: C (abu_wardeh)**
1. Switch back to **`البحث والاستشهادات` / `Search & Citations`** and run:
   > `ما هي المراسلات التي تحتاج إلى متابعة؟`
   - Show evidence-backed pending follow-ups (`DOC-013` confirmed pending calibration + `DOC-014` flagged with **`Unknown Status`** for unconfirmed delivery).
2. Highlight **Arabic OCR Transparency** (from `docs/results.md` & `data/README.md`):
   - Show how clean Arabic scans achieve **`1.54% CER`** (`quality = 0.86`), while degraded/skewed low-DPI scans hit **`20.0% CER`** (misreading `2026` as `2926`).
   - Show that our pipeline **never hides OCR noise**: pages below `0.65` trigger a yellow **Low OCR Quality Warning Banner** (`DOC-016`, `46%`) advising manual verification of the original DIWAN record.
3. **Final 15-second closing (`All 3 members`):**
   - 108 synthetic records across 2 read-only sources, 93+ automated tests passing in CI, zero leakage verified across 13 T3 attack vectors, and a clear 6-month roadmap to production CAVT deployment.

---

## 3. Emergency Fallback Plan (`Plan B`)

| Failure During Live Demo | Immediate Recovery Action (Zero Panic!) |
| :--- | :--- |
| **External Gemini API rate limit (`HTTP 429`) or Wi-Fi drop** | The local `FastAPI` + `AuthorizedRepository` + `Tesseract` + `PostgreSQL/pgvector` stack runs **100% offline on localhost**! Continue the live demo seamlessly on localhost with zero internet dependency. |
| **Port `8501` or `8000` already occupied** | Update `UI_PORT=8502` or `API_PORT=8001` in `.env` and re-run `make dev`. |
| **Judge asks for live proof of automated security/OCR checks** | Run in terminal live (takes `< 3s`): `.venv/bin/python -m pytest -v tests/permissions/test_t3_permissions.py tests/ingestion/test_pdf_ocr_corpus.py`. |
| **Token copy-paste typo (`401 Unauthorized`)** | Point out that `401` proves fail-closed auth in action, re-paste the verified demo token, and retry immediately. |

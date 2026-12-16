# SkillLens — Resume-Driven Skill Gap Analysis & Trend-Aware Course Recommendation

A full-stack, explainable AI/ML web app that turns a resume into editable skill chips, calibrates readiness with short role-specific questions, verifies skills with manager endorsements and quick quizzes, segments learners into K-Means archetypes, highlights trending high-priority gaps, and ranks courses with a hybrid content + peer recommender.

- **Backend:** FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite (MySQL-ready through `DATABASE_URL`), JWT auth with bcrypt password hashing, refresh tokens, RBAC (`employee`, `manager`, `hr_manager`), audit logging
- **Frontend:** React 18 + TypeScript + Vite + Recharts, light warm palette (`#faf8f5` / `#ffffff`, emerald `#0f766e`, terracotta `#c2410c`, amber `#d97706`, charcoal `#1c1917`)
- **ML/NLP:** `scikit-learn` TF-IDF + cosine similarity, K-Means with silhouette/elbow diagnostics, collaborative filtering + cold-start fallback, prerequisite topological learning paths, `rapidfuzz` controlled fuzzy matching, resume skill extraction, role-question calibration, multi-source verification, trend-weighted gap scoring, career-path simulation, benchmark comparison against content-only and most-popular baselines
- **Bundled data:** 8 curated + 7 Kaggle-mapped job roles (15 total), 12 seeded employees, 42 curated + 64 Kaggle-mapped courses (106 total), 70 canonical skills across 8 categories and 7 domains with prerequisites, 72 synthetic peer course interactions, 11 curated evaluation cases, role trend metadata, and 5-question role check-ins

---

## 1. Project Structure

```text
.
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, CORS, lifespan seeding
│   │   ├── config.py          # .env settings
│   │   ├── access.py          # employee/team access checks
│   │   ├── audit.py           # audit-log helper for sensitive actions
│   │   ├── database.py        # engine, session, Base
│   │   ├── models.py          # SQLAlchemy 2.0 models (incl. verification, interactions, audit)
│   │   ├── schemas.py         # Pydantic v2 request/response models
│   │   ├── auth.py            # bcrypt hashing, JWT access/refresh, RBAC
│   │   ├── domain.py          # shared role/course input normalization
│   │   ├── seed_data.py       # CSV seeding, Kaggle add-ons, demo accounts, manager, interactions
│   │   ├── ml/
│   │   │   ├── normalizer.py      # alias + fuzzy normalization, domains, prerequisites
│   │   │   ├── proficiency.py     # multi-source verification blending + quizzes
│   │   │   ├── clustering.py      # K-Means archetypes, silhouette + elbow diagnostics
│   │   │   ├── career_simulator.py # what-if role/course readiness simulation
│   │   │   ├── resume_parser.py   # PDF/DOCX/TXT/paste resume extraction
│   │   │   ├── questionnaire.py   # role questions, evidence calibration, pacing
│   │   │   ├── trends.py          # demand tier, momentum, trend multipliers
│   │   │   ├── gap_engine.py      # calibrated verified gap scoring, topo learning path
│   │   │   ├── recommender.py     # hybrid gap + cosine + trend + time + CF ranking
│   │   │   └── evaluator.py       # P@K, Recall@K, NDCG@K, MRR + baseline comparison + CLI
│   │   └── routers/           # auth, employees, roles, courses, gap, resume, trends, datasets, evaluation, verification, manager, hr, admin, simulator, ml
│   ├── requirements.txt
│   └── .env.example
├── data/
│   ├── employees.csv
│   ├── job_roles.csv
│   ├── courses.csv
│   ├── skill_taxonomy.json
│   ├── course_interactions.csv
│   ├── evaluation_cases.json
│   ├── role_trends.json
│   ├── role_questionnaires.json
│   ├── kaggle_roles.csv
│   ├── kaggle_courses.csv
│   ├── kaggle_mapping_report.json
│   ├── map_kaggle_datasets.py
│   └── validate_datasets.py
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── api/client.ts
│   │   ├── components/        # CourseCard, CareerSimulator, SkillQuizModal, GapCharts, RoleQuestions, SkillChipsEditor, TrendPanel, Feedback, Icons
│   │   ├── pages/             # AuthPage, Dashboard, ProfilePage, CatalogPage, ManagerPage, HrDashboardPage
│   │   └── styles/global.css
│   ├── package.json
│   └── vite.config.ts
├── tests/                     # pytest: ML units, resume parsing, calibration, trends, API, auth/RBAC, imports
├── pytest.ini
└── README.md
```

Runtime SQLite data is written to `backend/skillgap.db` and is seeded from `data/` on startup. New tables and Kaggle rows are added automatically on restart without overwriting existing records.

---

## 2. Quick Start

Prerequisites: **Python 3.11+**, **Node.js 18+** and npm. The commands below use Windows Git Bash paths for the virtualenv; macOS/Linux variants are shown after.

### Backend

```bash
cd backend
py -3.11 -m venv .venv
.venv/Scripts/python.exe -m pip install --upgrade pip
.venv/Scripts/python.exe -m pip install -r requirements.txt

# Optional: configure environment
cp .env.example .env
# Edit backend/.env and set a long random JWT_SECRET.

# Start API on http://127.0.0.1:8000
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

macOS/Linux:

```bash
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`requirements.txt` includes `pypdf==5.1.0` and `python-docx==1.1.2` for PDF and DOCX resumes. Both are imported lazily: if a library is missing, the resume endpoint still runs for TXT/pasted text and returns a clear error for binary files.

On first start the app creates tables, seeds CSV data, adds mapped Kaggle roles/courses, and creates demo accounts. API docs: <http://127.0.0.1:8000/docs>. Health check: <http://127.0.0.1:8000/api/health>.

### Frontend

Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. Vite proxies `/api` to `http://127.0.0.1:8000`.

### Demo accounts

| Role | Email | Password |
|---|---|---|
| HR Manager | `hr.manager@example.com` | `HRManager@123` |
| Manager (Kavya Menon, Engineering) | `engineering.manager@example.com` | `Manager@123` |
| Employee (EMP-001, Aarav Sharma) | `aarav.sharma@example.com` | `Employee@123` |

Every seeded employee account uses `Employee@123`. The sign-in screen has **Quick fill** buttons for the Employee, Manager, and HR Manager demo accounts.

### Accounts and tokens

- **Public sign-up creates employee accounts only.** `/api/auth/register` returns `403` when `role` is anything other than `employee`. HR accounts are seeded or provisioned directly by an administrator. The sign-up UI has no role selector.
- **The frontend uses both tokens.** Login/register stores the access token (`skilllens_access_token`) and refresh token (`skilllens_refresh_token`) in `localStorage`. On a `401` from a protected request, the API client calls `/api/auth/refresh` once, saves the new token pair, and retries the request. If refresh fails, both tokens are cleared and the app returns to sign-in.
- The frontend calls `/api/auth/logout` on sign-out, then clears both local tokens.

---

## 3. Tests, Evaluation, and Data Validation

Run all checks from the **project root**:

```bash
# 61 tests: normalization, verification, clustering, hybrid ranking, simulator,
# question calibration, trends, gap math, auth/RBAC, audit logs, API, imports
backend/.venv/Scripts/python.exe -m pytest

# Dataset consistency check (stdlib only; validates curated + Kaggle CSVs and benchmark IDs)
backend/.venv/Scripts/python.exe data/validate_datasets.py

# Evaluation CLI against the bundled CSV/JSON data (includes mapped Kaggle catalog)
cd backend
.venv/Scripts/python.exe -m app.ml.evaluator
```

macOS/Linux: replace `backend/.venv/Scripts/python.exe` with `backend/.venv/bin/python` (or use an activated virtualenv).

### Current benchmark results (benchmark 1.1, 11 cases)

| Model | Precision@3 | Precision@5 | Recall@5 | NDCG@5 | MRR |
|---|---|---|---|---|---|
| **Hybrid (Content + Peer)** | **0.9091** | **0.8545** | **0.8727** | **0.8966** | **1.0000** |
| Content-Only | 0.8788 | 0.8909 | 0.9091 | 0.8754 | 1.0000 |
| Most-Popular baseline | — | — | — | 0.2616 | — |

The evaluator also emits Precision@K, Recall@K, NDCG@K, MRR, and a three-way comparison (`hybrid`, `content_only`, `most_popular`).

These numbers are computed at request time from the loaded database and `data/evaluation_cases.json`; nothing is hard-coded. `GET /api/evaluation/metrics` recomputes them. The CLI path uses the bundled files plus `data/kaggle_roles.csv` and `data/kaggle_courses.csv` when present (the bundled evaluation merges the same files).

---

## 4. How the ML Pipeline Works

### 4.1 Skill normalization (`app/ml/normalizer.py`)

1. Lowercase, Unicode NFKC normalize, replace `&` with `and`, strip punctuation to spaces.
2. Split raw skill tokens on `;`, `,`, `|`, and newlines. Optional level syntax: `py:4`, `Python:Advanced`, `Docker (Expert)`.
3. Exact alias lookup against `data/skill_taxonomy.json` (for example `k8s` → Kubernetes, `postgres` → PostgreSQL, `ci/cd` → CI/CD, `tf` → TensorFlow, `ml` → Machine Learning).
4. If no exact alias exists, use `rapidfuzz.fuzz.token_sort_ratio` against canonical names and aliases. A fuzzy match is accepted only when the score is **≥ 88**, the input has **≥ 4 characters**, and the best skill beats the second-best skill by **≥ 3 points**. This prevents merges such as Java ↔ JavaScript or SQL ↔ MySQL.
5. Unrecognized tokens are returned in `unmatched_skills`; they are never silently merged.
6. Each canonical skill gets a category and a proficiency in `0–5`, normalized to `0.0–1.0` (`score / 5`). Default proficiency is `3.0` when no level is supplied. Duplicate mentions keep the highest proficiency.

### 4.2 Resume parsing (`app/ml/resume_parser.py`)

- **Inputs:** `POST /api/resume/parse` accepts multipart `file` (`.pdf`, `.docx`, `.txt`) and/or `text`. Maximum file size is 5 MB; maximum text length is 200,000 characters.
- **Text extraction:** `pypdf` for text-based PDFs (password-protected or scanned PDFs return an actionable error), `python-docx` for DOCX paragraphs and tables, and direct UTF-8 decoding for TXT. Missing optional libraries return a clear message instead of crashing.
- **Skill detection:** canonical skill names and aliases are matched with word-boundary regexes against the resume text. Short ambiguous aliases such as `py` are skipped in free-form prose to avoid false positives, but are accepted on explicit `Skills:` / `Technical Skills:` lines (including lists such as `Skills: py, postgres, Docker, k8s, ci/cd, FastAPI`).
- **Experience estimate:** explicit phrases such as `5+ years of experience` are preferred; otherwise year ranges in experience sections (`Jan 2020 - Present`, `2018 - 2021`) are summed and capped.
- **Education:** degree patterns such as `B.Tech`, `B.Sc`, `Master's`, `MBA`, `PhD` are extracted with a short snippet.
- **Proficiency heuristics:** strong cues (`expert`, `led`, `architected`) set level 4, weak cues (`familiar`, `coursework`, `learning`) set level 2, otherwise level 3 adjusted by total years (3.5 for 6+ years, 2.5 under 1.5 years), rounded to 0.5 steps.
- **Warnings:** missing skills, missing years, or missing education are returned as short warnings so the user can fix them in the UI.

### 4.3 Role questions, calibration, and pacing (`app/ml/questionnaire.py`)

- `data/role_questionnaires.json` stores **5 concise questions per role** (mapped to canonical skill IDs via each option's evidence value `0–1`) and **4 weekly study-hour choices**: under 2 h, 2–4 h, 5–7 h, 8+ h. Custom or Kaggle roles without hand-authored questions get a generic fallback set.
- Answers are saved in `questionnaire_responses` (unique per employee + role) through `POST /api/roles/questionnaire` or as part of gap computation.
- **Evidence per skill:** average evidence value of all answered questions that map to that skill.
- **Effective skill proficiency:**
  - No mapped answers for a skill: unchanged resume claim.
  - Evidence `0` (for example "no hands-on experience"): resume claim × `0.70`.
  - Evidence between `0` and `2/3`: `claim × (0.70 + 0.45 × evidence)`, recovering to ×`1.0` at `2/3`.
  - Evidence above `2/3` (for example shipped/owned in production): up to **+0.5 level**, capped at `5.0`.
  - Missing skill with positive evidence: partial credit `effective = 0.75 + 1.5 × evidence` (keeps a gap but reduces it).
- Calibration outputs include `applied`, `answered_count`, `practice_index`, per-skill `skill_evidence`, `theory_discounts` (negative deltas), `partial_credit`, and `answers_source`.
- **Pacing:** weekly hours map to `light` (<2 h), `steady` (2–4 h), `focused` (5–7 h), or `intensive` (8+ h). Each gap gets estimated hours, a learning phase, estimated weeks, and a cumulative week on the ordered `learning_path`.

### 4.4 Trend layer and role-calibrated gap engine (`app/ml/trends.py`, `app/ml/gap_engine.py`)

- `data/role_trends.json` stores role outlook, market growth, and skill metadata. Each skill gets:
  - **Demand tier:** `core` → `Core Requirement`, `rising` → `Rising / High-Demand`, `nice` → `Nice-to-Have`
  - **Trend momentum:** `high_growth` → `High Growth`, `steady` → `Steady`, `foundational` → `Foundational`
  - Market demand percentage, trend note, and a curated priority boost.
- Roles without hand-authored metadata (for example Kaggle roles) derive tiers from role requirement weights: weight ≥ 4 → core, other required → rising, preferred → nice; skill momentum comes from taxonomy defaults.
- **High-priority trend gaps:** gaps that are `core` with `high_growth` momentum, or any `rising` skill gap. `trending_gap_count` is their count.
- For each required role skill *j* with weight *w_j*, target *t_j*, and effective calibrated proficiency *p_j* (0 if absent):
  - **Matched:** `p_j >= t_j`
  - **Missing gap:** absent, current = 0
  - **Proficiency gap:** present but below target
  - **Readiness %** = `100 × Σ w_j · min(p_j / t_j, 1) / Σ w_j`
  - **Gap score** = `100 − readiness`
  - **Gap urgency** = `priority_score × trend_multiplier × evidence_multiplier`, where `priority_score = weight × gap_levels × (1 + trend_priority_boost)`; verified gaps get a small urgency reduction. Gaps and the learning path are ordered by urgency, not weight alone.
- **Profile similarity** = TF-IDF (`ngram_range=(1,2)`, English stop words, sublinear TF) cosine similarity between the employee's skill/role/qualification text and the target role text, clamped to `[0, 1]`.
- Backward compatibility: with no answers or weekly hours, calibration is not applied and the original readiness baseline is unchanged (for example Aarav vs Backend Developer remains `75.86%`).

### 4.5 Hybrid course recommender, prerequisites, and feedback (`app/ml/recommender.py`)

1. Courses covering **zero gap skills** are filtered out. Courses covering already-mastered skills are not ranked on those skills.
2. TF-IDF vectors are fit on course text (title, provider, level, target skills, categories, tags, syllabus keywords, description); the query is gap skills (repeated by weight) plus target role context.
3. **Gap overlap** = `0.65 × (covered gap weight / total gap weight) + 0.35 × (covered gap count / total gap count)`.
4. **Trend priority** = average normalized trend priority of covered gap skills (for example rising + high growth = `1.0`).
5. **Level alignment** = `1 − min(|course_level − learner_level| / 2, 1)`; **time fit** compares course duration with the learner's weekly study hours (default 3 h/week). **Difficulty + time fit** = `0.65 × level_alignment + 0.35 × time_fit`.
6. **Domain-conflict penalty:** courses whose primary stack conflicts with the target role's core domain are multiplied by `0.72`, preventing off-stack courses from drifting to the top.
7. **Hybrid match score (0–100)** = `100 × (0.45 × gap_overlap + 0.18 × cosine + 0.12 × trend_priority + 0.08 × difficulty_time_fit + 0.17 × collaborative_score)`.
8. **Collaborative filtering:** user-based cosine similarity over enrollments/completions/ratings with peers; requires the target user to have at least 2 interactions, peer similarity > 0.05, and at least 2 interactions for a course. Cold-start users still get the content-only formula from earlier versions, labelled `Content-Based (Cold-Start Fallback)`; hybrid results are labelled `Hybrid (Content + Peer)`.
9. Every card includes an `explanation` (for example `Suggested because Backend Engineer needs Kubernetes (w4) and 84% of peers …`), component scores, peer rating/count, addressed gap details, and `match_reason`.
10. **Prerequisite pacing:** the learning path is topologically ordered from `prerequisite_skill_ids` and mapped to courses in `paced_course_plan` with week ranges and milestones that fit `weekly_study_hours`.
11. **Feedback loop:** `POST /api/courses/{course_id}/feedback` saves `enrolled`/`completed`, `rating` (1–5), and optional `skill_boost`; boosts update the employee profile and future recommendations re-rank immediately.

### 4.6 Evaluation (`app/ml/evaluator.py`)

- `Precision@K = hits in top K / K`
- `Recall@K = hits in top K / min(K, |relevant|)`
- `NDCG@K` uses graded relevance from the evaluation case labels.
- `MRR = mean(1 / rank of first relevant course)`, `0` if none
- Macro averages across the 11 curated employee-role cases in `data/evaluation_cases.json` (benchmark version `1.1`) for **Hybrid**, **Content-Only**, and **Most-Popular** rankers.

### 4.7 Multi-source skill verification (`app/ml/proficiency.py`)

- Self rating + role check-in calibration form the base proficiency. A manager endorsement shifts 30% toward the manager rating (`0.7 × base + 0.3 × manager`); a quiz score shifts 25% toward the quiz level (`0.75 × base + 0.25 × quiz`), with score 0–100 mapped to `1 + 4 × score/100`.
- Missing base skills use manager/quiz evidence (50/50 if both exist, otherwise the single source). Badges: `Self + Check-in`, `Manager Verified`, `Quiz Verified`. Verified proficiency feeds back into gap scoring and readiness.
- `GET /api/skills/{skill_id}/quiz` returns a 4-question deterministic skill check; `POST /api/skills/{skill_id}/quiz/submit` grades it, stores the assessment score and updated verification, and writes an audit entry.

### 4.8 K-Means learner segmentation (`app/ml/clustering.py`)

- K-Means **does not** compute gaps; it only segments employees into readable archetypes.
- Features: domain proficiency averages, verified skill count, years of experience, and current role readiness (standardized with `StandardScaler`).
- Diagnostics: elbow inertia and silhouette score for `k ∈ [2, 6]`; labels are generated from each centroid's strongest vs. weakest domains (for example `Backend-Heavy, Growing Breadth`).
- `GET /api/ml/clusters` returns cluster labels, centroid profiles, assignments, silhouette score, elbow curve, and explanation.

### 4.9 Career path simulator (`app/ml/career_simulator.py`)

- `POST /api/simulator/career-path` compares the employee's profile against all roles (readiness %, missing core skills, estimated upskilling hours/weeks, target cluster shift).
- Optional `course_ids` simulate course completion by boosting covered skills to a passing threshold and return projected readiness and cluster movement.

### 4.10 Governance, RBAC, and audit logging

- Manager access is limited to direct reports in the manager's department through `/api/manager/*`; HR endpoints (`/api/hr/*`, `/api/admin/*`) require `hr_manager`.
- Sensitive views and updates (team analytics, endorsements, build-vs-hire, evaluation metrics, clusters, simulator, quiz verification, course feedback, audit-log access) write to `audit_logs` with actor, action, resource, details, and timestamp.
- Skill data is scoped for L&D upskilling; HR's audit tab shows the log and the provenance notice.

---

## 5. API Reference

Base URL: `http://127.0.0.1:8000/api`. Protected routes need `Authorization: Bearer <access_token>`.

| Method | Path | Access | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Service status |
| `POST` | `/auth/register` | Public | Create **employee** account only (`role != "employee"` → `403`); returns access + refresh tokens |
| `POST` | `/auth/login` | Public | Login; returns access + refresh tokens |
| `POST` | `/auth/refresh` | Public (valid refresh token) | Issue a new token pair |
| `GET` | `/auth/me` | Authenticated | Current user and linked employee code |
| `POST` | `/auth/logout` | Authenticated | Client discards its tokens |
| `GET` | `/employees` | HR: all; employee: own only | List accessible employee profiles |
| `GET` | `/employees/{id}` | HR or owner | Profile with normalized skills and unmatched tokens |
| `POST` | `/employees` | HR | Create employee profile |
| `PUT` | `/employees/{id}` | HR or owner | Update profile, skills, experience, target role |
| `GET` | `/roles` · `/roles/{id}` | Authenticated | List / read job roles |
| `POST` | `/roles` | HR | Create role (`required_skills`: `[{skill, weight, target_proficiency}]`) |
| `PUT` | `/roles/{id}` | HR | Update role |
| `GET` | `/roles/{role_id}/questionnaire?employee_id=` | Authenticated | Role-specific questions, weekly-hour options, saved answers (employee: own only) |
| `POST` | `/roles/questionnaire` | HR or owner | Save/update answers + weekly study hours for an employee + role |
| `GET` | `/courses` · `/courses/{id}` | Authenticated | List / read courses |
| `POST` | `/courses` | HR | Create course |
| `PUT` | `/courses/{id}` | HR | Update course |
| `GET` | `/skills/taxonomy` | Authenticated | Canonical skill list + categories for the skill picker |
| `POST` | `/skills/normalize` | Authenticated | Raw-skill → canonical preview |
| `POST` | `/resume/parse` | Authenticated | Parse multipart resume `file` (`.pdf`/`.docx`/`.txt`) and/or pasted `text`; returns skills, years, qualifications, warnings |
| `POST` | `/job-match/recommend` | HR / manager team / owner | Rank job roles that fit the employee's profile, details, and optional resume (`file` or `text`), with fit score, reasons, matched skills, and gaps |
| `GET` | `/trends/roles/{role_id}?employee_id=` | Authenticated | Role demand tiers, trend momentum, high-priority trend gaps; optional employee gap annotation |
| `POST` | `/gap-analysis/compute` | HR or owner | Calibrated, trend-aware readiness, gaps, trends, learning path, recommendations; accepts ad hoc `answers` + `weekly_study_hours` |
| `POST` | `/datasets/import` | HR | Multipart CSV/JSON import with validation |
| `GET` | `/evaluation/metrics` | HR | Benchmark metrics + Hybrid/Content-Only/Most-Popular comparison |
| `GET` | `/skills/verifications?employee_id=` | HR / manager team / owner | Skill verification records and badges |
| `POST` | `/skills/verifications` | HR / manager team / owner | Upsert self, manager, or assessment verification |
| `GET` | `/skills/{skill_id}/quiz` | Authenticated | Quick skill-check quiz (4 questions) |
| `POST` | `/skills/{skill_id}/quiz/submit` | HR / manager team / owner | Grade quiz, store score, update verification + audit |
| `GET` | `/ml/clusters` | Authenticated | K-Means assignments, labels, centroids, silhouette, elbow |
| `POST` | `/simulator/career-path` | HR / manager team / owner | Compare roles and simulate course impact |
| `GET` | `/courses/interactions?employee_id=` | HR / manager team / owner | Course enrollments, completions, ratings |
| `POST` | `/courses/{course_id}/feedback` | HR / manager team / owner | Save progress/rating/skill boost; re-ranks recommendations |
| `GET` | `/manager/team-analytics?department=` | Manager, HR | Team heatmap matrix + SPOF alerts |
| `PUT` | `/manager/employees/{id}/skills/{skill_id}` | Manager, HR | Endorse/adjust a direct report's skill rating |
| `GET` | `/hr/build-vs-hire?role_id=&threshold_pct=` | HR | Ranked internal candidates vs external-hire recommendation |
| `GET` | `/admin/audit-logs?limit=` | HR | Governance audit log (view is audited) |

`POST /api/gap-analysis/compute` payload fields: `employee_id` (required), `target_role_id` (optional; defaults to the employee's saved target role), `top_k` (default 5, max 20), `persist` (default true), `answers` (optional map of question ID → option ID), `weekly_study_hours` (optional number). If `answers` is omitted, saved questionnaire answers for that employee + role are used. When `persist=true`, submitted answers are validated and stored, and the analysis is saved.

### Example requests

```bash
# Login and keep the access token
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"hr.manager@example.com","password":"HRManager@123"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# List employees
curl -s http://127.0.0.1:8000/api/employees -H "Authorization: Bearer $TOKEN"

# Role questionnaire (role_id=1 is Backend Engineer; employee_id=1 is Aarav Sharma)
curl -s "http://127.0.0.1:8000/api/roles/1/questionnaire?employee_id=1" \
  -H "Authorization: Bearer $TOKEN"

# Save answers + weekly study hours
curl -s -X POST http://127.0.0.1:8000/api/roles/questionnaire \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"employee_id":1,"role_id":1,"answers":{"be_api":"none","be_python":"course","be_db":"shipped","be_containers":"none","be_scale":"none"},"weekly_study_hours":1}'

# Parse resume text
curl -s -X POST http://127.0.0.1:8000/api/resume/parse \
  -H "Authorization: Bearer $TOKEN" \
  --data-urlencode "text=Senior Backend Developer. Skills: py, postgres, Docker, k8s, ci/cd, FastAPI. 5 years of experience. B.Tech in Computer Science."

# Role trends with gaps for employee 1
curl -s "http://127.0.0.1:8000/api/trends/roles/1?employee_id=1" \
  -H "Authorization: Bearer $TOKEN"

# Compute gap analysis with ad hoc answers
curl -s -X POST http://127.0.0.1:8000/api/gap-analysis/compute \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"employee_id":1,"target_role_id":1,"top_k":12,"persist":false,"answers":{"be_api":"none","be_python":"course","be_db":"shipped","be_containers":"none","be_scale":"none"},"weekly_study_hours":1}'

# Import a CSV, then fetch evaluation metrics
curl -s -X POST http://127.0.0.1:8000/api/datasets/import \
  -H "Authorization: Bearer $TOKEN" \
  -F "dataset_type=employees" -F "upsert=true" \
  -F "file=@../data/employees.csv"
curl -s http://127.0.0.1:8000/api/evaluation/metrics -H "Authorization: Bearer $TOKEN"
```

Authentication errors return `401`; role/ownership violations return `403`; validation/import errors return `422` with field-level details. Invalid or unknown question answers return `422`.

---

## 6. Dataset Formats and Import Rules

Bundled files live in `data/`. Run `backend/.venv/Scripts/python.exe data/validate_datasets.py` after editing them, or import records through the HR **Catalog → Import** screen / `POST /api/datasets/import`.

### `skill_taxonomy.json`

```json
{
  "categories": ["Programming", "Backend & APIs", "..."],
  "skills": [
    {"id": "kubernetes", "name": "Kubernetes", "category": "Cloud & DevOps", "aliases": ["k8s", "kube", "kuberneties"]}
  ]
}
```

70 canonical skills are covered by at least one course. Canonical display names include `REST APIs`, `CI/CD`, `HTML/CSS`, `Node.js`, and `OAuth 2.0`.

### `role_trends.json`

Hand-authored role outlook plus skill metadata:

```json
{
  "version": "1.0",
  "defaults": { "momentum": { "python": "high_growth", "sql": "foundational" } },
  "roles": {
    "ROLE-BE": {
      "outlook": "API and platform roles stay steady; cloud-native and FastAPI skills are growing.",
      "market_growth_pct": 8.4,
      "skills": {
        "python": {"tier": "core", "momentum": "high_growth", "demand_pct": 92, "note": "..."},
        "fastapi": {"tier": "rising", "momentum": "high_growth", "demand_pct": 78, "note": "..."}
      }
    }
  }
}
```

Valid tiers: `core`, `rising`, `nice`. Valid momentum values: `high_growth`, `steady`, `foundational`. Custom/Kaggle roles without an entry fall back to rule-based tiers derived from role requirement weights and taxonomy momentum defaults.

### `role_questionnaires.json`

Each role has 5 questions (max 6 supported) and shares 4 weekly-hour options:

```json
{
  "weekly_hours_options": [
    {"id": "light", "label": "Under 2 h / week", "hours": 1},
    {"id": "steady", "label": "2–4 h / week", "hours": 3},
    {"id": "focused", "label": "5–7 h / week", "hours": 6},
    {"id": "intensive", "label": "8+ h / week", "hours": 10}
  ],
  "roles": {
    "ROLE-BE": {
      "questions": [
        {
          "id": "be_api",
          "prompt": "Shipped REST APIs in production",
          "skill_names": ["REST APIs", "FastAPI", "Microservices"],
          "options": [
            {"id": "none", "label": "No hands-on yet", "value": 0.0},
            {"id": "course", "label": "Course or toy project", "value": 0.33},
            {"id": "shipped", "label": "Shipped to production", "value": 0.67},
            {"id": "owned", "label": "Owned and scaled", "value": 1.0}
          ]
        }
      ]
    }
  }
}
```

### `job_roles.csv` and `kaggle_roles.csv`

Required columns: `role_id, title, department, seniority_level, required_skills, preferred_skills, summary`.

- `seniority_level`: `Junior`, `Mid-Level`, `Senior`, or `Lead`
- `required_skills`: `Skill:weight:target; ...` — weight is an integer `1–5`, target proficiency is `1–5`
- `preferred_skills`: `Skill; Skill`

### `employees.csv`

Required columns: `employee_id, name, email, current_role, department, years_experience, qualifications, raw_skills, target_role`.

- `raw_skills`: `skill:level; skill; skill:level` where level is `1–5` or `Beginner/Intermediate/Advanced/Expert`
- `target_role`: role code from `job_roles.csv` (optional)
- Aliases and typos are intentionally included in the seed file (`py`, `k8s`, `postgres`, `postgress`, `terrafrom`, `kuberneties`, `js`, `ts`, `tf`, `ml`, `ci/cd`, `rest api`).

### `courses.csv` and `kaggle_courses.csv`

Required columns: `course_id, title, provider, level, duration_hours, target_skills, skill_tags, syllabus_keywords, description, rating` (optional `url`).

- `level`: `Beginner`, `Intermediate`, or `Advanced`
- `target_skills`: canonical or alias skill names separated by `;` (used for gap coverage)
- JSON imports accept either a list of objects or `{"items": [ ... ]}`.

### Import behavior

- Only HR (`hr_manager`) can import.
- File types: `.csv` or `.json`, UTF-8, up to 2 MB.
- Missing required CSV headers → `422` with `missing_columns`.
- Row-level errors are collected (first 100 returned) with row number, field, and message.
- `upsert=true` updates existing records by unique key (`email` for employees, role code, course code); `upsert=false` skips duplicates and counts them.
- If every row fails, the transaction is rolled back and the API returns `422` with the error list.
- Import batches are logged in `import_logs`.

---

## 7. Kaggle Datasets Mapping

Two recommended Kaggle datasets are now mapped into the app and included in seeding + evaluation.

| Source | Kaggle dataset | Source file(s) | Mapped output |
|---|---|---|---|
| Job roles and skills | [Jobnity IT Job Roles Skills Taxonomy Clean Resumes](https://www.kaggle.com/datasets/simplynidhi/jobnity-it-job-roles-skills-taxonomy-clean-resumes) | Job roles/skills taxonomy | `data/kaggle_roles.csv` — 7 roles: `KG-R005` Python Developer, `KG-R006` Java Developer, `KG-R028` Data Scientist, `KG-R029` Data Engineer, `KG-R031` AI Engineer, `KG-R032` NLP Engineer, `KG-R034` MLOps Engineer |
| Course catalog | [Multi-Platform Online Courses Dataset](https://www.kaggle.com/datasets/everydaycodings/multi-platform-online-courses-dataset) | `Udemy.csv`, `Coursera.csv` | `data/kaggle_courses.csv` — 64 mapped courses (`KG-UD-####`, `KG-CR-####`) covering 50 canonical skills |

### Reproduce the mapping

```bash
# From the project root. Downloads the two Kaggle zips if not cached, maps them,
# and writes kaggle_roles.csv, kaggle_courses.csv, and kaggle_mapping_report.json.
backend/.venv/Scripts/python.exe data/map_kaggle_datasets.py

# Optional: use already-extracted folders
backend/.venv/Scripts/python.exe data/map_kaggle_datasets.py \
  --jobnity-dir /path/to/jobnity --courses-dir /path/to/courses
```

Provenance, source URLs, selected source roles, mapped skill lists, and row counts are recorded in `data/kaggle_mapping_report.json`.

### Runtime behavior

- On startup, `seed_data.py` appends missing `kaggle_roles.csv` roles and `kaggle_courses.csv` courses to the database without overwriting existing curated records.
- Role skill weights are heuristically assigned in the `1–5` app format from the source skill order/importance; course levels, durations, ratings, and skills are normalized into canonical taxonomy names. Rows with no mappable canonical skills are skipped and reported in `kaggle_mapping_report.json`.
- Mapped roles without hand-authored trend metadata or questions automatically receive rule-based demand tiers and generic role questions.
- `evaluator.py` merges the Kaggle CSVs into the bundled evaluation catalog. `data/evaluation_cases.json` (benchmark `1.1`) includes relevant mapped Kaggle courses, producing the v1.1 metrics in Section 3.
- `data/validate_datasets.py` validates both curated and Kaggle CSVs, checks duplicate IDs across files, taxonomy coverage, role skill formats, and that every benchmark relevant course exists.

---

## 8. Frontend Views

| View | Access | Contents |
|---|---|---|
| Sign in / Create account | Public | Card layout, tabbed login/register, three quick-fill demo buttons (Employee, Manager, HR Manager), employee-only sign-up note, dismissible errors |
| Dashboard | Employee | **Job fit** panel with best-fit role, fit score, reasons, matched/missing skills, and other ranked role options (click to switch target role); KPI strip, K-Means archetype badge, target-role selector, live role check-in questions, readiness gauge + gap bars, trend panel, prerequisite-ordered learning path with paced course milestones, **Career Path Simulator** (what-if courses and role comparison), skills with verification badges and **Quiz** triggers, live-filterable explainable course cards with Enrolled/Completed/rating/skill-boost feedback |
| My profile | Employee | **Job fit** panel based on saved profile and any uploaded/pasted resume; two-column flow: profile basics + resume upload/paste with **Extract skills** (refreshes job fit with resume evidence); editable skill chips with 1–5 proficiency selectors and canonical skill search; role-specific readiness questions + weekly study hours; **Save Profile & Analyze** saves both and opens the dashboard |
| Team | Manager | Team skill coverage heatmap with verified proficiency cells, SPOF alerts in warm amber/terracotta, click-to-endorse skill rating form (1–5) with audit logging |
| HR insights | HR Manager | **Build vs Hire** analyzer (role selector, readiness threshold slider, ranked internal candidates + hiring recommendation), **Model & segmentation** panel (Hybrid vs Content-Only vs Most-Popular benchmark table and chart, K-Means silhouette/elbow/cluster cards, provenance notice), **Governance & audit** log |
| Catalog & datasets | HR | Job roles (view/add), Courses (view/add table), Import (CSV/JSON validation report), Evaluation (P@K, R@K, MRR + per-case table) |

### Live updates

- On the Dashboard, changing a role answer or weekly hours calls `POST /api/gap-analysis/compute` with `persist=true` and the current answers, then refreshes KPIs, charts, trends, learning path, and course matches without clearing the page.
- Switching target role loads that role's saved answers (if any) and recomputes; HR can switch employees.
- Updating skills on My profile and pressing **Save Profile & Analyze** saves the profile + canonical skill levels and answers, then navigates to Dashboard, which recomputes on mount.
- Course cards show Title (linked when a URL exists), Provider, Level, Duration, rating, Match Score %, Trend Match badge (when the course closes core/rising high-growth skills), and Closes Gaps tags for specific missing/weak skills.

Design rules: light-only canvas `#faf8f5`, white cards, hairline `#e7e2da` borders, emerald `#0f766e` primary, terracotta `#c2410c` secondary, amber `#d97706` highlights, charcoal `#1c1917` text. No dark surfaces, no default blue/indigo palette.

---

## 9. Configuration and Production Notes

`backend/.env` (see `.env.example`):

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./skillgap.db` (absolute path under `backend/`) | For MySQL install a driver (for example `pymysql`) and use `mysql+pymysql://user:pass@host/db` |
| `JWT_SECRET` | Dev-only fallback | **Change for any real deployment** |
| `JWT_ALGORITHM` | `HS256` | |
| `ACCESS_TOKEN_MINUTES` | `60` | |
| `REFRESH_TOKEN_DAYS` | `7` | |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated |

Security and scope notes:

- Passwords are bcrypt-hashed via `pwdlib`; access tokens are short-lived JWTs and refresh tokens use a separate token type.
- **Public registration cannot create HR accounts.** `/api/auth/register` rejects any role other than `employee` with `403`; the frontend register form has no role selector. HR accounts must be seeded or created directly by an administrator.
- The frontend stores access and refresh tokens in `localStorage` and uses `/api/auth/refresh` once on a `401`, retrying the original request. For higher-security deployments, switch to HTTP-only cookies with CSRF protection and add refresh-token rotation/revocation.
- Ownership checks prevent employees from reading or updating other employees' records, reading others' questionnaire answers, saving answers for others, or computing gap analyses for others.
- Registration with an HR-provisioned employee email links that unassigned profile. Email ownership is not verified in this demo; add email verification or SSO before production.
- Resumes are parsed in memory; uploaded files are not persisted by the API. The extracted skills, years, and qualifications are returned to the client for review before saving.
- Skill taxonomy is loaded at process start. After editing `data/skill_taxonomy.json`, `data/role_trends.json`, or `data/role_questionnaires.json`, restart the backend.
- There are no delete endpoints for roles or courses; add them with reference checks if needed.

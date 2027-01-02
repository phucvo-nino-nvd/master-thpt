<div align="center">
  <img src="frontend/public/favicon.svg" width="88" height="88" alt="masterTHPT">
  <h1>MASTER THPT</h1>
</div>

<p align="center">
  <b>A multi-agent maths tutor for Vietnamese high school.</b> Seven roles — five of them LLM-driven,
  the rest a search crawler and an OCR parser — crawl for exam papers, turn them into questions, grade
  what the student submits, re-check the grading no answer key can settle, diagnose what went wrong,
  and restock practice for whatever the learner is weakest at — on a 701-concept knowledge graph.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.12+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/api-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/web-Next.js%2014-000000?style=flat-square&logo=next.js&logoColor=white" alt="Next.js 14">
  <img src="https://img.shields.io/badge/auth-Clerk-6C47FF?style=flat-square&logo=clerk&logoColor=white" alt="Clerk">
  <img src="https://img.shields.io/badge/llm-OpenRouter-6467F2?style=flat-square" alt="OpenRouter">
  <img src="https://img.shields.io/badge/traces-LangSmith-1C3C3C?style=flat-square&logo=langchain&logoColor=white" alt="LangSmith">
</p>

## Preview

https://github.com/user-attachments/assets/2606fdbd-995f-4990-b83e-8f04e6b545c5

## Overview and Core Value Proposition

MASTER THPT helps students preparing for Vietnam's national maths exam decide what to practise next.
After each exam, the Learner updates mastery and picks the weakest concept among the questions the
student got wrong. Practice preparation starts as soon as results are available. Students can later
explain a mistake by voice to help the Learner identify another concept worth practising.

On top of that loop sits a daily habit: a placement test that seeds a grade 12 learning path, a
stage map of stations to clear, a spaced-repetition review set every day, streaks and XP.

The system runs two Python pipelines behind a Next.js front end. The backend grades questions
in parallel and checks practice stock in the background after saving the results.

## Key Features

- **Answer key before any model call.** An answer that matches the reference key is marked by
  `match_answer` alone — no teacher call, no verifier call, no cost.
- **Selective verification.** The Verifier rechecks flagged evaluations and can use SymPy to
  test algebraic equivalence or check a calculation in a student's explanation.
- **Error diagnosis.** Every wrong answer is classified by the learner (wrong formula, missed
  condition, algebra slip, misread question, …) with a confidence score; recurring errors surface in
  the daily review as the reason a question was picked.
- **Placement test and learning path.** A short placement test (playable as a guest, before
  signing up) places the learner on a grade 12 stage map built from the textbook chapters. Each
  station uses `quest.station_pass_rate` as its pass threshold. Obstacles and skip tests guard the jumps.
- **Spaced repetition.** Daily reviews are scheduled with FSRS and capped by `practice.review_daily_limit`.
  Cards are not stored: they are replayed from the answer history on every request.
- **Practice that restocks itself.** The system checks how many questions the student still has
  available for the selected concept. It searches for more papers only when the bank falls short.
- **Approval gate for ingest.** In manual mode crawled URLs queue up in the exam bank and wait for a
  human to approve them before anything is parsed.
- **Hints while working, solutions after grading.** Staged hints are streamed during an attempt; the
  full worked solution unlocks only once the answer has been marked.
- **Free and Pro plans.** Accounts and billing go through Clerk. Pro unlocks the per-question tutor
  chat and on-demand practice for any topic.

## Screens

| Route | Screen |
| --- | --- |
| `/onboarding` | Landing, guest placement test, sign-up prompt. |
| `/today` | Daily goal, streak, the review set due today and the focus concept. |
| `/learning_path` | Grade 12 stage map: stations, obstacles, chests, placement reset. |
| `/documents` | Exam bank, filterable by grade and attempt status; crawl queue approval. |
| `/practice` | The day's spaced-repetition review. |
| `/exams/[id]` | Sitting an exam or practice set, with hints and the tutor chat. |
| `/history`, `/history/[id]` | Attempt timeline; one graded attempt with per-option marking and solutions. |
| `/classes` | Students join by code or link, open assigned worksheets, and leave classes. |
| `/teacher` | Teachers select a class to manage its roster and assign a shared exam or their own worksheet. |
| `/profile` | Profile, study settings, plan, learning-path reset. |

## How one attempt travels through the system

![Exam grading, optional voice review and practice selection based on mastery](assets/workflow.png)

The figure is generated from [`assets/workflow.html`](assets/workflow.html) — open it in a browser
for the vector version.

**Grading.** The Teacher first tries `match_answer()`. A match needs no model call. Otherwise
the Teacher grades the answer and the Verifier rechecks only flagged evaluations. Both paths
send final evaluations to the Learner and count towards the score. For guest placement tests,
`grade_by_key()` skips the models entirely when every item has a key.

**Practice selection.** For a signed-in student's exam, the Learner diagnoses incorrect answers
and updates mastery for every tagged question. It picks the weakest concept among the questions
the student missed. The backend saves the attempt to `history.db` and returns the score before
checking practice stock. A perfect exam triggers no restock.

**Optional voice review.** In History, the student can record why they missed a question,
edit the transcript and send it to the Learner. If a calculation needs checking, the Learner
asks the Verifier and uses the result to refine its diagnosis. A confident diagnosis can add
another concept, including a prerequisite. The score and mastery stay unchanged.

**Restocking and ingest.** Both paths use `stock_practice()`, which skips concepts already
processed for that attempt. It compares the number of unsolved questions with `PRACTICE_MIN_QUESTIONS`.
If there are too few, the Crawler searches across years. If there are enough overall but too
few from the previous year, it searches that year only. Otherwise the existing stock is sufficient.

The Parser extracts questions from new papers, after approval in manual mode. If a search
without a year filter finds no papers, the Author writes the missing questions. The item bank
filters duplicates by fingerprint and the Tagger maps only new questions to the knowledge graph.

## Roles

| Role | Code | Decided by | What it does |
| --- | --- | --- | --- |
| **Teacher** | `backend/roles/teacher` | LLM | Checks the answer key first, grades answers and provides hints, solutions and chat replies with optional audio. |
| **Verifier** | `backend/roles/verifier` | LLM | Rechecks flagged answers and verifies calculations in transcripts when needed. |
| **Learner** | `backend/roles/learner` | LLM | Diagnoses mistakes from answers and optional transcripts, tracks mastery and selects practice topics. |
| **Author** | `backend/roles/author` | LLM | Writes questions when a search without a year filter finds no papers, or on a Pro topic request. |
| **Tagger** | `backend/roles/tagger` | LLM | Maps each new item to its knowledge nodes. |
| **Crawler** | `backend/roles/crawler` | Web search | Finds exam papers by topic and skips known URLs. |
| **Parser** | `backend/roles/parser` | OCR | Extracts questions from exam papers and teacher uploads. |

Choose each role's model under `models` in [`backend/config.yaml`](backend/config.yaml).
`grading.max_workers` limits the number of questions graded in parallel.

## Data stores

| Store | Kind | Contents |
| --- | --- | --- |
| `artifacts/history/history.db` | SQLite (WAL) | `account_profile` (profile and settings), `history` (attempts), `history_question` (answers, scores and grading feedback), `chat_feedback` (rated tutor replies), `history_stock` (concepts processed per attempt) and `crawl_queue` (URLs awaiting approval). |
| `artifacts/learner/learner.db` | SQLite (WAL) | `knowledge_state` (mastery and attempt counts per user, concept and question type), `question_knowledge` (item → concept) and `error_state` (diagnosed error counts). |
| `artifacts/item_bank.jsonl` | JSONL | The practice pool, deduplicated by fingerprint. New items are appended; cached solutions are written back under a file lock. |
| `artifacts/data/<document>/` | JSON + images | `raw.json`, `refined.json` and extracted images per source document, served at `/api/images`. |
| `artifacts/knowledge_graph/` | JSON + CSV | `knowledge_graph.json` (701 concepts, 808 edges), the per-stage build caches and the Neo4j import CSVs. |
| Clerk | Hosted | Users, sign-in, passwords and Pro subscriptions. The backend only sees the user id and plan from the JWT. |
| Browser `localStorage` | Client | A guest's placement answers until sign-up, and which streak milestones were already shown. |
| `frontend/public/guest/` | Static JSON | Pre-built placement exams for guests, written by `scripts/guest_exams.py`. |
| Neo4j Aura | Optional | Not used at runtime; `knowledge.graph.convert` only exports CSVs for importing the graph there. |

## Knowledge graph

701 concepts (250 in grade 10, 308 in grade 11, 143 in grade 12) and 808 edges: 562 `REQUIRES`,
157 `IS_A`, 76 `PART_OF`, 13 `SUBSET_OF`.

It is built offline from the textbook PDFs in `artifacts/textbooks/raw`, not at startup. Each stage
caches into `artifacts/knowledge_graph/` so a rerun only pays for what changed:

```bash
cd backend
python -m knowledge.graph.refine        # PDF -> Datalab OCR -> refined Markdown
python -m knowledge.graph.chunk         # split into lessons
python -m knowledge.graph.extract       # lesson -> concepts + local edges
python -m knowledge.graph.canonicalize  # merge duplicate concepts across books
python -m knowledge.graph.link          # global prerequisite edges, cycle resolution
python -m knowledge.graph.convert       # knowledge_graph.json + CSVs for an optional Neo4j import
python -m scripts.validate_graph
```

The app reads `knowledge_graph.json` directly for node lists, prerequisite traversal and the
learning path.

## API

Expand a group to see its routes. For request and response schemas, open `/docs` or
`/openapi.json` on the backend. See the [FastAPI router](backend/api/router.py) for the implementation.

Send a Clerk bearer token unless the route is public or uses a webhook signature.
**Pro** routes return `402` on the free plan. **Teacher** and **Student** labels indicate the required role.

<details>
<summary><strong>Account and notifications</strong></summary>

| Route | Purpose |
| --- | --- |
| `GET /api/me` | Read the profile, role, settings, plan, XP and streak. |
| `PATCH /api/me` | Update profile fields, settings or saved exams. Choose a role during onboarding. |
| `GET /api/push/key` | **Student** · Get the public key for browser push notifications. |
| `PUT /api/push/subscription` | **Student** · Register a browser’s `endpoint` for assignment reminders. |
| `DELETE /api/push/subscription` | **Student** · Send the same `endpoint` in the request body to stop reminders on that browser. |
| `GET /api/push/sw.js` | **Public** · Load the service worker that displays reminders. |
| `POST /api/clerk/webhook` | **Signed webhook** · Verify the Svix signature and clear local user data on `user.deleted`. |

</details>

<details>
<summary><strong>Classes and membership</strong></summary>

| Route | Purpose |
| --- | --- |
| `GET /api/classes` | List classes you teach or have joined, with their assigned worksheets. Only the teacher receives the roster and invite code. |
| `POST /api/classes` | **Teacher** · Create a class with `name`, `grade` and `teacher_name`. Each class gets its own six-character code. |
| `POST /api/classes/preview` | **Student** · Check a `code` and see the class and teacher before joining. |
| `POST /api/classes/join` | **Student** · Confirm membership with `code` and `student_name`. |
| `POST /api/classes/{class_id}/invite` | **Teacher** · Replace this class's code and invalidate its previous link. Members stay enrolled. |
| `DELETE /api/classes/{class_id}/members/{member_id}` | **Teacher** · Remove a member by ID. **Student** · Use `me` to leave the class. |

</details>

<details>
<summary><strong>Assignments and class dashboard</strong></summary>

| Route | Purpose |
| --- | --- |
| `POST /api/classes/{class_id}/assignments` | **Teacher** · Assign a shared paper by `document_id` or send a worksheet with `title`, `duration` and `questions`. |
| `GET /api/classes/{class_id}/assignments/{assignment_id}/results` | **Teacher** · Check each recipient’s submission status and score, along with the class average. |
| `GET /api/classes/{class_id}/dashboard` | **Teacher** · Review six weeks of scores and mastery, topic breakdowns, error groups and missing work. Set `week=YYYY-Www` to select the final week. |

Omit `member_ids` to assign to the whole class, or pass a nonempty list for a group.
An optional `deadline` must be a future ISO 8601 timestamp with a time zone. Submissions close at that time.
If the API returns `422` with `missing_tags`, fill in the missing topics and retry with one list of `tags` per question.

</details>

<details>
<summary><strong>Exam bank and OCR uploads</strong></summary>

| Route | Purpose |
| --- | --- |
| `GET /api/documents` | List exam papers and the student's completion status. |
| `GET /api/documents/{document_id}` | Load an exam, assignment or practice set. Pass `history_id` to revisit an attempt. |
| `GET /api/teacher/questions` | **Teacher** · List topics and question counts, or pass `knowledge_id` to browse shared questions for a topic. |
| `GET /api/ingest` | Read the approval mode and queued papers. |
| `POST /api/ingest/mode` | Set the `manual` query parameter to `true` or `false`. |
| `POST /api/ingest/approve` | Approve a queued `url` for background ingestion or upload a `file` to the editor (**Teacher** only). |
| `DELETE /api/ingest` | Remove a queued paper by `url`. |

**Teacher uploads.** Send a multipart `file` of up to 32 MiB and omit `url`. PDFs use `providers.ocr`
by default. Set `provider=datalab` or `provider=smartreader` for a single upload. JPEG, PNG and WebP
uploads use Datalab. Both providers return an editable draft without adding questions to the shared bank.

**Public images.** When `artifacts/data/` exists, `GET` and `HEAD` requests to
`/api/images/{document}/images/{filename}` serve JPEG, PNG and WebP images.

</details>

<details>
<summary><strong>Learning path and daily review</strong></summary>

| Route | Purpose |
| --- | --- |
| `GET /api/quest` | Read placement status and learning path progress. |
| `POST /api/quest/start` | Start the learning path. |
| `GET /api/quest/{item_id}` | Load an available placement, station, stage, obstacle or skip test. |
| `POST /api/quest/reset` | Reset placement and return the updated path. |
| `GET /api/knowledge_graph` | Read the knowledge graph with mastery and streak. |
| `GET /api/review` | Get today's FSRS review questions and focus concept. |

</details>

<details>
<summary><strong>Practice sets</strong></summary>

| Route | Purpose |
| --- | --- |
| `GET /api/practice/sets` | Find practice sets by topic using the `query` parameter. |
| `POST /api/practice/update` | **Pro** · Request a topic and generate missing questions if needed. |
| `GET /api/practice/status` | Check background progress while the system prepares practice questions. |
| `POST /api/practice/check-question` | Grade one question and save the result to the attempt. |

</details>

<details>
<summary><strong>Submissions, grading and history</strong></summary>

| Route | Purpose |
| --- | --- |
| `POST /api/exams/submit` | Submit an exam or class assignment for grading. |
| `GET /api/exams/grading-status` | Poll for grading progress, the result or an error. Pass `attempt_id` to check a specific submission. |
| `POST /api/history` | Start an attempt and receive a `history_id`. For class assignments, use `POST /api/exams/submit`. |
| `GET /api/history` | List the signed-in user's attempts. |
| `GET /api/history/{history_id}` | Read one attempt with answers and per-question evaluations. |

</details>

<details>
<summary><strong>AI tutor, voice and error diagnosis</strong></summary>

| Route | Purpose |
| --- | --- |
| `POST /api/hints` | Stream a hint for the requested level via server-sent events (SSE). |
| `POST /api/solutions` | Stream a worked solution for a graded question (SSE). |
| `POST /api/teacher/chat` | **Pro** · Stream a tutor reply (SSE). For a question-specific reply, the final event includes a `reply_id` for feedback. |
| `POST /api/teacher/feedback` | Rate a reply with `up` or `down`. Include `reasons` or `details` for `down`. Set `rating` to `null` to remove feedback. |
| `POST /api/voice/stt` | Transcribe multipart `audio` and return `transcript`. Accepts mono 16-bit PCM WAV up to 5 minutes and 10 MiB. |
| `POST /api/voice/tts` | Convert `text` of up to 5,000 characters into speech and return `audio_url`. |
| `POST /api/learner/diagnose` | Submit `history_id` and up to three confirmed transcripts for different missed questions. Returns diagnoses and the selected concept. |

</details>

## Local development

Two processes: FastAPI on port 8000 and Next.js on port 3000. The browser only ever talks to port
3000 — Next.js rewrites `/api/*` to `API_PROXY_TARGET`.

1. **Environment:**
```bash
cp .env.example .env
cp frontend/.env.example frontend/.env.local
```
Keep credentials and private connection details in the root `.env`. For each VNPT service
you use, set its token ID, token key and access token. SmartBot also needs `VNPT_SMARTBOT_BOT_ID`.
SmartVoice uses `VNPT_STT_*` and `VNPT_TTS_*`.

Edit [`backend/config.yaml`](backend/config.yaml) and restart the backend to change settings.
For Docker, rebuild with the deployment command below.

| Setting | Default | Alternative |
| --- | --- | --- |
| `providers.chat` | `openrouter` | `smartbot` uses VNPT for Teacher chat only. Grading, hints and solutions keep using `models.teacher`. |
| `providers.ocr` | `datalab` | `smartreader` uses VNPT for PDF exam papers. Image uploads, Word links and textbooks still use Datalab. |
| `langsmith.tracing` | `true` | Set to `false` to disable tracing. With a LangSmith key, traces can include student messages and answers. |

Set the Clerk keys and Pro plan ID in `frontend/.env.local`. Use `MOCK_ACCOUNT=True` to run
the UI without signing in.

2. **Backend:**
```bash
cd backend
uv venv
uv pip install -r requirements.txt
.venv/bin/python -m api.router
```

3. **Frontend:**
```bash
cd frontend
npm install
npm run dev
```

4. **Tests**

Run both commands from the repository root with `pytest` installed in `backend/.venv`.

```bash
backend/.venv/bin/python -m pytest -q backend/tests/units
npm --prefix frontend run typecheck
```

## Deployment

`backend/docker-compose.yml` runs the API behind Caddy. Set `DOMAIN` in the deployment environment
for HTTPS on a custom host. It defaults to `localhost`. The `artifacts/` volume persists across rebuilds.

```bash
cd backend
docker compose up -d --build
```

The frontend runs on the `masterthpt-web` Cloudflare Worker. The public site
[`masterthpt.pages.dev`](https://masterthpt.pages.dev) forwards requests through the
Pages service binding `APP`. The Worker serves the Next.js export and forwards
`/api/*` to the Lightsail host set in `frontend/wrangler.jsonc`.

Run these commands from the repository root with Wrangler signed in and the public
Clerk settings in `frontend/.env.local`. The Worker needs no Clerk secret.

```bash
cd frontend
npm ci
npm run build:worker
npx wrangler@4 deploy
```

Only redeploy the Pages entry point when its service binding or forwarding code changes.

```bash
cd frontend
npm run deploy:pages
```

## Tech stack

| Layer | Technology |
| --- | --- |
| **Frontend** | Next.js 14 App Router, React 18, TypeScript, Clerk, KaTeX, Rive |
| **Backend** | Python, FastAPI, Uvicorn, Pydantic, `fastapi-clerk-auth` |
| **Roles** | LLMs, symbolic maths, web search, OCR, STT, TTS, FSRS |
| **Storage** | SQLite (`history.db`, `learner.db`), JSONL item bank, JSON documents and knowledge graph, Clerk (users and billing), browser `localStorage`, Neo4j Aura (optional export) |
| **Deploy** | Cloudflare Workers, Cloudflare Pages, Lightsail, Docker, Caddy |

## Repository layout

```
.
├── backend/                                # FastAPI service, port 8000
│   ├── config.yaml                         # models, providers and tuning
│   ├── main.py                             # grade(), ingest(), stock_practice(), approve()
│   ├── api/                                # every /api route, schemas, account
│   ├── roles/
│   │   ├── teacher/                        # answer key first, then LLM; hints, solutions, chat
│   │   ├── verifier/                       # re-checks flagged evaluations with SymPy
│   │   ├── learner/                        # error diagnosis, mastery, FSRS, learning path
│   │   ├── author/                         # writes items when the crawler finds nothing
│   │   ├── tagger/                         # item -> knowledge nodes
│   │   ├── crawler/                        # Tavily search, skips known URLs
│   │   └── parser/                         # OCR, then split into items
│   ├── knowledge/
│   │   ├── bank/                           # dedupe, append, item lookup
│   │   └── graph/                          # offline graph build and prerequisite queries
│   ├── history/                            # accounts, attempts and the crawl queue
│   ├── common/                             # shared schemas, LLM and JSON helpers
│   ├── scripts/                            # graph validation, stats, guest exams
│   ├── tests/                              # pytest
│   ├── Dockerfile, docker-compose.yml, Caddyfile
│   └── requirements.txt
├── frontend/                               # Next.js 14, port 3000
│   ├── app/
│   │   ├── (common)/                       # today, learning_path, documents, practice,
│   │   │                                   # exams/[id], history, profile
│   │   ├── onboarding/                     # landing and guest placement test
│   │   └── sign-in/, sign-up/              # Clerk
│   ├── components/                         # sidebar, rail, plans, Rive, providers
│   ├── features/exams/                     # exam room, tutor chat, math rendering
│   ├── lib/                                # quest, history and processing helpers
│   ├── shared/api/                         # api client, mock account
│   ├── public/                             # favicon, Rive files, guest exams, preview.mp4
│   └── middleware.ts                       # Clerk route guard
├── artifacts/
│   ├── data/                               # raw.json, refined.json, images per document
│   ├── textbooks/                          # raw and refined Markdown
│   ├── knowledge_graph/                    # stage caches, knowledge_graph.json, neo4j CSVs
│   ├── history/                            # history.db
│   ├── learner/                            # learner.db
│   └── item_bank.jsonl                     # the practice pool
├── assets/                                 # workflow.png and workflow.html
├── .env.example                            # credentials and private connections
└── README.md
```

## License

The code in this repository is licensed under the [Apache License 2.0](LICENSE).
Exam papers, textbook extracts and other material under `artifacts/` remain with their
original owners and are excluded from this license.

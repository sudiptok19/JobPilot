# JobPilot

[![CI](https://github.com/sudiptok19/JobPilot/actions/workflows/ci.yml/badge.svg)](https://github.com/sudiptok19/JobPilot/actions/workflows/ci.yml)

**An internship-hunting copilot for students.** It pulls internship postings from public
job-board APIs, ranks them by how well they fit you, tailors your resume to each one
without inventing anything, tracks every application in a dashboard, and fills in
application forms so you only have to review and press Submit.

## The problem

Applying to internships is mostly repetitive work: checking dozens of career pages,
rewriting the same resume for each role, retyping your details into every form, and
remembering who to follow up with. AI resume tools make it faster but often worse: they
"improve" bullets by adding skills and numbers you don't have, which falls apart in the
first interview.

JobPilot automates the repetitive parts and keeps you honest: every resume line traces
back to something you actually wrote, and a human decides and submits every application.

<!-- Demo GIF (paste a JD -> tailored PDF -> autofill). Record it, save it as
     docs/demo.gif, and uncomment:
![JobPilot demo](docs/demo.gif)
-->

| Next up: best-fit jobs first | Job drawer: requirements, score, tailored PDF |
| --- | --- |
| ![Next up](docs/next-up.jpg) | ![Job drawer](docs/job-drawer.jpg) |
| **Applications board (drag to update)** | **Stats: weekly applications and funnel** |
| ![Board](docs/board.jpg) | ![Stats](docs/stats.jpg) |

*Screenshots are from demo mode: made-up jobs and the example resume.*

## Features

- **Collector**: fetches internships from Greenhouse, Lever, Ashby, SmartRecruiters and
  Workable public APIs (`data/companies.yaml`), filters by title keywords, and stores them
  in SQLite without duplicates. Jobs found anywhere else can be added by pasting the
  description.
- **Daily run**: `jobpilot daily` collects, scores and lists the eligible jobs posted in
  the last 24 hours, with a macOS notification. `jobpilot schedule install --at 08:00`
  runs it every morning (launchd); `jobpilot schedule remove` stops it.
- **Scoring**: an LLM parses each description once (cached; identical postings reuse the
  parse), then plain Python scores the fit from 0 to 100: must-have skills you have,
  nice-to-haves, role type and freshness. Graduation-year, degree and location rules flag
  roles you can't apply to, with the reason.
- **Resume tailoring**: picks and reorders the most relevant bullets from your master
  resume, may rephrase them in the job's wording, and renders a one-page, ATS-friendly
  PDF with Typst. A keyword-coverage check lists must-haves you have that the page
  doesn't show yet.
- **Dashboard** (FastAPI + React): what to apply to next, a Kanban board of applications,
  follow-ups due after 7 days of silence, stats, and one-click tailoring with a PDF preview.
- **Autofill extension** (Chrome, Manifest V3): on Greenhouse, Lever and Ashby forms it
  fills your details, attaches the tailored PDF, highlights what it filled, and lists the
  questions left for you. It never submits.
- **Demo mode**: the whole pipeline on made-up data with a fake LLM. No API key needed.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        GH[Greenhouse API]
        LV[Lever API]
        AB[Ashby API]
        SR[SmartRecruiters / Workable APIs]
        PASTE[Pasted JD]
    end
    subgraph Core["jobpilot (Python)"]
        COL[Collector<br/>httpx, async]
        DB[(SQLite<br/>SQLModel)]
        PARSE[JD parser<br/>cached]
        SCORE[Scorer<br/>+ eligibility]
        TAILOR[Tailor]
        VAL[Validator<br/>no invented claims]
        PDF[Typst renderer<br/>+ coverage check]
        LLM[llm.py<br/>Gemini]
    end
    MASTER[master_resume.yaml]
    API[FastAPI<br/>localhost:8000]
    WEB[React dashboard]
    EXT[Chrome extension]
    FORM[Application form]

    GH & LV & AB & SR --> COL --> DB
    PASTE --> API
    DB --> PARSE --> SCORE --> DB
    PARSE -.-> LLM
    MASTER --> TAILOR -.-> LLM
    TAILOR --> VAL --> PDF
    API <--> DB
    API --> TAILOR
    WEB <--> API
    EXT <--> API
    EXT -- fills, never submits --> FORM
```

Every LLM call goes through `jobpilot/llm.py` (structured JSON output validated with
Pydantic, one retry on bad JSON). Your name, email, phone and links are never sent to it.

## Tech stack

| Layer | Choice |
| --- | --- |
| CLI | Typer |
| Models and validation | Pydantic v2, SQLModel |
| Database | SQLite |
| LLM | Google Gemini (free tier) via `google-genai`, structured JSON output |
| PDF | Typst (via the `typst` Python package), checked with pypdf |
| HTTP | httpx (async, timeouts, one retry, low concurrency) |
| API | FastAPI |
| Dashboard | React, Vite, TypeScript, Tailwind CSS |
| Extension | Chrome Manifest V3 |
| Tests and CI | pytest, Node's test runner, ruff, GitHub Actions |

## Try it in 5 commands (no API key)

Needs [uv](https://docs.astral.sh/uv/) and Node.js 20 or newer.

```bash
git clone https://github.com/sudiptok19/JobPilot.git && cd JobPilot
uv sync
uv run jobpilot demo
(cd web && npm ci && npm run build)
uv run jobpilot demo --serve
```

`jobpilot demo` seeds five made-up postings, scores them (two are flagged ineligible:
one needs a PhD, one only takes 2027 graduates), and tailors the example resume to the
best one. `--serve` then opens the dashboard on that data at http://localhost:8000.

## Use it for real

```bash
cp data/master_resume.example.yaml data/master_resume.yaml   # then write your own
uv run jobpilot resume check
cp .env.example .env                                         # add a free Gemini key
uv run jobpilot collect && uv run jobpilot score
uv run jobpilot serve                                        # dashboard and API
```

- `data/companies.yaml` lists the companies to follow; `data/settings.yaml` holds your
  graduation year, locations and scoring weights.
- `uv run jobpilot daily` does collect + score and lists what's new in the last 24 hours;
  `uv run jobpilot schedule install --at 08:00` runs it every morning on macOS
  (`schedule status` shows the log, `schedule remove` undoes it).
- `uv run jobpilot jobs top` shows the best matches in the terminal (`--hours 24` for
  only new postings), and
  `uv run jobpilot tailor --jd posting.txt` tailors from the command line.
- `data/master_resume.yaml`, `.env`, the database and `output/` are gitignored.
- For dashboard development, run `npm run dev` in `web/` (port 5173; it proxies the API).

## No invented claims

The tailor may select, reorder and rephrase bullets from your master resume, and nothing
else. That's enforced in code (`jobpilot/resume/validator.py`), not just requested in the
prompt:

- Every returned bullet must carry the id of a real master bullet under its own entry.
  Unknown or misplaced ids are dropped.
- A rephrased bullet that introduces a **number** or a **tech term** its source bullet
  doesn't contain is reverted to the original text, with a warning. "Built a REST API"
  can't quietly become "Built a scalable REST API in Go serving 10k users".
- A rephrase can't grow much longer than the original, and skills that aren't in your
  master resume are dropped.
- Caps on entries and bullets keep it to one page, and the renderer checks the page count.

The tests feed the validator deliberately dishonest LLM output (an invented Kubernetes
claim, a made-up "40%") and assert that every invention is removed.

## Ethics and safety

- **No LinkedIn automation.** JobPilot never logs in to, scrapes or submits on LinkedIn.
  It reads public job-board APIs. A job you found on LinkedIn can be added by pasting
  its description yourself.
- **A human submits every application.** The extension fills fields and stops. It has no
  code that clicks, submits or presses Enter, and a test fails if any appears. It only
  runs on Greenhouse, Lever and Ashby pages and talks only to your local API.
- **Polite collection**: low concurrency, timeouts and a single retry against public APIs.
- **Your data stays on your machine.** The API listens on localhost only. Your contact
  details never reach the LLM; only resume bullets and job descriptions do.

## Autofill extension (Chrome)

1. Start the API: `uv run jobpilot serve`
2. Open `chrome://extensions` and turn on **Developer mode** (top right).
3. Click **Load unpacked** and choose the `extension/` folder.
4. Pin JobPilot from the puzzle-piece menu.

On an application form, click the JobPilot icon to see the matching job and its score.
**Fill form** fills your details and attaches the tailored resume, highlights each filled
field in yellow, and lists the ones left for you. Answer those, check everything, press
Submit yourself, then click **Mark applied** to move the job on your board.

After changing the extension's code, click the reload icon on its card in
`chrome://extensions`. To try it without a real posting, serve the folder
(`python3 -m http.server 8765 --directory extension`) and open
http://localhost:8765/tests/fixture-form.html.

## Project layout

```
jobpilot/
  cli.py        Typer commands: collect, score, tailor, serve, demo, ...
  llm.py        the only place that calls the LLM
  demo.py       demo mode: sample postings and a fake offline LLM
  resume/       loader, ranking, tailoring, validator, Typst rendering
  daily.py      the daily collect + score run; schedule.py installs it in launchd
  jobs/         collectors (Greenhouse, Lever, Ashby, SmartRecruiters, Workable), database,
                parsing, scoring
  api/          FastAPI app for the dashboard and the extension
web/            React + Vite + Tailwind dashboard
extension/      Chrome extension (Manifest V3)
templates/      Typst resume template
data/           example resume, companies, settings
tests/          pytest suite (also runs the extension's Node tests)
```

## Development

```bash
uv run pytest                                        # no network or API key needed
uv run ruff check . && uv run ruff format --check .
```

CI runs lint, tests, the demo and the dashboard build on every push.

# JobPilot

JobPilot is a personal internship-hunting assistant. It pulls internship listings from
public job-board APIs (Greenhouse, Lever, Ashby), ranks them by how well they fit you,
tailors your resume to each job description using only facts from your own master
resume, tracks every application and follow-up in a dashboard, and autofills
application forms so that you can review them and click Submit yourself. It never
automates LinkedIn and never submits anything on your behalf.

It uses the free tier of the Google Gemini API: get a key at
https://aistudio.google.com/apikey and put it in `.env` (see `.env.example`).

## Quick start

```bash
uv sync
uv run jobpilot hello
uv run pytest
```

## Dashboard

The dashboard shows what to apply to next, a board of your applications (drag a card to
change its status), follow-ups that are due, stats, and a form to add a job by pasting its
description. You can also tailor a resume and preview the PDF from any job.

```bash
uv run jobpilot serve          # API on http://localhost:8000 (try it at /docs)
cd web && npm install && npm run dev   # dashboard on http://localhost:5173
```

Or build the dashboard once (`cd web && npm run build`) and `jobpilot serve` also
serves it at http://localhost:8000. The API only listens on localhost, because it holds
your personal data.

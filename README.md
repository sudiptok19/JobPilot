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

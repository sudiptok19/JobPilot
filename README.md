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

## Autofill extension (Chrome)

On a Greenhouse, Lever or Ashby application form, the extension finds the job in your
JobPilot, fills your details (name, email, phone, LinkedIn, GitHub, school, graduation
year) and attaches the tailored resume PDF. Every field it filled is highlighted in
yellow, and the popup lists the questions it left for you. **It never submits:** you
answer the rest, check everything, and press Submit yourself. It only runs on those
three sites (never LinkedIn) and only talks to your local JobPilot API.

Load it once as an unpacked extension:

1. Start the API: `uv run jobpilot serve`
2. Open `chrome://extensions` and turn on **Developer mode** (top right).
3. Click **Load unpacked** and choose the `extension/` folder of this repo.
4. Pin JobPilot from the puzzle-piece menu.

Then open an application form, click the JobPilot icon, and use **Fill form**. After
you submit, click **Mark applied** and the job moves to Applied in the dashboard.

After you change the extension's code, click the reload icon on its card in
`chrome://extensions`. To try the filling without a real posting, serve the folder
(`python3 -m http.server 8765 --directory extension`) and open
http://localhost:8765/tests/fixture-form.html.

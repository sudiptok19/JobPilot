# JobPilot

A personal tool to help hunt SDE internships: it collects jobs from public job-board
APIs (Greenhouse, Lever, Ashby), tailors the master resume to each job description,
tracks applications, and autofills application forms. The human always submits.

## Rules (follow every session)

1. Never automate LinkedIn login, scraping or submission. Never auto-submit forms.
2. The resume tailor may only select/reorder/rephrase bullets from
   `data/master_resume.yaml`. It must never add skills, tools, numbers or claims.
3. All LLM calls go through `jobpilot/llm.py`.
   The provider is Google Gemini (free tier) via the `google-genai` SDK; model names
   come from `.env` (`JOBPILOT_MODEL`, `JOBPILOT_FAST_MODEL`). Never send `basics`
   (name, email, phone, links) to the LLM: free-tier prompts may be used by Google.
4. Every feature gets pytest tests; run `uv run pytest` before saying you're done.
5. Use type hints everywhere and keep functions small.

## Commands

- `uv run jobpilot --help` — CLI entry point (`jobpilot/cli.py`, Typer)
- `uv run pytest` — run tests
- `uv run ruff check .` / `uv run ruff format .` — lint / format

## Layout

- `jobpilot/` — Python package: `cli.py`, `resume/`, `jobs/`, `api/`
- `data/` — `master_resume.yaml` (personal, gitignored) and `jobpilot.db` (gitignored)
- `templates/` — Typst resume template
- `tests/` — pytest tests
- Secrets live in `.env` (gitignored); see `.env.example`.

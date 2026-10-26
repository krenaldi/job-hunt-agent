# Job Search Agent

A GitHub Actions workflow that uses Claude (with live web search) to:

- find **remote-US** openings for Senior Full-Stack, Senior Frontend / Design Systems and Software Engineer roles,
- score each role's fit **0–100** against your resume (with a per-category breakdown),
- tell you how to **position yourself** and **tailor your resume** for these roles,
- summarize current **industry news**, and
- draft a **LinkedIn post** in your voice tied to that news.

It runs **on demand** — you click *Run workflow* whenever you want a fresh report.

## Repo layout

```
.github/workflows/job-search-agent.yml   # the Actions workflow (manual trigger)
agent/run_agent.py                       # the agent (Claude + web search)
agent/requirements.txt
config/profile.yml                       # roles, location, salary floor, exclusions
config/resume.md                         # your resume (plain text the agent reads)
config/style_guide.md                    # your writing voice for the LinkedIn post
prompts/system.md                        # rules + 0–100 fit rubric
prompts/task.md                          # report structure
reports/                                 # reports land here (latest.md = newest)
```

## Setup (about 5 minutes)

1. **Create a private repo** on GitHub (e.g. `job-search-agent`) and push these files to it.
   Keep it **private** — it contains your resume and contact info.
2. **Get an Anthropic API key** at <https://console.anthropic.com> and make sure web search is
   enabled for your organization in the Console (it's an org-level setting).
3. In the repo go to **Settings → Secrets and variables → Actions → New repository secret**:
   - Name: `ANTHROPIC_API_KEY`
   - Value: your key
4. Go to **Settings → Actions → General → Workflow permissions** and choose
   **Read and write permissions** (lets the workflow commit reports).

## Running it

**Actions → Job Search Agent → Run workflow**, then optionally fill in:

| Input | What it does |
|---|---|
| `focus` | Steer one run, e.g. `design systems at B2B SaaS` or `companies hiring for AI-assisted dev tooling` |
| `max_roles` | How many roles to return (default 10) |
| `open_to_work` | Lets the LinkedIn post mention you're looking |
| `model` | `claude-sonnet-5-5` (default, best value), `claude-opus-5-5` (deepest), `claude-haiku-5-5` (cheapest) |
| `commit_report` | Save the report to `reports/` in the repo |

When it finishes (usually 3–8 minutes) the report shows up in three places:
- the run's **Summary** page (rendered markdown),
- a downloadable **job-search-report** artifact,
- `reports/latest.md` in the repo (if `commit_report` is on).

## Report sections

1. Market snapshot (with source links)
2. How to position yourself — headline, positioning statement, themes
3. Resume tailoring — new summary, before → after bullet edits, keyword gaps
4. Open roles table sorted by fit score
5. Role-by-role notes — why it fits, gaps, score breakdown, tailored bullets
6. LinkedIn post draft
7. Next steps this week

## Customizing

- **Preferences** (roles, salary floor, exclusions, preferred job boards): `config/profile.yml`
- **Resume**: replace `config/resume.md` whenever you update your resume.
- **Voice**: `config/style_guide.md` is built from your Ridgeline cover letter. If you paste a
  blog post into its "Reference sample" section, the LinkedIn drafts will sound more like you.
- **Scoring / report format**: `prompts/system.md` and `prompts/task.md`.
- **Want it on a schedule later?** Add this under `on:` in the workflow:
  ```yaml
    schedule:
      - cron: "13 12 * * 1"   # Mondays ~8am Eastern
  ```
  (Scheduled runs use the input defaults.)

## Run locally

```bash
pip install -r agent/requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...
python agent/run_agent.py --focus "design systems" --max-roles 8
python agent/run_agent.py --dry-run        # print the prompts without calling the API
```

## Cost & limits

Each run makes up to 25 web searches (set `MAX_SEARCHES` to change) plus model tokens —
typically well under a couple of dollars on Sonnet; check current pricing at
<https://docs.claude.com>. If the web search tool version changes, set the `WEB_SEARCH_TOOL`
env var (default `web_search_20250305`) instead of editing code.

## Caveats

- Job boards change constantly; always open the link and confirm the posting before applying.
- Fit scores are a triage aid, not a verdict. Read the role notes.
- The agent is told never to invent achievements, but review every resume edit before using it.

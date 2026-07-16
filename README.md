# LangGraph Web Crawler Loop — Dubai AI Startup Scout

A containerized agent that continuously crawls **public** websites and startup
directories for AI companies in Dubai/UAE, extracts publicly-listed business
contact emails (prioritizing decision-makers), deduplicates them in SQLite, and
emails **you** a digest via Gmail. The crawl itself is a **cyclic
[LangGraph](https://langchain-ai.github.io/langgraph/) graph**, and contact
enrichment is done by a **local MLX model running on your Mac Mini**.

> It only ever emails *you*. It does **not** send cold email to the scraped
> contacts. See [Guardrails](#legalethical-guardrails).

---

## How it works

Each seed domain is crawled by a small LangGraph loop — one page per super-step,
looping until the frontier empties or the per-domain page cap is hit:

```mermaid
flowchart LR
    START([START]) --> crawl["crawl_page<br/>(fetch · extract emails · enqueue links)"]
    crawl -->|frontier not empty & under max_pages| crawl
    crawl -->|done| END([END])
```

The outer `main.py` loop runs that graph across every seed source, on an
interval, for `RUN_DURATION_HOURS` (default 96h), sending a Gmail digest
whenever ≥ `MIN_CONTACTS_PER_DIGEST` new contacts have accumulated (and at least
every `MAX_HOURS_BETWEEN_DIGESTS`).

### The Docker + MLX topology (read this first)

**MLX cannot run inside a Docker container on macOS.** Docker on a Mac runs your
container inside a lightweight Linux VM that has **no access to Apple Silicon's
Metal GPU / unified memory** — which is exactly what MLX needs. So the only
working arrangement is:

```
   ┌─────────────────── Mac Mini (host) ───────────────────┐
   │                                                        │
   │   mlx_lm.server  ──────►  http://localhost:8080/v1     │
   │   (native, uses Metal)          ▲                      │
   │                                 │ host.docker.internal │
   │   ┌─────────── Docker ──────────┼──────────────────┐   │
   │   │  dubai-ai-scout container    │                  │   │
   │   │  requests + BeautifulSoup + LangGraph           │   │
   │   │  SQLite (mounted volume) · Gmail SMTP           │   │
   │   └─────────────────────────────────────────────────┘  │
   └────────────────────────────────────────────────────────┘
```

The container reaches the model over HTTP at `host.docker.internal:8080`. If
`MLX_BASE_URL` is empty or the server is down, the scout **degrades gracefully**
to regex/keyword heuristics and keeps running.

---

## Quick start

### 1. Start the MLX model on the Mac Mini (native, not in Docker)

```bash
pip install mlx-lm
mlx_lm.server --model mlx-community/Qwen2.5-7B-Instruct-4bit --port 8080
```

Any OpenAI-compatible local server works (LM Studio, etc.) — just point
`MLX_BASE_URL` at it.

### 2. Configure

```bash
cp .env.example .env
# then edit .env: GMAIL_ADDRESS, GMAIL_APP_PASSWORD, DIGEST_RECIPIENT,
# and put your real contact email in USER_AGENT.
```

Gmail needs 2FA + an App Password: <https://myaccount.google.com/apppasswords>

### 3. Run with Docker

```bash
# one-shot smoke test (one crawl pass, prints contacts, no email, no 96h loop)
docker compose run --rm scout --dry-run

# the real thing (continuous, restarts on reboot, DB persists in ./data)
docker compose up -d --build
docker compose logs -f
```

### Run locally without Docker (dev)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python main.py --dry-run          # one pass
python main.py                    # full loop
pytest                            # offline test suite
```

---

## Configuration

Everything is env-overridable (see `.env.example` and `config.py`):

| Variable | Default | Purpose |
| --- | --- | --- |
| `GMAIL_ADDRESS` / `GMAIL_APP_PASSWORD` / `DIGEST_RECIPIENT` | — | Gmail SMTP digest sending (recipient defaults to sender). |
| `USER_AGENT` | `DubaiAIStartupScout/1.0 (+contact: your_email@example.com)` | **Put your real contact email here** before a real run. |
| `MLX_BASE_URL` | *(empty ⇒ MLX off)* | Host MLX server, e.g. `http://host.docker.internal:8080/v1`. |
| `MLX_MODEL` | `mlx-community/Qwen2.5-7B-Instruct-4bit` | Model id served by MLX. |
| `MLX_TIMEOUT_SECONDS` | `60` | Per-request timeout for MLX calls. |
| `USE_MLX_ENRICHMENT` | `true` | LLM extracts name / title / decision-maker near each email. |
| `USE_MLX_RELEVANCE` | `false` | LLM decides if a page is an AI startup in Dubai/UAE (vs. keywords). |
| `USE_MLX_DIGEST_SUMMARY` | `true` | LLM writes a prioritized summary atop the digest email. |
| `RUN_DURATION_HOURS` | `96` | Total run length. |
| `CRAWL_INTERVAL_MINUTES` | `120` | Gap between full crawl passes. |
| `MIN_CONTACTS_PER_DIGEST` | `10` | New contacts needed before a digest is sent. |
| `MAX_HOURS_BETWEEN_DIGESTS` | `24` | Force a digest at least this often. |
| `MAX_PAGES_PER_DOMAIN` | `25` | Politeness cap per domain. |
| `DELAY_BETWEEN_REQUESTS_SECONDS` | `3` | Politeness delay. |
| `REQUEST_TIMEOUT_SECONDS` | `15` | HTTP timeout. |

Seed sources, keyword lists, decision-maker titles, and blocked domains live in
`config.py`.

### What MLX does (and the heuristic fallback)

| Task | With MLX | Without MLX (fallback) |
| --- | --- | --- |
| Name + title + decision-maker | LLM reads text around the email | regex title-match in a ±120-char window; name left blank |
| Page relevance | LLM classification | AI/location keyword match |
| Digest summary | LLM writes priorities | omitted |

Every MLX call is wrapped so a failure logs a warning and falls back — the crawl
never stops because the model is slow or offline.

---

## Project structure

```
.
├── config.py         # all tunables (env-overridable)
├── db.py             # SQLite storage + dedup
├── scraper.py        # robots-aware fetch + email/link extraction (pure helpers)
├── mlx_client.py     # OpenAI-compatible client for the local MLX server
├── state.py          # LangGraph CrawlState
├── nodes.py          # crawl_page + should_continue (the loop body & exit)
├── graph.py          # build_crawl_graph · crawl_domain · scout_all_sources
├── notifier.py       # Gmail digest sender (+ optional MLX summary)
├── main.py           # 96h orchestration loop + --dry-run
├── tests/            # offline tests (no network / SMTP / MLX needed)
├── Dockerfile
├── docker-compose.yml
└── .env.example
```

## Deployment notes

- The Mac Mini must stay awake for the whole run
  (`caffeinate -s docker compose up` or disable sleep in System Settings).
- `restart: unless-stopped` brings the container back after a reboot; the SQLite
  DB in `./data` means it resumes without re-crawling (crawled URLs are
  remembered), so **no work is lost across restarts**.
- Not a cron job — it's a continuous loop with in-memory digest timing.

## Legal/ethical guardrails

- **Public pages only**, `robots.txt` respected on every domain, no login-gated content.
- **LinkedIn is excluded by design** (its ToS prohibits scraping); so are the major
  social networks — see `BLOCKED_DOMAINS` in `config.py`.
- The digest goes **only to you**. This tool does not cold-email the contacts.
- Scraped emails are heuristic — many will be generic (`info@`, `hr@`) rather than
  named decision-makers. **Sanity-check before any outreach.**
- UAE PDPL treats emails as personal data. Individual B2B outreach is generally
  low-risk; mass unsolicited email is not. Keep volumes low and honor opt-outs.

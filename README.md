# lead-signal

> B2B buying-signal monitor for sales teams — surface warm leads from hiring patterns, funding news, tech migrations, and leadership changes before your competitors do.

## The Problem

B2B sales teams waste 70% of their prospecting time on companies that aren't ready to buy. The winners call at the right moment: right after a funding round, a new CTO joins, or a company posts 15 engineering roles. Tools like Bombora and 6sense cost $30k+/year. Lead-signal brings intent data to teams that can't afford enterprise pricing.

## Buying Signals Tracked

| Signal | Score | Why It Matters |
|--------|-------|----------------|
| Funding round | 90/100 | Fresh capital = budget to spend |
| Leadership change | 85/100 | New CTO/VP evaluates new vendors |
| Tech migration | 80/100 | Switching stacks = new tool purchases |
| Hiring surge | 75/100 | Headcount growth → supporting software |
| Market expansion | 70/100 | New geography = new tool needs |
| Earnings beat | 60/100 | Revenue up = spending mode |
| Job posting | 50/100 | Hints at tech initiatives |

## Features

- **Target company tracking** — Maintain a watchlist of ICP (ideal customer profile) companies
- **Signal ingestion** — Manual entry, bulk import, or automated news scanning
- **Buying-signal classification** — Auto-classifies signals into funding/hiring/tech-change/etc.
- **Sales readiness scoring** — Recency-weighted 0–100 score per company
- **Hotlist** — Ranked list of warmest targets sorted by readiness score
- **Text import** — Paste any LinkedIn post or news headline to auto-classify and match
- **News scanning** — Automated article scanning via NewsAPI
- **Dashboard** — New signals, hot targets, unacknowledged alerts
- **Signal acknowledgment** — Mark signals as reviewed to keep queue clean

## Tech Stack

- **Python 3.11+** / FastAPI
- **SQLite** (zero config, production-ready with WAL mode)
- **NewsAPI** (optional, free tier for news scanning)

## Installation

```bash
git clone https://github.com/Everaldtah/lead-signal
cd lead-signal
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## Running

```bash
uvicorn main:app --port 8002 --reload
# Docs: http://localhost:8002/docs
```

## Usage

### Add a target company
```bash
curl -X POST http://localhost:8002/targets \
  -H "x-api-key: changeme" -H "Content-Type: application/json" \
  -d '{"company_name": "Stripe", "domain": "stripe.com", "industry": "fintech", "size_range": "1001+"}'
```

### Log a buying signal manually
```bash
curl -X POST http://localhost:8002/signals \
  -H "x-api-key: changeme" -H "Content-Type: application/json" \
  -d '{"target_id": "TARGET_ID", "signal_type": "funding", "title": "Stripe raises $1B Series H", "score": 92}'
```

### Import from pasted text
```bash
curl -X POST http://localhost:8002/signals/import \
  -H "x-api-key: changeme" -H "Content-Type: application/json" \
  -d '{"text": "Stripe just hired a new CTO from Google Cloud to lead infrastructure transformation", "source_url": "https://techcrunch.com/..."}'
```

### Get hotlist
```bash
curl http://localhost:8002/hotlist?min_score=60 -H "x-api-key: changeme"
```

### Run seed data
```bash
python seed.py
```

## Monetization Model

| Plan | Price | Features |
|------|-------|---------|
| **Starter** | $39/mo | 25 targets, manual signals, hotlist |
| **Growth** | $99/mo | 200 targets, NewsAPI scanning, Slack alerts |
| **Pro** | $249/mo | Unlimited targets, CRM sync, custom scoring |
| **Enterprise** | Custom | API access, team seats, dedicated support |

**Target:** 400 B2B sales teams × $99/mo = **$39,600 MRR**

## License

MIT

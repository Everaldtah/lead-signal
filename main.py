"""
lead-signal: B2B buying-signal monitor for sales teams.
Tracks job postings, funding news, technology changes, and hiring patterns
to surface warm leads before your competitors call them.
"""

from fastapi import FastAPI, HTTPException, Depends, Header, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime, date, timedelta
import sqlite3
import json
import os
import re
import httpx
import asyncio

DATABASE = os.getenv("DATABASE_PATH", "leads.db")
API_SECRET = os.getenv("API_SECRET", "changeme")
NEWSAPI_KEY = os.getenv("NEWSAPI_KEY", "")
SLACK_WEBHOOK = os.getenv("SLACK_WEBHOOK", "")


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS targets (
            id TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            domain TEXT,
            industry TEXT,
            size_range TEXT,
            country TEXT DEFAULT 'US',
            crm_id TEXT,
            notes TEXT,
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            target_id TEXT NOT NULL REFERENCES targets(id),
            signal_type TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            source_url TEXT,
            signal_date TEXT NOT NULL,
            score INTEGER DEFAULT 50,  -- 1-100 signal strength
            acknowledged INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS watchlists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            keywords TEXT NOT NULL,  -- JSON array
            industries TEXT,         -- JSON array, null=all
            signal_types TEXT,       -- JSON array, null=all
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS signal_feed (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_title TEXT NOT NULL,
            raw_description TEXT,
            source_url TEXT,
            source_name TEXT,
            signal_date TEXT NOT NULL,
            matched_target_id TEXT,
            signal_type TEXT,
            processed INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_signals_target ON signals(target_id);
        CREATE INDEX IF NOT EXISTS idx_signals_type ON signals(signal_type);
        CREATE INDEX IF NOT EXISTS idx_signals_date ON signals(signal_date);
    """)
    conn.commit()
    conn.close()


app = FastAPI(
    title="lead-signal",
    description="B2B buying-signal monitor — surface warm leads from hiring, funding, and tech change signals",
    version="1.0.0",
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def verify_token(x_api_key: str = Header(...)):
    if x_api_key != API_SECRET:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return x_api_key


# ─── Models ────────────────────────────────────────────────────────────────────

class TargetCreate(BaseModel):
    id: Optional[str] = None
    company_name: str
    domain: Optional[str] = None
    industry: Optional[str] = None
    size_range: Optional[str] = None  # e.g. "11-50", "51-200"
    country: str = "US"
    crm_id: Optional[str] = None
    notes: Optional[str] = None


class SignalCreate(BaseModel):
    target_id: str
    signal_type: str  # funding, hiring_surge, tech_change, leadership_change, expansion, earnings
    title: str
    description: Optional[str] = None
    source_url: Optional[str] = None
    signal_date: Optional[str] = None
    score: int = 50


class WatchlistCreate(BaseModel):
    name: str
    keywords: List[str]
    industries: Optional[List[str]] = None
    signal_types: Optional[List[str]] = None


# ─── Signal scoring ─────────────────────────────────────────────────────────────

SIGNAL_SCORES = {
    "funding": 90,           # Just raised money → budget to spend
    "leadership_change": 85, # New CTO/VP Sales → new vendor evaluations
    "tech_change": 80,       # Migrating tech stack → need tools
    "hiring_surge": 75,      # Scaling headcount → need supporting software
    "expansion": 70,         # Opening new offices/markets
    "earnings": 60,          # Beat earnings → spending mode
    "job_posting": 50,       # Posted relevant job → signal of initiative
    "press_mention": 30,     # General press
}

BUYING_SIGNAL_KEYWORDS = {
    "funding": ["series a", "series b", "series c", "seed round", "raised $", "funding round", "investment round", "venture capital", "vc backed"],
    "leadership_change": ["new cto", "new cso", "new vp", "new chief", "appointed", "joins as", "head of engineering", "head of sales"],
    "tech_change": ["migrating to", "switching from", "replaced", "new tech stack", "moving to cloud", "digital transformation", "modernizing"],
    "hiring_surge": ["hiring", "we're growing", "join our team", "multiple openings", "expanding team", "50 new jobs", "100 new roles"],
    "expansion": ["new office", "expanding to", "new market", "international expansion", "opening in"],
    "earnings": ["beat expectations", "record revenue", "strong quarter", "q1 results", "q2 results"],
}


def classify_signal(text: str) -> tuple[str, int]:
    """Classify text into a signal type and return (type, score)."""
    text_lower = text.lower()
    for signal_type, keywords in BUYING_SIGNAL_KEYWORDS.items():
        if any(kw in text_lower for kw in keywords):
            return signal_type, SIGNAL_SCORES.get(signal_type, 50)
    return "press_mention", SIGNAL_SCORES["press_mention"]


def score_target(target_id: str, conn) -> Dict[str, Any]:
    """Compute an overall 'sales readiness' score for a target company."""
    signals = conn.execute(
        "SELECT signal_type, score, signal_date FROM signals WHERE target_id=? ORDER BY signal_date DESC LIMIT 20",
        (target_id,)
    ).fetchall()

    if not signals:
        return {"readiness_score": 0, "signal_count": 0, "top_signals": []}

    # Recency-weighted score: signals in last 7 days worth 100%, 14 days 75%, 30 days 50%
    total = 0
    for s in signals:
        try:
            days_old = (date.today() - date.fromisoformat(s["signal_date"])).days
        except Exception:
            days_old = 30
        recency_mult = 1.0 if days_old <= 7 else (0.75 if days_old <= 14 else 0.5)
        total += s["score"] * recency_mult

    # Normalize to 0–100
    readiness = min(100, int(total / max(len(signals), 1)))

    return {
        "readiness_score": readiness,
        "signal_count": len(signals),
        "top_signals": [dict(s) for s in signals[:5]],
    }


# ─── Routes ────────────────────────────────────────────────────────────────────

@app.on_event("startup")
def startup():
    init_db()


@app.get("/health")
def health():
    return {"status": "ok", "service": "lead-signal"}


@app.post("/targets", dependencies=[Depends(verify_token)])
def create_target(target: TargetCreate):
    conn = get_db()
    import hashlib
    tid = target.id or hashlib.md5(f"{target.company_name}{datetime.now().isoformat()}".encode()).hexdigest()[:12]
    conn.execute(
        "INSERT OR REPLACE INTO targets (id, company_name, domain, industry, size_range, country, crm_id, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (tid, target.company_name, target.domain, target.industry, target.size_range, target.country, target.crm_id, target.notes)
    )
    conn.commit()
    conn.close()
    return {"id": tid, "company_name": target.company_name}


@app.get("/targets", dependencies=[Depends(verify_token)])
def list_targets(industry: Optional[str] = None):
    conn = get_db()
    if industry:
        rows = conn.execute("SELECT * FROM targets WHERE active=1 AND industry=? ORDER BY company_name", (industry,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM targets WHERE active=1 ORDER BY company_name").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/signals", dependencies=[Depends(verify_token)])
def create_signal(signal: SignalCreate):
    conn = get_db()
    target = conn.execute("SELECT id FROM targets WHERE id=?", (signal.target_id,)).fetchone()
    if not target:
        conn.close()
        raise HTTPException(status_code=404, detail="Target not found")

    signal_date = signal.signal_date or str(date.today())
    conn.execute(
        "INSERT INTO signals (target_id, signal_type, title, description, source_url, signal_date, score) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (signal.target_id, signal.signal_type, signal.title, signal.description, signal.source_url, signal_date, signal.score)
    )
    conn.commit()
    conn.close()
    return {"status": "created", "signal_type": signal.signal_type, "score": signal.score}


@app.get("/signals", dependencies=[Depends(verify_token)])
def list_signals(target_id: Optional[str] = None, signal_type: Optional[str] = None,
                 min_score: int = 0, days: int = 30, acknowledged: Optional[bool] = None):
    conn = get_db()
    q = """
        SELECT s.*, t.company_name, t.industry
        FROM signals s JOIN targets t ON t.id = s.target_id
        WHERE s.signal_date >= date('now', ?)
          AND s.score >= ?
    """
    params = [f"-{days} days", min_score]
    if target_id:
        q += " AND s.target_id = ?"
        params.append(target_id)
    if signal_type:
        q += " AND s.signal_type = ?"
        params.append(signal_type)
    if acknowledged is not None:
        q += " AND s.acknowledged = ?"
        params.append(1 if acknowledged else 0)
    q += " ORDER BY s.signal_date DESC, s.score DESC LIMIT 100"
    rows = conn.execute(q, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.patch("/signals/{signal_id}/ack", dependencies=[Depends(verify_token)])
def acknowledge_signal(signal_id: int):
    conn = get_db()
    conn.execute("UPDATE signals SET acknowledged=1 WHERE id=?", (signal_id,))
    conn.commit()
    conn.close()
    return {"acknowledged": True}


@app.get("/targets/{target_id}/score", dependencies=[Depends(verify_token)])
def get_target_score(target_id: str):
    conn = get_db()
    target = conn.execute("SELECT * FROM targets WHERE id=?", (target_id,)).fetchone()
    if not target:
        conn.close()
        raise HTTPException(status_code=404, detail="Target not found")
    score_data = score_target(target_id, conn)
    conn.close()
    return {"target": dict(target), **score_data}


@app.get("/hotlist", dependencies=[Depends(verify_token)])
def get_hotlist(min_score: int = 60, limit: int = 20):
    """Return highest-priority targets ranked by sales readiness score."""
    conn = get_db()
    targets = conn.execute("SELECT id, company_name, industry, domain FROM targets WHERE active=1").fetchall()
    scored = []
    for t in targets:
        score_data = score_target(t["id"], conn)
        if score_data["readiness_score"] >= min_score:
            scored.append({
                "id": t["id"],
                "company_name": t["company_name"],
                "industry": t["industry"],
                "domain": t["domain"],
                **score_data,
            })
    scored.sort(key=lambda x: x["readiness_score"], reverse=True)
    conn.close()
    return {"total": len(scored), "hotlist": scored[:limit]}


@app.post("/scan/news", dependencies=[Depends(verify_token)])
async def scan_news(background_tasks: BackgroundTasks, query: str = "B2B SaaS funding hiring"):
    """Scan news for buying signals. Uses NewsAPI if key is configured."""
    if not NEWSAPI_KEY:
        return {"message": "Set NEWSAPI_KEY in .env to enable news scanning", "mock_mode": True}
    background_tasks.add_task(fetch_and_match_news, query)
    return {"status": "scanning", "query": query}


async def fetch_and_match_news(query: str):
    """Fetch news articles and match them against tracked targets."""
    conn = get_db()
    targets = {t["company_name"].lower(): t["id"] for t in
               conn.execute("SELECT id, company_name FROM targets WHERE active=1").fetchall()}

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                "https://newsapi.org/v2/everything",
                params={"q": query, "pageSize": 50, "language": "en", "sortBy": "publishedAt"},
                headers={"X-Api-Key": NEWSAPI_KEY},
                timeout=15,
            )
            articles = resp.json().get("articles", [])

        for article in articles:
            title = article.get("title", "")
            desc = article.get("description", "")
            url = article.get("url", "")
            pub_date = article.get("publishedAt", "")[:10]
            text = f"{title} {desc}".lower()

            # Match against tracked companies
            matched_target = None
            for company_name, target_id in targets.items():
                if company_name in text:
                    matched_target = target_id
                    break

            signal_type, score = classify_signal(text)

            conn.execute(
                "INSERT INTO signal_feed (raw_title, raw_description, source_url, source_name, signal_date, matched_target_id, signal_type, processed) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                (title, desc, url, article.get("source", {}).get("name"), pub_date, matched_target, signal_type)
            )

            if matched_target:
                conn.execute(
                    "INSERT INTO signals (target_id, signal_type, title, description, source_url, signal_date, score) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (matched_target, signal_type, title, desc, url, pub_date, score)
                )

        conn.commit()
    except Exception as e:
        print(f"[news scan error] {e}")
    finally:
        conn.close()


@app.post("/signals/import", dependencies=[Depends(verify_token)])
def import_signals_from_text(payload: Dict[str, Any]):
    """
    Import signals from plain text (e.g. copy-paste from LinkedIn/news).
    Automatically classifies signal type and matches to tracked companies.
    """
    text = payload.get("text", "")
    source_url = payload.get("source_url")
    if not text:
        raise HTTPException(status_code=400, detail="text is required")

    conn = get_db()
    targets = conn.execute("SELECT id, company_name FROM targets WHERE active=1").fetchall()

    matched = []
    signal_type, score = classify_signal(text)
    today = str(date.today())

    for target in targets:
        if target["company_name"].lower() in text.lower():
            conn.execute(
                "INSERT INTO signals (target_id, signal_type, title, description, source_url, signal_date, score) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (target["id"], signal_type, text[:200], text, source_url, today, score)
            )
            matched.append({"target_id": target["id"], "company_name": target["company_name"]})

    conn.commit()
    conn.close()
    return {"signal_type": signal_type, "score": score, "matched_targets": matched}


@app.get("/dashboard", dependencies=[Depends(verify_token)])
def get_dashboard():
    conn = get_db()
    total_targets = conn.execute("SELECT COUNT(*) as c FROM targets WHERE active=1").fetchone()["c"]
    new_signals_7d = conn.execute("SELECT COUNT(*) as c FROM signals WHERE signal_date >= date('now','-7 days')").fetchone()["c"]
    unacked = conn.execute("SELECT COUNT(*) as c FROM signals WHERE acknowledged=0 AND signal_date >= date('now','-30 days')").fetchone()["c"]
    hot_signals = conn.execute("""
        SELECT s.*, t.company_name FROM signals s
        JOIN targets t ON t.id = s.target_id
        WHERE s.acknowledged=0 AND s.score >= 75 AND s.signal_date >= date('now','-14 days')
        ORDER BY s.score DESC, s.signal_date DESC LIMIT 10
    """).fetchall()
    conn.close()
    return {
        "total_targets": total_targets,
        "new_signals_7d": new_signals_7d,
        "unacknowledged_signals": unacked,
        "hot_signals": [dict(s) for s in hot_signals],
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8002, reload=True)

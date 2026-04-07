"""
seed.py — Populate demo data for lead-signal.
Run: python seed.py  (server must be running on port 8002)
"""

import httpx
from datetime import date, timedelta

BASE = "http://localhost:8002"
HEADERS = {"x-api-key": "changeme", "Content-Type": "application/json"}


def days_ago(n):
    return str(date.today() - timedelta(days=n))


def main():
    print("=== lead-signal seed ===\n")

    # Create target companies
    targets = [
        {"id": "tgt_001", "company_name": "Acme Logistics", "domain": "acmelogistics.com", "industry": "logistics", "size_range": "51-200"},
        {"id": "tgt_002", "company_name": "TechFlow Inc", "domain": "techflow.io", "industry": "fintech", "size_range": "11-50"},
        {"id": "tgt_003", "company_name": "DataBridge Corp", "domain": "databridge.com", "industry": "data", "size_range": "201-500"},
        {"id": "tgt_004", "company_name": "CloudNine Solutions", "domain": "c9solutions.com", "industry": "saas", "size_range": "11-50"},
        {"id": "tgt_005", "company_name": "RetailMax", "domain": "retailmax.com", "industry": "retail", "size_range": "501-1000"},
    ]

    print("Creating targets...")
    for t in targets:
        r = httpx.post(f"{BASE}/targets", headers=HEADERS, json=t)
        print(f"  {t['company_name']}: {r.json()['id']}")

    # Create signals (buying events)
    signals = [
        # TechFlow just raised Series B → hot lead
        {"target_id": "tgt_002", "signal_type": "funding", "title": "TechFlow Inc raises $18M Series B to expand payment infrastructure", "score": 92, "signal_date": days_ago(2)},
        {"target_id": "tgt_002", "signal_type": "hiring_surge", "title": "TechFlow hiring 25 engineers across backend and DevOps roles", "score": 75, "signal_date": days_ago(3)},
        {"target_id": "tgt_002", "signal_type": "leadership_change", "title": "TechFlow appoints new CTO from Stripe to lead engineering transformation", "score": 88, "signal_date": days_ago(5)},

        # DataBridge expanding
        {"target_id": "tgt_003", "signal_type": "expansion", "title": "DataBridge Corp opens new European headquarters in Berlin", "score": 70, "signal_date": days_ago(4)},
        {"target_id": "tgt_003", "signal_type": "tech_change", "title": "DataBridge migrating from legacy Oracle systems to modern cloud-native stack", "score": 85, "signal_date": days_ago(7)},

        # Acme Logistics hiring
        {"target_id": "tgt_001", "signal_type": "hiring_surge", "title": "Acme Logistics posting 12 new supply chain tech roles this quarter", "score": 68, "signal_date": days_ago(1)},

        # RetailMax earnings beat
        {"target_id": "tgt_005", "signal_type": "earnings", "title": "RetailMax reports record Q3 revenue, announces $10M technology investment", "score": 65, "signal_date": days_ago(8)},

        # CloudNine new CTO
        {"target_id": "tgt_004", "signal_type": "leadership_change", "title": "CloudNine Solutions hires former AWS executive as Chief Technology Officer", "score": 87, "signal_date": days_ago(6)},
        {"target_id": "tgt_004", "signal_type": "funding", "title": "CloudNine closes $5M seed round led by Sequoia Capital", "score": 90, "signal_date": days_ago(10)},
    ]

    print("\nCreating signals...")
    for s in signals:
        r = httpx.post(f"{BASE}/signals", headers=HEADERS, json=s)
        print(f"  [{s['signal_type']}] {s['title'][:60]}...")

    # Show hotlist
    print("\n📊 HOTLIST (ranked by readiness score):")
    r = httpx.get(f"{BASE}/hotlist?min_score=50", headers=HEADERS)
    for t in r.json()["hotlist"]:
        print(f"  🎯 {t['company_name']:25s} | Score: {t['readiness_score']:3d} | Signals: {t['signal_count']}")

    # Dashboard
    print("\n📈 DASHBOARD:")
    r = httpx.get(f"{BASE}/dashboard", headers=HEADERS)
    dash = r.json()
    print(f"  Total targets: {dash['total_targets']}")
    print(f"  New signals (7d): {dash['new_signals_7d']}")
    print(f"  Unacknowledged: {dash['unacknowledged_signals']}")

    print("\nSeed complete!")


if __name__ == "__main__":
    main()

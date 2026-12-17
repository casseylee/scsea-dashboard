"""Turn the Events table sent by Power Automate into data/events.json.

Reads the JSON array from stdin. Only rows with approved = Yes are published,
so the Programme Director's sign-off (proposal section 10) is built in.
Excel dates may arrive as ISO text or as serial numbers; both are handled.
Columns: Date, Countries (codes separated by ;, ALL = regional), Type, Submodule,
Tags, Title, Body, Source (URL), Author, Approved.
"""
import json, sys
from datetime import date, timedelta

out_path = sys.argv[1]
rows = json.load(sys.stdin)
if not rows:
    sys.exit("Empty payload: events.json left unchanged.")

def to_iso(v):
    s = str(v).strip()
    try:
        return (date(1899, 12, 30) + timedelta(days=float(s))).isoformat()  # Excel serial
    except ValueError:
        return s[:10]

events = []
for r in rows:
    r = {str(k).strip().lower(): v for k, v in r.items()}
    if str(r.get("approved", "")).strip().lower() not in ("yes", "y", "true"):
        continue
    if not r.get("title") or not r.get("date"):
        continue
    countries = [c.strip().upper() for c in str(r.get("countries") or r.get("country") or "ALL").replace(",", ";").split(";") if c.strip()]
    source = str(r.get("source") or "").strip()
    events.append({
        "date": to_iso(r["date"]),
        "countries": countries or ["ALL"],
        "type": str(r.get("type") or "").strip(),
        "submodule": str(r.get("submodule") or r.get("sub-module") or "").strip(),
        "tags": [t.strip() for t in str(r.get("tags") or "").split(";") if t.strip()],
        "title": str(r["title"]).strip(),
        "body": str(r.get("body") or "").strip(),
        "source": source if source.startswith(("https://", "http://")) else "",
        "author": str(r.get("author") or "").strip(),
    })

events.sort(key=lambda e: e["date"], reverse=True)
json.dump(events, open(out_path, "w"), indent=2, ensure_ascii=False)
print(f"Published {len(events)} of {len(rows)} rows")

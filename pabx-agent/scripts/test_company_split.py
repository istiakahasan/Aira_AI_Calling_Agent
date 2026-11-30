"""Company stack: the company admin must never get money data; the ops key must. Run inside the api container (reads secrets from its env,
prints none)."""
import os, re, json, sys
import httpx

BASE = "http://localhost:8002"
ADMIN_PW, OPS = os.environ["ADMIN_PASSWORD"], os.environ["OPS_API_TOKEN"]
res = []
def check(name, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)

c = httpx.Client(base_url=BASE, timeout=30)
tok = c.post("/api/admin/login", json={"password": ADMIN_PW}).json()["token"]
A = {"Authorization": f"Bearer {tok}"}
O = {"X-Ops-Key": OPS}

# ---- 1. who can open what
check("API docs are off (/docs, /openapi.json)", c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404)
for p in ("/api/ops/summary", "/api/ops/calls", "/api/ops/prices", "/api/ops/health", "/api/ops/settings", "/api/ops/daily"):
    r1, r2, r3 = c.get(p), c.get(p, headers=A), c.get(p, headers={"X-Ops-Key": "x" * 48})
    check(f"{p}: no key / company login / wrong key all refused", r1.status_code == 401 and r2.status_code == 401 and r3.status_code == 401,
          [r1.status_code, r2.status_code, r3.status_code])
    check(f"{p}: the ops key opens it", c.get(p, headers=O).status_code == 200)
check("ops key does NOT open the company admin routes", c.get("/api/admin/usage/summary", headers=O).status_code == 401 and c.get("/api/admin/collected_data", headers=O).status_code == 401 and c.get("/api/admin/conversations/stats", headers=O).status_code == 401)
for p in ("/api/admin/billing/summary", "/api/admin/billing/prices", "/api/admin/billing/calls", "/api/admin/cost_summary"):
    check(f"old route {p} is gone for the company admin", c.get(p, headers=A).status_code == 404)
check("recompute / price edits are not reachable with the company login",
      c.post("/api/ops/recompute", headers=A).status_code == 401 and c.post("/api/ops/prices", headers=A, json={}).status_code == 401)
s = c.get("/api/admin/settings", headers=A).json()
check("company settings expose only the agent language", list(s.keys()) == ["agent_language"], list(s.keys()))
check("company cannot change the exchange rate / test numbers", c.post("/api/admin/settings", headers=A, json={"key": "usd_to_bdt", "value": "1"}).status_code == 422
      and c.post("/api/admin/settings", headers=A, json={"key": "test_numbers", "value": "x"}).status_code == 422)
check("settings still work for the language", c.post("/api/admin/settings", headers=A, json={"key": "agent_language", "value": s["agent_language"]}).status_code == 200)

# ---- 2. crawl every GET route the company login can reach and look for money
BAD_KEY = re.compile(r"cost|usd|bdt|price|tokens?_|_tokens|input_|output_|model|billable|rate|fx|currency|invoice", re.I)
BAD_VAL = re.compile(r"gemini|\$\s?\d|৳|usd|per 1m", re.I)
sys.path.insert(0, "/app")
from api.routers import admin as _admin, usage as _usage, dialer as _dialer
# this FastAPI wraps included routers, so read the routers themselves (each route path already carries its router prefix)
paths = sorted({"/api" + r.path for m in (_admin.router, _usage.router, _dialer.router) for r in m.routes
                if getattr(r, "methods", None) and "GET" in r.methods})
print("company GET routes to crawl:", paths, flush=True)
leaks, seen = [], 0
def walk(x, where):
    if isinstance(x, dict):
        for k, v in x.items():
            if BAD_KEY.search(str(k)) and where != "login": leaks.append((where, "key", k))
            walk(v, where)
    elif isinstance(x, list):
        for v in x[:200]: walk(v, where)
    elif isinstance(x, str) and BAD_VAL.search(x):
        leaks.append((where, "value", x[:60]))
for p in paths:
    if "{" in p:       # take a real id for the per-item routes
        if p.endswith("/usage/calls/{call_id}"):
            rows = c.get("/api/admin/usage/calls?days=3650&limit=1", headers=A).json()["calls"]
            if not rows: continue
            p = p.replace("{call_id}", rows[0]["call_id"])
        else:
            continue
    r = c.get(p + ("?days=3650" if "usage" in p and "?" not in p else ""), headers=A)
    if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
        seen += 1; walk(r.json(), p)
    elif r.status_code == 200 and p.endswith(".csv"):
        seen += 1
        head = r.text.splitlines()[0].lower()
        if BAD_KEY.search(head): leaks.append((p, "csv header", head))
check(f"crawled {seen} company routes: no cost / token / price / model data anywhere", seen >= 8 and not leaks, leaks[:6] or f"{seen} responses scanned")

# ---- 3. company numbers = what the ops API says (same database, two views)
u = c.get("/api/admin/usage/summary?days=3650", headers=A).json()
o = c.get("/api/ops/summary?days=3650&include_test=false", headers=O).json()
check("company talk time equals the ops exact billable seconds (no rounding)", abs(u["talk_seconds"] - o["calls"]["billable_seconds"]) < 0.2 and u["talk_minutes"] == o["calls"]["billable_minutes"], (u["talk_seconds"], o["calls"]["billable_seconds"]))
check("company connected calls equals ops finished calls", u["calls_connected"] == o["calls"]["by_status"].get("finished", 0))
d = c.get("/api/admin/usage/daily?days=30", headers=A).json()
check("daily minutes shape", len(d) == 30 and set(d[0]) == {"date", "calls", "connected", "talk_seconds", "talk_minutes"}, list(d[0]))
lst = c.get("/api/admin/usage/calls?days=3650&limit=5", headers=A).json()
check("company call rows have no money fields", lst["calls"] and set(lst["calls"][0]) == {"call_id", "phone_number", "name", "status", "requested_at", "ended_at", "outcome", "talk_seconds", "summary", "todos"}, sorted(lst["calls"][0]) if lst["calls"] else "no calls")
check("test calls are hidden from the company", all(True for _ in lst["calls"]) and c.get("/api/admin/usage/summary?days=3650", headers=A).json()["calls_placed"] == sum(o["calls"]["by_status"].values()))

# ---- 4. ops API: paging window, masking, health
h = c.get("/api/ops/health", headers=O).json()
check("ops health has version, bridge, db, unpriced", all(k in h for k in ("ops_api_version", "app_version", "bridge", "db_ok", "unpriced_events", "last_call_at", "calls_total")), sorted(h))
a = c.get("/api/ops/calls?days=3650&include_test=true&order=asc&limit=3&offset=0", headers=O).json()
b = c.get("/api/ops/calls?days=3650&include_test=true&order=asc&limit=3&offset=3", headers=O).json()
ids = [x["call_id"] for x in a["calls"] + b["calls"]]
check("ops paging is stable (no overlap, ascending)", len(ids) == len(set(ids)) and a["calls"][0]["requested_at"] <= b["calls"][0]["requested_at"] and a["total"] >= 6, a["total"])
first = a["calls"][0]["requested_at"]
w = c.get(f"/api/ops/calls?include_test=true&order=asc&since={first}&limit=1000", headers=O).json()
check("ops 'since' window works", w["calls"] and w["calls"][0]["requested_at"] >= first and w["total"] <= a["total"], (w["total"], a["total"]))
one = a["calls"][0]
check("ops masks the phone number and drops names/summaries by default", "*" in one["phone_number"] and "summary" not in one and "contact_name" not in one and a["share_details"] is False, one["phone_number"])
check("ops rows carry cost + tokens for the central site", all(k in one for k in ("cost_usd", "tokens_in", "tokens_out", "unpriced", "billable_minutes_rounded_up")))
p = c.get("/api/ops/prices", headers=O).json()
check("price table readable with the ops key", isinstance(p, list) and len(p) > 5 and "usd_per_million" in p[0], len(p))
st = c.get("/api/ops/settings", headers=O).json()
check("ops settings: exchange rate + test numbers", set(st) == {"usd_to_bdt", "test_numbers", "test_session_prefixes"}, list(st))
# ---- 5. the company's conversation view hides the bridge's internal instructions
leaked_notes = 0
for cl in c.get("/api/admin/usage/calls?days=3650&limit=50", headers=A).json()["calls"]:
    det = c.get(f"/api/admin/usage/calls/{cl['call_id']}", headers=A).json()
    leaked_notes += sum(1 for m in det["transcript"] if "SYSTEM NOTE" in m["text"])
check("no internal [SYSTEM NOTE] lines in any company transcript", leaked_notes == 0, leaked_notes)
# ---- 6. removed from the company admin: rounded minutes, knowledge base, conversation list / delete
rounded_words = []
for pth in ("/api/admin/usage/summary?days=3650", "/api/admin/usage/daily?days=30", "/api/admin/usage/calls?days=3650&limit=20"):
    txt = c.get(pth, headers=A).text.lower()
    rounded_words += [w for w in ("billed", "rounded", "round_up", "minutes_billed") if w in txt]
check("usage API has no billed / rounded-up minutes anywhere", not rounded_words, rounded_words)
check("usage CSV has no rounded-minute column", "billed" not in c.get("/api/admin/usage/calls.csv?days=3650", headers=A).text.splitlines()[0].lower())
check("knowledge base API is closed to the company login", all(c.request(m, "/api/documents", headers=A).status_code in (404, 405) for m in ("GET", "POST")) and c.get("/api/documents", headers=O).status_code == 404)
check("knowledge base is reachable only with the ops key", c.get("/api/ops/documents", headers=A).status_code == 401 and c.get("/api/ops/documents", headers=O).status_code == 200)
check("conversation list and delete are gone for the company admin", c.get("/api/admin/conversations", headers=A).status_code in (404, 405)
      and c.delete("/api/admin/conversations", headers=A).status_code in (404, 405) and c.delete("/api/admin/conversations/x", headers=A).status_code in (404, 405))
st = c.get("/api/admin/conversations/stats", headers=A).json()
check("dashboard counts still work (numbers only)", set(st) == {"total", "escalated"} and all(isinstance(v, int) for v in st.values()), st)
print(f"\n{sum(res)}/{len(res)} checks passed", flush=True)
sys.exit(0 if all(res) else 1)

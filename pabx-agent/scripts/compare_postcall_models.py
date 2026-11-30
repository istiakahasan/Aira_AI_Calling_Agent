"""Read-only: run the post-call analysis on real finished calls with two models and print them side by side. Saves nothing."""
import json, sys, time, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, "/app")
from agent.config import GEMINI_API_KEY
from agent.db import get_connection
from agent import post_call as pc
from langchain_google_genai import ChatGoogleGenerativeAI

MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
with get_connection() as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT call_id, conversation_id, outcome, talk_seconds FROM calls WHERE status='finished' AND analysis_json IS NOT NULL "
                    "AND talk_seconds > 60 ORDER BY requested_at DESC LIMIT 6")
        calls = cur.fetchall()

tot = {m: [0, 0, 0.0] for m in MODELS}
for c in calls:
    text = pc._transcript(c["conversation_id"])
    print("=" * 100)
    print(f"call {c['call_id'][:8]}  {float(c['talk_seconds']):.0f}s  transcript {len(text)} chars  live outcome={c['outcome']}")
    for m in MODELS:
        kw = {"thinking_level": "minimal"} if "flash-lite" in m else {"temperature": 0, "thinking_budget": 0}
        llm = ChatGoogleGenerativeAI(model=m, api_key=GEMINI_API_KEY, max_retries=2, timeout=60.0, **kw)
        t0 = time.time()
        try:
            r = llm.with_structured_output(pc.CallAnalysis, include_raw=True).invoke(f"{pc.SYSTEM}\n\nTRANSCRIPT:\n{text}")
        except Exception as e:
            print(f"--- {m}: FAILED {e}"); continue
        dt = time.time() - t0
        a, raw = r.get("parsed"), r.get("raw")
        um = getattr(raw, "usage_metadata", None) or {}
        tot[m][0] += um.get("input_tokens", 0); tot[m][1] += um.get("output_tokens", 0); tot[m][2] += dt
        if a is None:
            print(f"--- {m}: NO PARSE {r.get('parsing_error')}"); continue
        print(f"--- {m}  ({dt:.1f}s, in {um.get('input_tokens')} out {um.get('output_tokens')})")
        print(f"  outcome={a.outcome} interest={a.interest} name={a.callee_name} callback={a.callback_time} quality={a.transcript_quality}")
        print(f"  summary_en: {a.summary_en}")
        print(f"  unanswered: {a.unanswered_questions}")
        print(f"  todos: {[ (t.priority, t.action) for t in a.todos]}")
print("=" * 100)
for m, (i, o, t) in tot.items():
    print(f"{m}: in {i} out {o} tokens, {t:.0f}s total")

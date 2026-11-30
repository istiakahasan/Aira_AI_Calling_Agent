"""What the COMPANY admin sees about calls: talk time (exact, never rounded up), outcomes, summaries, transcripts. Deliberately has NO money in it: no cost, no
tokens, no model names, no prices (those are in the ops API, which needs the super-admin key). Every column is listed explicitly, so a
new cost column added to the calls table later cannot leak through here. Test calls (our own checks) are left out: they are not billable.
"""
import csv
import io
from datetime import date, datetime, timedelta
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from agent.db import get_connection
from api.auth import require_admin

router = APIRouter(prefix="/admin/usage", tags=["usage"], dependencies=[Depends(require_admin)])

# talk time = the telephone company's record (Asterisk billsec) when we have it, else our own pickup-to-hangup timer
_SECS = "COALESCE(c.cdr_billsec, c.talk_seconds)"
_CALL_COLS = ("c.call_id, c.phone_number, c.contact_name, c.status, c.requested_at, c.ended_at, c.outcome, c.summary, c.todos, "
              f"c.is_test, IF(c.status = 'finished', {_SECS}, 0) AS secs")


def _q(sql: str, args: tuple = ()) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return [dict(r) for r in cur.fetchall()]


def _since(days: int) -> datetime:
    return datetime.utcnow() - timedelta(days=days)


def _f(v: Any) -> float:
    return float(v) if v is not None else 0.0


def _shape(r: Dict[str, Any]) -> Dict[str, Any]:
    secs = _f(r.get("secs"))
    return {"call_id": r["call_id"], "phone_number": r["phone_number"], "name": r["contact_name"], "status": r["status"],
            "requested_at": r["requested_at"], "ended_at": r["ended_at"], "outcome": r["outcome"],
            "talk_seconds": round(secs, 1), "summary": r["summary"], "todos": r["todos"], "is_test": bool(r.get("is_test"))}


@router.get("/summary")
def summary(days: int = Query(30, ge=1, le=3650)) -> Dict[str, Any]:
    rows = _q(f"SELECT c.status, COUNT(*) n, SUM({_SECS}) secs "
              "FROM calls c WHERE c.requested_at >= %s AND c.is_test = 0 GROUP BY c.status", (_since(days),))
    by = {r["status"]: r for r in rows}
    fin = by.get("finished")
    secs = _f(fin["secs"]) if fin else 0.0
    finished = int(fin["n"]) if fin else 0
    return {"days": days,
            "calls_placed": int(sum(r["n"] for r in rows)),
            "calls_connected": finished,
            "calls_not_answered": int(by["failed"]["n"]) if "failed" in by else 0,
            "talk_seconds": round(secs, 1), "talk_minutes": round(secs / 60, 2),
            "average_call_seconds": round(secs / finished, 1) if finished else 0.0}


@router.get("/daily")
def daily(days: int = Query(30, ge=1, le=365)) -> List[Dict[str, Any]]:
    rows = {str(r["d"]): r for r in _q(
        f"SELECT DATE(c.requested_at) d, COUNT(*) n, SUM(c.status = 'finished') finished, "
        f"SUM(IF(c.status = 'finished', {_SECS}, 0)) secs "
        "FROM calls c WHERE c.requested_at >= %s AND c.is_test = 0 GROUP BY DATE(c.requested_at)", (_since(days),))}
    out = []
    for i in range(days - 1, -1, -1):
        d = str((datetime.utcnow() - timedelta(days=i)).date())
        r = rows.get(d)
        out.append({"date": d, "calls": int(r["n"]) if r else 0, "connected": int(_f(r["finished"])) if r else 0,
                    "talk_seconds": round(_f(r["secs"]), 1) if r else 0.0, "talk_minutes": round(_f(r["secs"]) / 60, 2) if r else 0.0})
    return out


@router.get("/calls")
def list_calls(days: int = Query(30, ge=1, le=3650), limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
               include_test: bool = False) -> Dict[str, Any]:
    """Test calls (our own checks, to the test numbers) are hidden unless include_test=true; the totals/charts above never count them."""
    since, t = _since(days), 1 if include_test else 0
    total = _q("SELECT COUNT(*) n FROM calls c WHERE c.requested_at >= %s AND (c.is_test = 0 OR %s = 1)", (since, t))[0]["n"]
    rows = _q(f"SELECT {_CALL_COLS} FROM calls c WHERE c.requested_at >= %s AND (c.is_test = 0 OR %s = 1) "
              "ORDER BY c.requested_at DESC LIMIT %s OFFSET %s", (since, t, limit, offset))
    return {"total": int(total), "calls": [_shape(r) for r in rows]}


@router.get("/calls.csv")
def calls_csv(days: int = Query(30, ge=1, le=3650)):
    rows = [_shape(r) for r in _q(f"SELECT {_CALL_COLS} FROM calls c WHERE c.requested_at >= %s AND c.is_test = 0 "
                                  "ORDER BY c.requested_at DESC", (_since(days),))]
    cols = ["requested_at", "phone_number", "name", "status", "outcome", "talk_seconds", "summary"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow([(r.get(c) or "").replace("\n", " ") if isinstance(r.get(c), str) else r.get(c) for c in cols])
    return StreamingResponse(iter(["﻿" + buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="calls-{date.today()}.csv"'})


@router.get("/calls/{call_id}")
def call_detail(call_id: str, include_test: bool = False) -> Dict[str, Any]:
    rows = _q(f"SELECT {_CALL_COLS}, c.conversation_id FROM calls c WHERE c.call_id = %s AND (c.is_test = 0 OR %s = 1)",
              (call_id, 1 if include_test else 0))
    if not rows:
        raise HTTPException(404, "unknown call")
    transcript = _q("SELECT role, content, created_at FROM conversations WHERE conversation_id = %s AND role IN ('user', 'assistant') "
                    "ORDER BY id", (rows[0]["conversation_id"],))
    # internal instructions the bridge gives the agent are logged in the same table: the company must not see them
    transcript = [t for t in transcript if not (t["content"] or "").lstrip().startswith("[SYSTEM NOTE")]
    return {"call": _shape(rows[0]),
            "transcript": [{"role": "agent" if t["role"] == "assistant" else "caller", "text": t["content"], "at": t["created_at"]} for t in transcript]}

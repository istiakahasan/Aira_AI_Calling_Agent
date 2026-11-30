import React, { useEffect, useState, useCallback } from 'react';
import { API_BASE_URL, authFetch, getApiError } from './api';

const n0 = (v) => Number(v || 0).toLocaleString();
const small = { color: 'var(--text-muted)', fontSize: '0.85rem' };
// exact talk time, never rounded up: 12 min 45 s
const long = (secs) => {
  const s = Math.round(Number(secs) || 0);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return `${h ? `${h} h ` : ''}${h || m ? `${m} min ` : ''}${s % 60} s`;
};
const clock = (secs) => { const s = Math.round(Number(secs) || 0); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
const when = (s) => (s ? new Date(String(s).endsWith('Z') ? s : `${s}Z`).toLocaleString() : '-');

const OUTCOMES = {
  interested: 'Interested', not_interested: 'Not interested', call_later: 'Call later', do_not_call: 'Do not call',
  wrong_number: 'Wrong number', answered_questions: 'Answered questions', no_response: 'No response', technical_problem: 'Technical problem',
};
const STATUS = {
  finished: ['Connected', 'var(--success)'], failed: ['Not answered', 'var(--danger)'], lost: ['Interrupted', 'var(--danger)'],
  queued: ['In progress', 'var(--text-muted)'], answered: ['In progress', 'var(--text-muted)'],
};

function Kpi({ label, value, sub }) {
  return (
    <div className="glass-card" style={{ minWidth: 0 }}>
      <h3 style={{ color: 'var(--text-muted)', marginBottom: 8, fontSize: '0.9rem' }}>{label}</h3>
      <div style={{ fontSize: '2rem', fontWeight: 'bold' }}>{value}</div>
      {sub && <div style={small}>{sub}</div>}
    </div>
  );
}

export default function UsageView() {
  const [days, setDays] = useState(30);
  const [includeTest, setIncludeTest] = useState(false);
  const [summary, setSummary] = useState(null);
  const [daily, setDaily] = useState([]);
  const [calls, setCalls] = useState([]);
  const [total, setTotal] = useState(0);
  const [open, setOpen] = useState(null);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const get = async (path) => {
    const r = await authFetch(`${API_BASE_URL}/admin/usage/${path}`);
    if (!r.ok) throw new Error(await getApiError(r));
    return r.json();
  };

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [s, d, c] = await Promise.all([get(`summary?days=${days}`), get(`daily?days=${days}`), get(`calls?days=${days}&limit=100&include_test=${includeTest}`)]);
      setSummary(s);
      setDaily(d);
      setCalls(c.calls);
      setTotal(c.total);
      setOpen(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [days, includeTest]);

  useEffect(() => { load(); }, [load]);

  const more = async () => {
    try {
      const c = await get(`calls?days=${days}&limit=100&offset=${calls.length}&include_test=${includeTest}`);
      setCalls((cs) => [...cs, ...c.calls]);
    } catch (e) { setError(e.message); }
  };

  const toggle = async (id) => {
    if (open === id) { setOpen(null); return; }
    setOpen(id);
    setDetail(null);
    try { setDetail(await get(`calls/${id}?include_test=${includeTest}`)); } catch (e) { setDetail({ error: e.message }); }
  };

  const exportCsv = async () => {
    const r = await authFetch(`${API_BASE_URL}/admin/usage/calls.csv?days=${days}`);
    if (!r.ok) { setError(await getApiError(r)); return; }
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement('a');
    a.href = url;
    a.download = `calls-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const maxMin = Math.max(1, ...daily.map((d) => d.talk_seconds));

  return (
    <div className="fade-in">
      <div className="page-header">
        <h1 className="page-title">Calls & Usage</h1>
        <p className="page-subtitle">Every call, how long it lasted, what was said and what to follow up</p>
      </div>

      <div className="glass-card" style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'center', marginBottom: 16 }}>
        <label>Period&nbsp;
          <select className="input-field" value={days} onChange={(e) => setDays(Number(e.target.value))} style={{ width: 'auto', display: 'inline-block' }}>
            {[1, 7, 30, 90, 365].map((d) => <option key={d} value={d}>{d === 1 ? 'Today (24h)' : `Last ${d} days`}</option>)}
          </select>
        </label>
        <label title="Our own checks and your test numbers. They are never counted in the totals above.">
          <input type="checkbox" checked={includeTest} onChange={(e) => setIncludeTest(e.target.checked)} /> Show test calls in the list
        </label>
        <button className="btn btn-primary" onClick={load}>{loading ? 'Loading...' : 'Refresh'}</button>
        <button className="btn btn-outline" onClick={exportCsv}>Export calls CSV</button>
      </div>

      {error && <div className="glass-card" style={{ color: 'var(--danger)', marginBottom: 16 }}>{error}</div>}

      {summary && (
        <div className="dashboard-grid">
          <Kpi label="Talk time" value={long(summary.talk_seconds)} sub="exact time on the phone, all connected calls" />
          <Kpi label="Calls connected" value={n0(summary.calls_connected)} sub={`${n0(summary.calls_placed)} placed · ${n0(summary.calls_not_answered)} not answered`} />
          <Kpi label="Average call length" value={clock(summary.average_call_seconds)} sub="minutes:seconds" />
        </div>
      )}

      <div className="glass-card" style={{ marginTop: 24 }}>
        <h3 style={{ marginBottom: 12 }}>Talk time by day</h3>
        <div className="table-container"><table>
          <thead><tr><th>Date</th><th>Calls</th><th>Connected</th><th>Talk time</th><th style={{ width: '40%' }}></th></tr></thead>
          <tbody>
            {daily.filter((d) => d.calls).reverse().map((d) => (
              <tr key={d.date}>
                <td>{d.date}</td><td>{d.calls}</td><td>{d.connected}</td><td>{long(d.talk_seconds)}</td>
                <td><div style={{ height: 10, borderRadius: 5, background: 'var(--accent-gradient)', width: `${Math.max(2, (d.talk_seconds / maxMin) * 100)}%` }} /></td>
              </tr>
            ))}
            {!daily.some((d) => d.calls) && <tr><td colSpan={5} style={small}>No calls in this period.</td></tr>}
          </tbody>
        </table></div>
      </div>

      <div className="glass-card" style={{ marginTop: 24 }}>
        <h3 style={{ marginBottom: 12 }}>Calls <span style={small}>({n0(total)} in this period)</span></h3>
        <div className="table-container"><table>
          <thead><tr><th>Time</th><th>Number</th><th>Name</th><th>Status</th><th>Outcome</th><th>Talk time</th></tr></thead>
          <tbody>
            {calls.map((c) => {
              const [label, color] = STATUS[c.status] || [c.status, 'var(--text-muted)'];
              return (
                <React.Fragment key={c.call_id}>
                  <tr onClick={() => toggle(c.call_id)} style={{ cursor: 'pointer' }}>
                    <td>{when(c.requested_at)}</td>
                    <td>{c.phone_number} {c.is_test ? <span className="badge" style={{ marginLeft: 6 }}>test</span> : null}</td>
                    <td>{c.name || '-'}</td>
                    <td><span className="badge" style={{ color }}>{label}</span></td>
                    <td>{OUTCOMES[c.outcome] || c.outcome || '-'}</td>
                    <td>{c.status === 'finished' ? clock(c.talk_seconds) : '-'}</td>
                  </tr>
                  {open === c.call_id && (
                    <tr><td colSpan={6} style={{ background: 'var(--bg-card-hover)' }}>
                      {!detail ? 'Loading...' : detail.error ? <span style={{ color: 'var(--danger)' }}>{detail.error}</span> : (
                        <div>
                          {detail.call.summary
                            ? <div style={{ whiteSpace: 'pre-line' }}><b>Summary</b><br />{detail.call.summary}</div>
                            : <div style={small}>{c.status === 'finished' ? 'No summary for this call.' : 'This call was not connected.'}</div>}
                          {(() => {
                            let t = [];
                            try { t = JSON.parse(detail.call.todos || '[]'); } catch (e) { /* ignore */ }
                            return t.length > 0 && (
                              <div style={{ marginTop: 8 }}><b>To follow up</b>
                                <ul style={{ margin: '4px 0 0 18px' }}>{t.map((x, i) => <li key={i}>[{x.priority}] {x.action}{x.due ? ` (by ${x.due})` : ''}</li>)}</ul>
                              </div>
                            );
                          })()}
                          {detail.transcript.length > 0 && (
                            <div style={{ marginTop: 8 }}><b>Conversation</b>
                              <div style={{ ...small, marginBottom: 4 }}>Written by speech recognition, so the caller's lines can contain mistakes.</div>
                              {detail.transcript.map((m, i) => (
                                <div key={i} style={{ marginBottom: 2 }}><b style={{ color: m.role === 'agent' ? 'var(--primary-light)' : 'var(--text-muted)' }}>{m.role === 'agent' ? 'Agent' : 'Caller'}:</b> {m.text}</div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </td></tr>
                  )}
                </React.Fragment>
              );
            })}
            {calls.length === 0 && <tr><td colSpan={6} style={small}>No calls in this period.</td></tr>}
          </tbody>
        </table></div>
        {calls.length < total && <button className="btn btn-outline" style={{ marginTop: 12 }} onClick={more}>Show more ({total - calls.length} left)</button>}
      </div>
    </div>
  );
}

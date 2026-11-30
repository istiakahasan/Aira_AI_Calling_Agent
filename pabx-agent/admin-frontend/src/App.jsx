import React, { useState, useEffect } from 'react';
import { LayoutDashboard, Users, FileText, Send, Database, AlertCircle, CheckCircle, BarChart3, Settings, X, PhoneCall } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

import { API_BASE_URL, TOKEN_KEY, authFetch, getApiError } from './api';
import UsageView from './Usage';
import DialerView from './Dialer';
import LoginView from './Login';

export default function App() {
  const [authed, setAuthed] = useState(!!localStorage.getItem(TOKEN_KEY));
  const [activeTab, setActiveTab] = useState('dashboard');

  if (!authed) return <LoginView onLogin={() => setAuthed(true)} />;
  const logout = () => { localStorage.removeItem(TOKEN_KEY); setAuthed(false); };

  return (
    <div className="app-container">
      <Sidebar activeTab={activeTab} setActiveTab={setActiveTab} onLogout={logout} />
      <main className="main-content">
        {activeTab === 'dashboard' && <DashboardView />}
        {activeTab === 'dialer' && <DialerView />}
        {activeTab === 'leads' && <LeadsView />}
        {activeTab === 'usage' && <UsageView />}
        {activeTab === 'settings' && <SettingsView />}
      </main>
    </div>
  );
}

function Sidebar({ activeTab, setActiveTab, onLogout }) {
  const navItems = [
    { id: 'dashboard', label: 'Dashboard', icon: <LayoutDashboard size={20} /> },
    { id: 'dialer', label: 'Make Calls', icon: <PhoneCall size={20} /> },
    { id: 'leads', label: 'Collected Leads', icon: <Users size={20} /> },
    { id: 'usage', label: 'Calls & Usage', icon: <BarChart3 size={20} /> },
    { id: 'settings', label: 'Settings', icon: <Settings size={20} /> },
  ];

  return (
    <div className="sidebar">
      <div className="brand">
        <img src="/logo.png" alt="upay Logo" className="brand-logo" />
        <span className="brand-text">Admin</span>
      </div>
      <div className="nav-menu">
        {navItems.map((item) => (
          <div
            key={item.id}
            className={`nav-item ${activeTab === item.id ? 'active' : ''}`}
            onClick={() => setActiveTab(item.id)}
          >
            {item.icon}
            <span>{item.label}</span>
          </div>
        ))}
        <div className="nav-item" onClick={onLogout} style={{ marginTop: 24 }}>
          <X size={20} />
          <span>Log out</span>
        </div>
      </div>
    </div>
  );
}

function DashboardView() {
  const [stats, setStats] = useState({ total: 0, escalated: 0 });

  useEffect(() => {
    authFetch(`${API_BASE_URL}/admin/conversations/stats`)
      .then(res => res.json())
      .then(data => setStats(data))
      .catch(err => console.error("Failed to fetch conversation counts", err));
  }, []);

  return (
    <div className="fade-in">
      <div className="page-header">
        <h1 className="page-title">Dashboard</h1>
        <p className="page-subtitle">Overview of chat interactions and state</p>
      </div>

      <div className="dashboard-grid">
        <div className="glass-card">
          <h3 style={{ color: 'var(--text-muted)', marginBottom: '8px', fontSize: '0.9rem' }}>Total Conversations</h3>
          <div style={{ fontSize: '2.5rem', fontWeight: 'bold' }}>{stats.total}</div>
        </div>
        <div className="glass-card">
          <h3 style={{ color: 'var(--text-muted)', marginBottom: '8px', fontSize: '0.9rem' }}>Escalated to Human</h3>
          <div style={{ fontSize: '2.5rem', fontWeight: 'bold', color: 'var(--danger)' }}>{stats.escalated}</div>
        </div>
      </div>
    </div>
  );
}

function LeadsView() {
  const [leads, setLeads] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    authFetch(`${API_BASE_URL}/admin/collected_data`)
      .then(res => res.json())
      .then(data => {
        setLeads(data);
        setLoading(false);
      });
  }, []);

  const getPivotedData = () => {
    const sessionMap = {};
    const exactColumns = [
      'Type',
      'Name',
      'Designation',
      'Company Name & Address',
      'Mobile',
      'Email',
      'Trade License',
      'NID',
      'Passport Size Photo',
      'Masking Name',
      'Temporary Password'
    ];
    
    leads.forEach(lead => {
      if (!sessionMap[lead.session_id]) {
        sessionMap[lead.session_id] = { session_id: lead.session_id, last_collected: lead.created_at };
      }
      sessionMap[lead.session_id][lead.key] = lead.value;
      if (new Date(lead.created_at) > new Date(sessionMap[lead.session_id].last_collected)) {
        sessionMap[lead.session_id].last_collected = lead.created_at;
      }
    });

    const rows = Object.values(sessionMap).sort((a, b) => new Date(b.last_collected) - new Date(a.last_collected));
    
    return { columns: exactColumns, rows };
  };

  const { columns, rows } = getPivotedData();

  const renderCell = (value) => {
    if (!value) return <span style={{color: 'var(--text-muted)'}}>-</span>;
    if (value.startsWith('http')) {
      return <a href={value} target="_blank" rel="noopener noreferrer" style={{color: 'var(--primary-light)', textDecoration: 'underline'}}>View Document</a>;
    }
    return value;
  };

  return (
    <div className="fade-in">
      <div className="page-header">
        <h1 className="page-title">Collected Leads</h1>
        <p className="page-subtitle">Data gathered during lead generation flows</p>
      </div>

      <div className="glass-card table-container">
        {loading ? (
          <p style={{ color: 'var(--text-muted)' }}>Loading...</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Session ID</th>
                {columns.map(col => (
                  <th key={col}>{col}</th>
                ))}
                <th>Last Collected</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, idx) => (
                <tr key={idx}>
                  <td style={{ fontFamily: 'monospace', fontSize: '0.8rem' }}>{row.session_id.substring(0, 13)}...</td>
                  {columns.map(col => (
                    <td key={col}>{renderCell(row[col])}</td>
                  ))}
                  <td style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                    {new Date(row.last_collected).toLocaleString()}
                  </td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={columns.length + 2} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>No collected leads found.</td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function SettingsView() {
  const [language, setLanguage] = useState('Bengali');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    authFetch(`${API_BASE_URL}/admin/settings`)
      .then(res => res.json())
      .then(data => {
        if (data && data.agent_language) {
          setLanguage(data.agent_language);
        }
      })
      .catch(err => console.error("Failed to fetch settings", err));
  }, []);

  const handleSave = async () => {
    setSaving(true);
    setMessage(null);
    try {
      const res = await authFetch(`${API_BASE_URL}/admin/settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key: 'agent_language', value: language })
      });
      if (!res.ok) throw new Error(await getApiError(res));
      setMessage({ type: 'success', text: 'Language updated successfully!' });
    } catch (err) {
      console.error(err);
      setMessage({ type: 'error', text: `Failed to update language: ${err.message}` });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fade-in">
      <div className="page-header">
        <h1 className="page-title">Settings</h1>
        <p className="page-subtitle">Configure global agent behavior</p>
      </div>

      <div className="glass-card" style={{ maxWidth: '600px' }}>
        <h3 style={{ marginBottom: '24px', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Settings size={20} color="var(--primary-light)" />
          Agent Language configuration
        </h3>
        
        <div className="input-group">
          <label>Agent Spoken & Written Language</label>
          <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '12px' }}>
            This controls the language the agent uses to reply in text chat and speak in live voice calls.
          </p>
          <select 
            className="input-field"
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            style={{ width: '100%', marginBottom: '20px', padding: '10px', borderRadius: '8px', border: '1px solid var(--glass-border)', background: 'rgba(0,0,0,0.2)', color: 'white' }}
          >
            <option value="Bengali">Bengali</option>
            <option value="English">English</option>
            <option value="Spanish">Spanish</option>
            <option value="Portuguese">Portuguese</option>
          </select>
        </div>

        {message && (
          <div style={{ 
            padding: '12px', 
            borderRadius: '8px',
            marginBottom: '20px',
            background: message.type === 'success' ? 'rgba(16, 185, 129, 0.1)' : 'rgba(239, 68, 68, 0.1)',
            color: message.type === 'success' ? 'var(--success)' : 'var(--danger)',
            display: 'flex', alignItems: 'center', gap: '8px'
          }}>
            {message.type === 'success' ? <CheckCircle size={18} /> : <AlertCircle size={18} />}
            {message.text}
          </div>
        )}

        <button 
          className="btn" 
          onClick={handleSave} 
          disabled={saving}
          style={{ background: 'var(--primary)', color: 'white' }}
        >
          {saving ? 'Saving...' : 'Save Settings'}
        </button>
      </div>
    </div>
  );
}

import React, { useState, useEffect } from 'react';
import './App.css';

import UploadForm        from './components/UploadForm';
import SummaryPanel      from './components/SummaryPanel';
import ValidationTab     from './components/ValidationTab';
import SecurityTab       from './components/SecurityTab';
import EnvTab            from './components/EnvTab';
import CompareTab        from './components/CompareTab';
import InsightsTab       from './components/InsightsTab';
import DeploymentTab     from './components/DeploymentTab';
import ProtocolTab       from './components/ProtocolTab';
import GitHubRepoManager from './components/GitHubRepoManager';

const ALL_TABS = [
  { id: 'validation',   label: 'Validation'     },
  { id: 'security',     label: 'Security'        },
  { id: 'environments', label: 'Environments'    },
  { id: 'compare',      label: 'Config Compare'  },
  { id: 'protocol',     label: 'Protocol'        },
  { id: 'insights',     label: 'Insights'        },
  { id: 'deployment',   label: 'Deployment'      },
];

const API_URL = 'http://localhost:8001/validate';

const ENV_ORDER = ['dev', 'sit', 'uat', 'prod'];

/** Security &amp; Governance banner — auto-populated from security warnings, missing configs, protocol violations */
function GovernanceBanner({ vr, protocolCheck }) {
  const items = [];

  // Password / security issues — severity mirrors backend ENV_SECURITY_POLICY
  // FAIL (SIT/UAT exposure) → error (red); WARN (DEV/PROD) → warning (yellow)
  (vr.global.security_warnings || []).forEach(w => {
    items.push({
      severity: w.severity !== 'WARN' ? 'error' : 'warning',
      msg: `Password exposed in config: ${w.property_name} — ${w.issue}`,
    });
  });

  // Missing tokens per environment
  ENV_ORDER.forEach(env => {
    const envData = vr.environments?.[env];
    if (envData?.missing?.length > 0) {
      items.push({
        severity: 'warning',
        msg: `${env.toUpperCase()}: ${envData.missing.length} missing token config(s)`,
      });
    }
    if (envData?.invalid_values?.length > 0) {
      items.push({
        severity: 'warning',
        msg: `${env.toUpperCase()}: ${envData.invalid_values.length} empty config value(s)`,
      });
    }
  });

  // Invalid (undeclared) tokens
  if (vr.global.invalid_tokens?.length > 0) {
    items.push({
      severity: 'error',
      msg: `${vr.global.invalid_tokens.length} token(s) not declared in SUBSTVAR`,
    });
  }

  // Protocol violations
  (protocolCheck?.protocol_violations || []).forEach(v => {
    items.push({
      severity: 'warning',
      msg: `Protocol mismatch: ${v.token_name} — ${v.issue}`,
    });
  });

  if (items.length === 0) return null;

  return (
    <div className="attention-section">
      <div className="attention-title">⚠️ Security &amp; Governance Warnings</div>
      <div className="attention-items">
        {items.map((item, i) => (
          <div key={i} className={`attention-item attention-${item.severity}`}>
            {item.severity === 'error' ? '🔴' : '🟡'} {item.msg}
          </div>
        ))}
      </div>
    </div>
  );
}

/* ── Guide modal — step-by-step usage ───────────────────────────────────── */
function GuideModal({ onClose }) {
  return (
    <div className="modal-overlay-center" onClick={onClose}>
      <div className="modal-box-sm" onClick={e => e.stopPropagation()}>
        <div className="modal-sm-header">
          <span className="modal-sm-title">📖 Usage Guide</span>
          <button className="modal-close-btn" onClick={onClose}>✕ Close</button>
        </div>
        <div className="modal-sm-body">
          <h3>How to use this tool</h3>
          <ol>
            <li><strong>Upload</strong> your BWCE project ZIP file using the file picker.</li>
            <li>Optionally enable <strong>Compare Configs</strong> to include the cross-environment diff view.</li>
            <li>Click <strong>Validate</strong> and wait for the analysis to complete.</li>
            <li>
              Review the results across all tabs:
              <ul style={{ listStyle: 'disc', paddingLeft: 18, marginTop: 6 }}>
                <li><strong>Validation</strong> — module properties &amp; tokenization</li>
                <li><strong>Security</strong> — password and secret exposure</li>
                <li><strong>Protocol</strong> — source/target integration flow</li>
                <li><strong>Environments</strong> — per-env config status</li>
                <li><strong>Insights</strong> — unused module properties</li>
                <li><strong>Compare Config</strong> — cross-environment value differences</li>
                <li><strong>Deployment</strong> — readiness checklist</li>
              </ul>
            </li>
            <li>Fix any identified issues in your project code or config files.</li>
            <li>Re-upload and re-run validation to confirm full compliance.</li>
          </ol>
          <h3>Tips</h3>
          <ol>
            <li>The <strong>Security &amp; Governance Warnings</strong> banner summarises critical issues at a glance.</li>
            <li>The <strong>Protocol tab</strong> shows detected source → target integration flow with evidence layers.</li>
            <li>Use <strong>Show only differences</strong> in the Compare view to quickly spot environment drift.</li>
          </ol>
        </div>
      </div>
    </div>
  );
}

/* ── Description modal — one-line tab reference ──────────────────────────── */
function DescriptionModal({ onClose }) {
  const tabs = [
    { name: 'Validation',      desc: 'Checks module properties for correctness and tokenization compliance across all environments.' },
    { name: 'Security',        desc: 'Detects password and secret exposure; flags environment-level policy violations.' },
    { name: 'Protocol',        desc: 'Identifies the integration source and target protocols using multi-layer evidence inference.' },
    { name: 'Environments',    desc: 'Shows per-environment configuration status including missing and empty-value tokens.' },
    { name: 'Compare Config',  desc: 'Side-by-side comparison of token values across DEV / SIT / UAT / PROD environments.' },
    { name: 'Insights',        desc: 'Highlights unused module properties that exist in SUBSTVAR but are never referenced.' },
    { name: 'Deployment',      desc: 'Shows deployment readiness status and a step-by-step checklist based on validation results.' },
  ];
  return (
    <div className="modal-overlay-center" onClick={onClose}>
      <div className="modal-box-sm" onClick={e => e.stopPropagation()}>
        <div className="modal-sm-header">
          <span className="modal-sm-title">ℹ️ Tab Descriptions</span>
          <button className="modal-close-btn" onClick={onClose}>✕ Close</button>
        </div>
        <div className="modal-sm-body">
          <h3>What each tab does</h3>
          <ul className="tab-desc-list">
            {tabs.map(t => (
              <li key={t.name}>
                <span className="tab-desc-name">{t.name}</span>
                <span className="tab-desc-text">{t.desc}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

export default function App() {
  const [currentView,    setCurrentView]    = useState('validator');
  const [report,         setReport]         = useState(null);
  const [loading,        setLoading]        = useState(false);
  const [error,          setError]          = useState(null);
  const [activeTab,      setActiveTab]      = useState('validation');
  const [compareEnabled, setCompareEnabled] = useState(false);
  const [theme,          setTheme]          = useState('dark');
  const [guideOpen,      setGuideOpen]      = useState(false);
  const [descOpen,       setDescOpen]       = useState(false);

  // Apply data-theme to <html> so CSS variables cascade to body and all children
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  const handleValidate = async ({ file, compareConfigs }) => {
    setLoading(true);
    setError(null);
    setReport(null);
    setCompareEnabled(compareConfigs);

    const formData = new FormData();
    formData.append('file', file);
    formData.append('compare_configs', String(compareConfigs));

    try {
      const res  = await fetch(API_URL, { method: 'POST', body: formData });
      const data = await res.json();

      if (!res.ok) {
        setError(data.detail || 'Validation failed. Please check the file and retry.');
      } else {
        setReport(data);
        setActiveTab('validation');
      }
    } catch (err) {
      console.error('Validation error:', err);

      setError(
        `Validation failed: ${err.message}`
      );
    } finally {
      setLoading(false);
    }
  };

  const visibleTabs = ALL_TABS.filter(t => {
    if (t.id === 'compare') return compareEnabled;
    return true;
  });

  const vr            = report?.validation_result;
  const protocolCheck = report?.protocol_check;

  return (
    <div className="app">
      {/* ── Page header ───────────────────────────────────────────────────── */}
      <div className="header">
        <div className="header-brand">
          <div className="header-text">
            <h1>Integration Config Validation Engine (Github Integration)</h1>
            <p>Upload a BWCE project ZIP to validate token governance across all deployment environments</p>
          </div>
        </div>
        <div className="header-actions">
          <button
            className="btn-icon"
            title="Usage Guide"
            onClick={() => setGuideOpen(true)}
          >?</button>
          <button
            className="btn-icon"
            title="Tab Descriptions"
            onClick={() => setDescOpen(true)}
          >ℹ️</button>
          <button
            className="btn-icon"
            title={theme === 'dark' ? 'Switch to Light theme' : 'Switch to Dark theme'}
            onClick={() => setTheme(t => t === 'dark' ? 'light' : 'dark')}
          >{theme === 'dark' ? '🌙' : '☀️'}</button>
        </div>
      </div>

      {/* ── Guide modal ────────────────────────────────────────────────────── */}
      {guideOpen && <GuideModal onClose={() => setGuideOpen(false)} />}

      {/* ── Description modal ─────────────────────────────────────────────── */}
      {descOpen && <DescriptionModal onClose={() => setDescOpen(false)} />}

      {/* ── Top-level view navigation ─────────────────────────────────────── */}
      <nav className="view-nav" aria-label="Application sections">
        <button
          className={`view-nav-btn${currentView === 'validator' ? ' active' : ''}`}
          onClick={() => setCurrentView('validator')}
        >
          ZIP Validator
        </button>
        <button
          className={`view-nav-btn${currentView === 'github' ? ' active' : ''}`}
          onClick={() => setCurrentView('github')}
        >
          GitHub Repository Manager
        </button>
      </nav>

      {/* ── ZIP Validator view (existing — unchanged) ─────────────────────── */}
      {currentView === 'validator' && (
        <>
          {/* ── Upload form ──────────────────────────────────────────────── */}
          <UploadForm onSubmit={handleValidate} loading={loading} />

          {/* ── Error banner ─────────────────────────────────────────────── */}
          {error && <div className="error-banner">{error}</div>}

          {/* ── Loading indicator ────────────────────────────────────────── */}
          {loading && <p className="loading-msg">⏳ Running validation…</p>}

          {/* ── Results ──────────────────────────────────────────────────── */}
          {report && vr && (
            <div className="animate-in">
              <SummaryPanel summary={vr.summary} />

              {/* Security & Governance banner — appears between summary and tabs */}
              <GovernanceBanner vr={vr} protocolCheck={protocolCheck} />

              <div className="tabs">
                <div className="tab-nav" role="tablist">
                  {visibleTabs.map(t => (
                    <button
                      key={t.id}
                      role="tab"
                      aria-selected={activeTab === t.id}
                      className={`tab-btn${activeTab === t.id ? ' active' : ''}`}
                      onClick={() => setActiveTab(t.id)}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>

                {/* ── Tab panels ─────────────────────────────────────────── */}
                {activeTab === 'validation' && (
                  <ValidationTab global={vr.global} />
                )}
                {activeTab === 'security' && (
                  <SecurityTab global={vr.global} />
                )}
                {activeTab === 'environments' && (
                  <EnvTab environments={vr.environments} summary={vr.summary} />
                )}
                {activeTab === 'compare' && compareEnabled && (
                  <CompareTab
                    mismatches={vr.env_mismatch_summary || []}
                    envConfig={report.env_config || {}}
                  />
                )}
                {activeTab === 'protocol' && (
                  <ProtocolTab
                    protocolCheck={protocolCheck}
                    processActivities={report.process_activities}
                  />
                )}
                {activeTab === 'insights' && (
                  <InsightsTab
                    unusedTokens={vr.global.unused_tokens}
                    totalSubstvar={report.substvar_tokens?.length ?? 0}
                  />
                )}
                {activeTab === 'deployment' && (
                  <DeploymentTab
                    guidance={report.deployment_guidance}
                    passed={vr.summary.validation_passed}
                    status={vr.summary.overall_status}
                  />
                )}
              </div>
            </div>
          )}
        </>
      )}

      {/* ── GitHub Repository Manager view (new) ─────────────────────────── */}
      {currentView === 'github' && <GitHubRepoManager />}

    </div>
  );
}

import React from 'react';

const STAT_CARDS = [
  {
    key:        'total',
    label:      'Total Module Properties',
    icon:       '📦',
    colorClass: 'sc-blue',
    getValue:   s => s.valid_token_count + s.invalid_token_count,
  },
  {
    key:        'valid',
    label:      'Valid Module Properties',
    icon:       '✅',
    colorClass: 'sc-green',
    getValue:   s => s.valid_token_count,
  },
  {
    key:        'invalid',
    label:      'Invalid Module Properties',
    icon:       '❌',
    colorClass: 'sc-red',
    getValue:   s => s.invalid_token_count,
  },
  {
    key:        'tokenize',
    label:      'Should Tokenize',
    icon:       '🔁',
    colorClass: 'sc-purple',
    getValue:   s => s.should_be_tokenized_count,
  },
  {
    key:        'security',
    label:      'Security Warnings',
    icon:       '⚠️',
    colorClass: 'sc-orange',
    getValue:   s => s.security_warnings_count,
  },
  {
    key:        'unused',
    label:      'Unused Module Properties',
    icon:       '🧠',
    colorClass: 'sc-gray',
    getValue:   s => s.unused_token_count,
  },
];

export default function SummaryPanel({ summary }) {
  // Use the 3-state overall_status when present (backend v2+),
  // fall back to the boolean validation_passed for backward compatibility.
  const status = summary.overall_status
    || (summary.validation_passed ? 'PASS' : 'FAIL');

  const statusClass =
    status === 'PASS' ? 'status-pass' :
    status === 'WARN' ? 'status-warn' :
                        'status-fail';

  const statusText =
    status === 'PASS' ? '✓  PASS' :
    status === 'WARN' ? '⚠  WARN' :
                        '✗  FAIL';

  const glowStyle =
    status === 'PASS' ? { textShadow: '0 0 28px rgba(34,197,94,.45)'  } :
    status === 'WARN' ? { textShadow: '0 0 28px rgba(245,158,11,.45)' } :
                        { textShadow: '0 0 28px rgba(239,68,68,.45)'  };

  return (
    <div className="card summary-card" style={{ marginTop: 22 }}>
      {/* Status row */}
      <div className="summary-status-row">
        <div>
          <div className="summary-status-label">OVERALL STATUS</div>
          <div className={`summary-status-value ${statusClass}`} style={glowStyle}>
            {statusText}
          </div>
        </div>
        <div className="summary-meta">
          {summary.substvar_token_count}&nbsp;SUBSTVAR
          &nbsp;·&nbsp;
          {summary.total_process_tokens}&nbsp;process
          &nbsp;·&nbsp;
          {summary.total_resource_tokens}&nbsp;resource
        </div>
      </div>

      {/* Stat cards */}
      <div className="stat-cards-row">
        {STAT_CARDS.map(({ key, label, icon, colorClass, getValue }) => (
          <div key={key} className={`stat-card ${colorClass}`}>
            <div className="stat-card-icon">{icon}</div>
            <div className="stat-card-value">{getValue(summary)}</div>
            <div className="stat-card-label">{label}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

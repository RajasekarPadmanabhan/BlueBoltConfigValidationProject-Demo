import React, { useState } from 'react';

const ENV_ORDER = ['dev', 'sit', 'uat', 'prod'];

/**
 * Single environment card.
 * Shows PASS/FAIL tag, counts, missing tokens, empty-value tokens,
 * and a collapsible matched list.
 */
function EnvCard({ env, data, summaryEnv }) {
  const [showMatched, setShowMatched] = useState(false);
  const passed = summaryEnv?.passed ?? false;

  return (
    <div className="env-card" data-env={env}>
      {/* Card header */}
      <div className="env-card-header">
        <h4>{env.toUpperCase()}</h4>
        <span className={passed ? 'tag tag-pass' : 'tag tag-fail'}>
          {passed ? 'CONFIG PASS' : 'CONFIG FAIL'}
        </span>
      </div>

      {/* Structured counts */}
      <div className="env-counts">
        <div className="env-count-item">
          <span className="env-count-num" style={{ color: 'var(--pass-color)' }}>
            {summaryEnv?.matched_count ?? 0}
          </span>
          <span className="env-count-lbl">Matched</span>
        </div>
        <div className="env-count-item">
          <span className="env-count-num" style={{ color: (summaryEnv?.missing_count ?? 0) > 0 ? 'var(--fail-color)' : 'var(--text-muted)' }}>
            {summaryEnv?.missing_count ?? 0}
          </span>
          <span className="env-count-lbl">Missing</span>
        </div>
        <div className="env-count-item">
          <span className="env-count-num" style={{ color: (summaryEnv?.invalid_count ?? 0) > 0 ? 'var(--warn-color)' : 'var(--text-muted)' }}>
            {summaryEnv?.invalid_count ?? 0}
          </span>
          <span className="env-count-lbl">Invalid</span>
        </div>
      </div>

      {/* Missing tokens */}
      {data.missing.length > 0 && (
        <>
          <div className="sub-label sub-label-fail">Missing</div>
          <ul className="item-list">
            {data.missing.map((t, i) => <li key={i}>{t}</li>)}
          </ul>
        </>
      )}

      {/* Empty / invalid values */}
      {data.invalid_values.length > 0 && (
        <>
          <div className="sub-label sub-label-fail" style={{ marginTop: data.missing.length ? 10 : 0 }}>
            Empty Values
          </div>
          <ul className="item-list">
            {data.invalid_values.map((iv, i) => <li key={i}>{iv.token_name}</li>)}
          </ul>
        </>
      )}

      {/* Matched (collapsible — can be long) */}
      {data.matched.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <div
            style={{
              display:        'flex',
              alignItems:     'center',
              justifyContent: 'space-between',
            }}
          >
            <div className="sub-label sub-label-pass" style={{ marginBottom: 0, marginTop: 0 }}>
              Matched ({data.matched.length})
            </div>
            <button
              className="btn btn-ghost"
              style={{ padding: '3px 10px', fontSize: 11 }}
              onClick={() => setShowMatched(v => !v)}
            >
              {showMatched ? 'Hide' : 'Show'}
            </button>
          </div>
          {showMatched && (
            <ul className="item-list" style={{ marginTop: 4 }}>
              {data.matched.map((t, i) => <li key={i}>{t}</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/**
 * EnvTab
 * Renders one card per environment (dev / sit / uat / prod).
 *
 * Props:
 *   environments — validation_result.environments
 *   summary      — validation_result.summary  (for per-env counts + passed flag)
 */
export default function EnvTab({ environments, summary }) {
  const envs = ENV_ORDER.filter(e => environments[e]);

  return (
    <div>
      <p style={{ fontSize: 12, color: '#999', marginBottom: 16 }}>
        Each environment is validated independently against its own ConfigMap.
        <strong> CONFIG PASS</strong> means all non-secret tokens are present and non-empty.
        <strong> CONFIG FAIL</strong> means one or more tokens are missing or have an empty value.
        Security governance (Fortanix / secret management) is reported separately in the Security tab.
      </p>
      <div className="env-grid">
        {envs.map(env => (
          <EnvCard
            key={env}
            env={env}
            data={environments[env]}
            summaryEnv={summary.environments?.[env]}
          />
        ))}
      </div>
    </div>
  );
}

import React, { useState, useCallback } from 'react';

const ENV_ORDER  = ['dev', 'sit', 'uat', 'prod'];
const ENV_LABELS = { dev: 'DEV', sit: 'SIT', uat: 'UAT', prod: 'PROD' };
const ENV_COLORS = { dev: '#60a5fa', sit: '#c084fc', uat: '#fbbf24', prod: '#34d399' };

/**
 * Determine the highlight class for a single cell value.
 *
 *  same      → all envs that have a value agree
 *  different → values diverge across envs
 *  missing   → this env has no value for the key
 */
function cellHighlight(key, env, envs, envConfig) {
  const val = (envConfig[env] || {})[key];
  if (val === undefined || val === null || val === '') return 'missing';

  const populated = envs
    .map(e => (envConfig[e] || {})[key])
    .filter(v => v !== undefined && v !== null && v !== '');

  const unique = new Set(populated);
  if (unique.size === 1 && populated.length === envs.length) return 'same';
  return 'different';
}

/** Full-screen YAML diff modal */
function YamlModal({ envConfig, mismatches, onClose }) {
  const [showOnlyDiffs, setShowOnlyDiffs] = useState(true);

  const envs = ENV_ORDER.filter(e => envConfig[e] && Object.keys(envConfig[e]).length > 0);

  // Keys belonging to Kubernetes / deployment YAML structure are excluded so
  // the table shows only BWCE module properties / externalised config values.
  // Prefixes: spec.  metadata.  status.
  // Exact matches: apiVersion  kind
  const _K8S_PREFIXES = ['spec.', 'metadata.', 'status.'];
  const _K8S_EXACT    = new Set(['apiVersion', 'kind']);

  const allKeys = [
    ...new Set(envs.flatMap(e => Object.keys(envConfig[e] || {}))),
  ]
    .filter(k =>
      !_K8S_EXACT.has(k) &&
      !_K8S_PREFIXES.some(p => k.startsWith(p))
    )
    .sort();

  // Keys that differ across envs AND have no missing values.
  // "Missing" rows (key absent in at least one env) are excluded from the diff
  // view — they represent absent config, not a value conflict between envs.
  const diffKeys = allKeys.filter(key =>
    envs.some(env  => cellHighlight(key, env, envs, envConfig) === 'different') &&
    envs.every(env => cellHighlight(key, env, envs, envConfig) !== 'missing')
  );

  const displayKeys  = showOnlyDiffs ? diffKeys : allKeys;
  const mismatchSet  = new Set((mismatches || []).map(m => m.token_name));

  // Close on Escape key
  const handleKeyDown = useCallback(e => {
    if (e.key === 'Escape') onClose();
  }, [onClose]);

  return (
    /* eslint-disable jsx-a11y/no-static-element-interactions */
    <div
      className="modal-overlay"
      onClick={onClose}
      onKeyDown={handleKeyDown}
      tabIndex={-1}
    >
      <div className="modal-box" onClick={e => e.stopPropagation()}>
        {/* Header */}
        <div className="modal-header">
          <span className="modal-title">
            🔍 Config Diff &mdash; {allKeys.length} keys across {envs.length} environments
          </span>
          <button className="modal-close-btn" onClick={onClose}>✕ Close</button>
        </div>

        {/* Legend + diff-only toggle on same bar */}
        <div className="modal-legend" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
          <div style={{ display: 'flex', gap: 18 }}>
            <span className="legend-chip lc-same">● Same</span>
            <span className="legend-chip lc-different">● Different</span>
            <span className="legend-chip lc-missing">● Missing</span>
          </div>
          <div className="diff-toggle-row" style={{ padding: 0, background: 'none', border: 'none' }}>
            <label className="diff-toggle-label">
              <input
                type="checkbox"
                checked={showOnlyDiffs}
                onChange={e => setShowOnlyDiffs(e.target.checked)}
              />
              Show only differences
            </label>
            {showOnlyDiffs && (
              <span className="diff-count-badge">
                {diffKeys.length} of {allKeys.length}
              </span>
            )}
          </div>
        </div>

        {/* 4-column YAML body */}
        <div className="modal-body">
          {displayKeys.length === 0 ? (
            <div style={{ padding: '32px 24px', color: 'var(--pass-color)', fontSize: 13, display: 'flex', alignItems: 'center', gap: 10 }}>
              ✓ All values are identical across environments — no differences to show.
            </div>
          ) : (
            envs.map(env => (
              <div key={env} className="yaml-column">
                {/* Sticky column header */}
                <div
                  className="yaml-col-header"
                  style={{ borderBottom: `3px solid ${ENV_COLORS[env] || '#888'}` }}
                >
                  {ENV_LABELS[env]}
                </div>

                {/* Scrollable key-value list */}
                <div className="yaml-col-body">
                  {displayKeys.map(key => {
                    const rawVal     = (envConfig[env] || {})[key];
                    const hl         = cellHighlight(key, env, envs, envConfig);
                    const isMiss     = hl === 'missing';
                    const isMismatch = mismatchSet.has(key);

                    return (
                      <div
                        key={key}
                        className={`yaml-row${isMismatch ? ' yaml-row-flagged' : ''}`}
                      >
                        <span className="yaml-key">{key}:</span>
                        <span className={`yaml-val yaml-${hl}`}>
                          {isMiss ? 'MISSING' : (rawVal || '(empty)')}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))
          )}
        </div>

        {/* Footer — mismatch summary */}
        <div className="modal-footer">
          <strong>CONFIG DIFFERENCE SUMMARY</strong>
          {mismatches.length === 0 ? (
            <span style={{ marginLeft: 12, color: '#16a34a' }}>
              ✓ All present values are identical across environments
            </span>
          ) : (
            <>
              <span style={{ marginLeft: 12, color: '#b45309' }}>
                {mismatches.length} token(s) differ across environments
              </span>
              <div className="mismatch-chips">
                {mismatches.map((m, i) => (
                  <span key={i} className="mismatch-chip">{m.token_name}</span>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/**
 * CompareTab
 * Shows a "Compare Configs" trigger button that opens the full-screen YAML diff.
 *
 * Props:
 *   mismatches — validation_result.env_mismatch_summary
 *   envConfig  — report.env_config  { dev: {k:v}, sit: {k:v}, ... }
 */
export default function CompareTab({ mismatches, envConfig }) {
  const [open, setOpen] = useState(false);

  const envs = ENV_ORDER.filter(
    e => envConfig && envConfig[e] && Object.keys(envConfig[e]).length > 0
  );

  return (
    <div>
      <p style={{ fontSize: 12, color: '#999', marginBottom: 20 }}>
        {mismatches.length > 0
          ? `${mismatches.length} token(s) have different values across environments.`
          : 'No cross-environment value differences detected.'}
        &nbsp;Click below to open the full diff view.
      </p>

      {/* Env pills */}
      <div style={{ display: 'flex', gap: 8, marginBottom: 20 }}>
        {envs.map(e => (
          <span
            key={e}
            style={{
              padding:      '3px 10px',
              borderRadius: 12,
              fontSize:     11,
              fontWeight:   600,
              background:   `${ENV_COLORS[e]}22`,
              color:        ENV_COLORS[e],
              border:       `1px solid ${ENV_COLORS[e]}55`,
            }}
          >
            {ENV_LABELS[e]}
          </span>
        ))}
      </div>

      <button className="btn btn-primary" onClick={() => setOpen(true)}>
        🔍 Compare Configs
      </button>

      {open && (
        <YamlModal
          envConfig={envConfig || {}}
          mismatches={mismatches || []}
          onClose={() => setOpen(false)}
        />
      )}
    </div>
  );
}

import React, { useState } from 'react';

function Empty({ message, ok = false }) {
  return (
    <p className="empty-state">
      <span style={{ color: ok ? 'var(--pass-color)' : 'var(--text-muted)' }}>
        {ok ? '✓' : '○'}
      </span>
      {message}
    </p>
  );
}

/** Collapsible section — starts closed; button reveals content */
function Collapsible({ title, count, children }) {
  const [open, setOpen] = useState(false);

  return (
    <div className="section">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div className="section-title" style={{ marginBottom: 0, borderBottom: 'none' }}>
          {title} ({count})
        </div>
        {count > 0 && (
          <button
            className="btn btn-ghost"
            onClick={() => setOpen(o => !o)}
          >
            {open ? 'Hide' : 'Show'}
          </button>
        )}
      </div>
      <div className="divider" />
      {open ? children : count === 0 ? children : null}
    </div>
  );
}

/**
 * ValidationTab
 * Renders three sections from validation_result.global:
 *   • invalid_tokens
 *   • should_be_tokenized
 *   • valid_hardcoded  (collapsible + searchable)
 *
 * Props:
 *   global — validation_result.global from the API response
 */
export default function ValidationTab({ global: g }) {
  const [hardcodedSearch, setHardcodedSearch] = useState('');
  const [invalidSearch,   setInvalidSearch]   = useState('');

  const filteredInvalid = invalidSearch.trim()
    ? g.invalid_tokens.filter(t =>
        (t.token_name    || '').toLowerCase().includes(invalidSearch.toLowerCase()) ||
        (t.source        || '').toLowerCase().includes(invalidSearch.toLowerCase()) ||
        (t.property_name || '').toLowerCase().includes(invalidSearch.toLowerCase())
      )
    : g.invalid_tokens;

  const filteredHardcoded = hardcodedSearch.trim()
    ? g.valid_hardcoded.filter(t =>
        (t.property_name  || '').toLowerCase().includes(hardcodedSearch.toLowerCase()) ||
        (t.property_value || '').toLowerCase().includes(hardcodedSearch.toLowerCase())
      )
    : g.valid_hardcoded;

  return (
    <div>
      {/* ── Invalid Tokens ──────────────────────────────────────────────────── */}
      <div className="section">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
          <div className="section-title" style={{ marginBottom: 0, borderBottom: 'none' }}>
            Invalid Tokens &nbsp;({g.invalid_tokens.length})
          </div>
          {g.invalid_tokens.length > 0 && (
            <input
              type="search"
              className="search-input"
              placeholder="Search tokens…"
              value={invalidSearch}
              onChange={e => setInvalidSearch(e.target.value)}
            />
          )}
        </div>
        <div className="divider" />

        {g.invalid_tokens.length === 0 ? (
          <Empty ok message="No invalid tokens — every token is declared in SUBSTVAR." />
        ) : filteredInvalid.length === 0 ? (
          <Empty message="No tokens match your search." />
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Token Name</th>
                <th>Source</th>
                <th>Property / Raw Path</th>
              </tr>
            </thead>
            <tbody>
              {filteredInvalid.map((t, i) => (
                <tr key={i} className={i % 2 === 1 ? 'row-alt' : ''}>
                  <td><strong style={{ color: 'var(--fail-color)', fontFamily: 'SFMono-Regular, Consolas, monospace', fontSize: 12 }}>{t.token_name}</strong></td>
                  <td>
                    <span className="tag tag-fail">{t.source}</span>
                  </td>
                  <td style={{ fontSize: 12, color: '#777' }}>
                    {t.property_name || t.prop_name_raw || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* ── Should Be Tokenized ─────────────────────────────────────────────── */}
      <div className="section">
        <div className="section-title">
          Should Be Tokenized &nbsp;({g.should_be_tokenized.length})
        </div>

        {g.should_be_tokenized.length === 0 ? (
          <Empty ok message="No hardcoded values that should be wrapped in %%TOKEN%%." />
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Property Name</th>
                <th>Current Value</th>
                <th>Matching SUBSTVAR Token</th>
              </tr>
            </thead>
            <tbody>
              {g.should_be_tokenized.map((t, i) => (
                <tr key={i} className={i % 2 === 1 ? 'row-alt' : ''}>
                  <td>{t.property_name}</td>
                  <td><code>{t.property_value || '(empty)'}</code></td>
                  <td>
                    <span className="tag tag-warn">{t.matching_substvar_token}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* ── Valid Hardcoded (collapsible + searchable) ───────────────────────── */}
      <div className="section">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div className="section-title" style={{ marginBottom: 0, borderBottom: 'none' }}>
            Valid Hardcoded ({g.valid_hardcoded.length})
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {g.valid_hardcoded.length > 0 && (
              <input
                type="search"
                className="search-input"
                placeholder="Search properties…"
                value={hardcodedSearch}
                onChange={e => setHardcodedSearch(e.target.value)}
              />
            )}
          </div>
        </div>
        <div className="divider" />

        {g.valid_hardcoded.length === 0 ? (
          <Empty ok message="No hardcoded properties." />
        ) : filteredHardcoded.length === 0 ? (
          <Empty message="No properties match your search." />
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Property Name</th>
                <th>Value</th>
              </tr>
            </thead>
            <tbody>
              {filteredHardcoded.map((t, i) => (
                <tr key={i} className={i % 2 === 1 ? 'row-alt' : ''}>
                  <td style={{ maxWidth: 340, wordBreak: 'break-word' }}>
                    {t.property_name}
                  </td>
                  <td>
                    <code>{t.property_value || '(empty)'}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

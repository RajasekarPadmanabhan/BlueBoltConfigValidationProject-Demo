import React, { useState } from 'react';

/**
 * InsightsTab
 * Governance health posture view — unused module properties plus
 * a coverage ratio visualised as a simple arc/bar indicator.
 *
 * Props:
 *   unusedTokens  — global.unused_tokens  { count, tokens: [] }
 *   totalSubstvar — length of report.substvar_tokens array
 */
export default function InsightsTab({ unusedTokens, totalSubstvar }) {
  const [expanded, setExpanded] = useState(false);

  const count    = unusedTokens?.count  ?? 0;
  const tokens   = unusedTokens?.tokens ?? [];
  const total    = totalSubstvar || 0;
  const used     = Math.max(0, total - count);
  const coverage = total > 0 ? Math.round((used / total) * 100) : 100;

  const coverageColor =
    coverage >= 90 ? 'var(--pass-color)' :
    coverage >= 60 ? 'var(--warn-color)' :
                     'var(--fail-color)';

  return (
    <div>
      {/* ── Governance Posture ──────────────────────────────────────────────── */}
      <div className="section">
        <div className="section-title">Governance Posture</div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 12, marginBottom: 20 }}>
          {/* Coverage card */}
          <div style={{
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-default)',
            borderRadius: 'var(--r-lg)',
            padding: '18px 20px',
            position: 'relative', overflow: 'hidden',
          }}>
            <div style={{ fontSize: 10, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '.6px', marginBottom: 8 }}>
              Token Coverage
            </div>
            <div style={{ fontSize: 36, fontWeight: 800, color: coverageColor, lineHeight: 1, textShadow: `0 0 24px ${coverageColor}55` }}>
              {coverage}%
            </div>
            <div style={{ marginTop: 10, height: 4, background: 'var(--border-subtle)', borderRadius: 2, overflow: 'hidden' }}>
              <div style={{
                height: '100%', width: `${coverage}%`,
                background: `linear-gradient(90deg, ${coverageColor}, ${coverageColor}aa)`,
                borderRadius: 2,
                transition: 'width .6s ease',
                boxShadow: `0 0 8px ${coverageColor}55`,
              }} />
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>
              {used} / {total} tokens active
            </div>
          </div>

          {/* Unused count card */}
          <div style={{
            background: 'var(--bg-elevated)',
            border: `1px solid ${count > 0 ? 'rgba(245,158,11,.22)' : 'var(--border-default)'}`,
            borderRadius: 'var(--r-lg)',
            padding: '18px 20px',
          }}>
            <div style={{ fontSize: 10, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '.6px', marginBottom: 8 }}>
              Unused Module Properties
            </div>
            <div style={{
              fontSize: 36, fontWeight: 800, lineHeight: 1,
              color: count > 0 ? 'var(--warn-color)' : 'var(--pass-color)',
              textShadow: count > 0 ? '0 0 24px rgba(245,158,11,.4)' : '0 0 24px rgba(34,197,94,.4)',
            }}>
              {count}
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 8 }}>
              {count === 0
                ? '✓ All module properties are referenced'
                : 'declared but not referenced'}
            </div>
          </div>

          {/* Risk level card */}
          <div style={{
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-default)',
            borderRadius: 'var(--r-lg)',
            padding: '18px 20px',
          }}>
            <div style={{ fontSize: 10, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '.6px', marginBottom: 8 }}>
              Config Health
            </div>
            <div style={{
              fontSize: 22, fontWeight: 700, lineHeight: 1.2,
              color: coverage >= 90 ? 'var(--pass-color)' : coverage >= 60 ? 'var(--warn-color)' : 'var(--fail-color)',
            }}>
              {coverage >= 90 ? 'Healthy' : coverage >= 60 ? 'Review' : 'At Risk'}
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 8, lineHeight: 1.5 }}>
              {coverage >= 90
                ? 'Module property usage is optimal'
                : 'Unused property declarations detected'}
            </div>
          </div>
        </div>
      </div>

      {/* ── Unused Module Properties ────────────────────────────────────────── */}
      <div className="section">
        <div className="section-title">Unused Module Properties (Declared but Not Referenced)</div>

        <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 14, lineHeight: 1.6 }}>
          These module properties may have been automatically declared during code template
          generation (GenerateCodeConfig Jenkins job). Please review and proceed if not
          required by the current implementation.
        </p>

        {/* Counter block */}
        <div className="insight-counter">
          <div>
            <div className="big-num">{count}</div>
            <div className="sub-text">unused &nbsp;/&nbsp; {total} declared module properties</div>
          </div>
          {count > 0 && (
            <button className="btn btn-ghost" onClick={() => setExpanded(v => !v)}>
              {expanded ? 'Collapse' : 'Expand list'}
            </button>
          )}
        </div>

        {/* Expandable token grid */}
        {expanded && tokens.length > 0 && (
          <div className="card" style={{ marginTop: 0, borderTop: 'none', borderRadius: '0 0 var(--r-lg) var(--r-lg)' }}>
            <div className="token-grid">
              {tokens.map((t, i) => (
                <span key={i} style={{ color: 'var(--text-secondary)' }}>{t}</span>
              ))}
            </div>
          </div>
        )}

        {count === 0 && (
          <p className="empty-state">✓ All module properties are referenced in at least one file.</p>
        )}
      </div>
    </div>
  );
}

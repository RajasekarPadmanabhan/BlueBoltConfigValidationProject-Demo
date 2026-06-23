import React from 'react';

/**
 * SecurityTab
 * Renders Fortanix password governance results from validation_result.global:
 *
 *   security_warnings — password tokens found in config (should not be stored there).
 *                       Each warning carries a `severity` field ("FAIL" | "WARN") and
 *                       an `env_breakdown` array showing per-environment severity.
 *                       FAIL-severity warnings (SIT/UAT exposure) block deployment
 *                       readiness; WARN-severity (DEV/PROD) are advisory-only.
 *   password_info     — password tokens absent from config (managed via Fortanix)
 *
 * Props:
 *   global — validation_result.global from the API response
 */

/** Small pill showing an environment name coloured by its security severity. */
function EnvSeverityPill({ env, severity }) {
  const isFail = severity === 'FAIL';
  return (
    <span style={{
      display:       'inline-block',
      padding:       '1px 7px',
      borderRadius:  10,
      fontSize:      10,
      fontWeight:    700,
      letterSpacing: '.4px',
      marginRight:   5,
      marginBottom:  4,
      background:    isFail ? 'rgba(239,68,68,.12)'    : 'rgba(245,158,11,.12)',
      color:         isFail ? 'var(--fail-color)'       : 'var(--warn-color)',
      border:        isFail ? '1px solid rgba(239,68,68,.30)' : '1px solid rgba(245,158,11,.30)',
    }}>
      {env} · {severity}
    </span>
  );
}

export default function SecurityTab({ global: g }) {
  return (
    <div>
      {/* ── Security Warnings ────────────────────────────────────────────── */}
      <div className="section">
        <div className="section-title">
          Security Warnings — Fortanix Governance &nbsp;({g.security_warnings.length})
        </div>

        {g.security_warnings.length === 0 ? (
          <p className="empty-state">
            No security warnings — no password tokens are stored in config files.
          </p>
        ) : (
          <>
            <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
              The following password-related properties were found in one or more environment
              config files. Passwords must not be stored in config — use Fortanix instead.
              Warnings marked <strong style={{ color: 'var(--fail-color)' }}>FAIL</strong> block
              deployment readiness; warnings marked <strong style={{ color: 'var(--warn-color)' }}>WARN</strong> are
              advisory only.
            </p>
            {g.security_warnings.map((w, i) => {
              const isFail      = w.severity === 'FAIL';
              const cardClass   = isFail ? 'sec-card sec-card-fail' : 'sec-card sec-card-warn';
              const breakdown   = w.env_breakdown || [];
              const impactLabel = isFail
                ? '🔴 Blocks deployment — secret exposed in a controlled environment (SIT/UAT)'
                : '🟡 Review recommended — secret exposed in DEV or PROD only';
              return (
                <div key={i} className={cardClass}>
                  {/* Header row: property name + severity badge */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
                    <div className="sec-card-title" style={{ margin: 0 }}>{w.property_name}</div>
                    <span style={{
                      fontSize:   10, fontWeight: 700, padding: '2px 8px',
                      borderRadius: 4, letterSpacing: '.5px',
                      background:  isFail ? 'rgba(239,68,68,.15)'    : 'rgba(245,158,11,.15)',
                      color:       isFail ? 'var(--fail-color)'       : 'var(--warn-color)',
                      border:      isFail ? '1px solid rgba(239,68,68,.35)' : '1px solid rgba(245,158,11,.35)',
                    }}>
                      {w.severity || 'WARN'}
                    </span>
                  </div>

                  {/* Per-environment breakdown pills */}
                  {breakdown.length > 0 && (
                    <div style={{ marginBottom: 8 }}>
                      {breakdown.map((e, j) => (
                        <EnvSeverityPill key={j} env={e.env} severity={e.severity} />
                      ))}
                    </div>
                  )}

                  <div className="sec-card-body">{w.issue}</div>

                  {/* Deployment impact line */}
                  <div style={{
                    fontSize:    11, marginBottom: 10, fontStyle: 'italic',
                    color:       isFail ? 'var(--fail-color)' : 'var(--warn-color)',
                  }}>
                    {impactLabel}
                  </div>

                  <ul className="rec-list">
                    {w.recommendation.map((r, j) => (
                      <li key={j}>{r}</li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </>
        )}
      </div>

      {/* ── Password Info (Fortanix-managed) ─────────────────────────────── */}
      <div className="section">
        <div className="section-title">
          Fortanix-Managed Passwords &nbsp;({g.password_info.length})
        </div>

        {g.password_info.length === 0 ? (
          <p className="empty-state">
            No tokens classified as Fortanix-only managed passwords.
          </p>
        ) : (
          <>
            <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
              These password tokens are absent from all config files — the expected
              Fortanix pattern. Confirm the Jenkins jobs below have been executed.
            </p>
            {g.password_info.map((p, i) => (
              <div key={i} className="sec-card sec-card-info">
                <div className="sec-card-title">{p.property_name}</div>
                <div className="sec-card-body">{p.message}</div>
                <ul className="rec-list">
                  {p.recommendation.map((r, j) => (
                    <li key={j}>{r}</li>
                  ))}
                </ul>
              </div>
            ))}
          </>
        )}
      </div>
    </div>
  );
}

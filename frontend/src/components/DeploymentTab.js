import React from 'react';

/**
 * DeploymentTab
 *
 * Props:
 *   guidance — report.deployment_guidance  { ready, message, jenkins_url }
 *   passed   — validation_result.summary.validation_passed (bool)
 *   status   — validation_result.summary.overall_status ("PASS"|"WARN"|"FAIL")
 */
export default function DeploymentTab({ guidance, passed, status }) {
  if (!guidance) {
    return <p className="empty-state">Deployment guidance is not available.</p>;
  }

  const isWarn = status === 'WARN';
  const isPass = passed && !isWarn;

  return (
    <div>
      {/* ── Status card ───────────────────────────────────────────────────── */}
      <div className="card">
        {/* Deployment status */}
        <div className="deploy-status-block">
          <div className="deploy-label">Deployment Status</div>
          {passed ? (
            <div className={isWarn ? '' : 'deploy-ready-banner'}
              style={isWarn ? { fontSize: 20, fontWeight: 700, color: 'var(--warn-color)', textShadow: '0 0 20px rgba(245,158,11,.35)' } : {}}>
              {isWarn ? '⚠  Ready — Resolve Security Warnings' : '🚀  Ready for Deployment'}
            </div>
          ) : (
            <div style={{ fontSize: 18, fontWeight: 700, color: 'var(--fail-color)', textShadow: '0 0 20px rgba(239,68,68,.35)' }}>
              ✗  {guidance.message}
            </div>
          )}
        </div>

        {/* Jenkins URL + Open button */}
        <div style={{ marginBottom: passed ? 0 : 16 }}>
          <div className="deploy-label">Jenkins Pipeline</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 6 }}>
            <span className="deploy-url-text">{guidance.jenkins_url}</span>
            <a href={guidance.jenkins_url} target="_blank" rel="noreferrer" className="btn btn-jenkins">
              Open Jenkins ↗
            </a>
          </div>
        </div>

        {/* WARN: security advisory (DEV / PROD exposure — non-blocking) */}
        {passed && isWarn && (
          <div className="info-box info-box-warn" style={{ marginTop: 14 }}>
            Module property validation passed. One or more password/secret properties were
            found in DEV or PROD ConfigMaps. These are advisory warnings — remove them and
            run the Fortanix pipeline before promoting to higher environments.
          </div>
        )}

        {/* Checklist when NOT ready */}
        {!passed && (
          <div className="info-box info-box-fail">
            <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 12 }}>
              Required before deployment
            </div>
            <ul className="action-list">
              <li>Resolve all invalid tokens (not declared in SUBSTVAR)</li>
              <li>Fix missing config values across all environments</li>
              <li>Replace any empty config values with correct entries</li>
              <li>Remove password tokens from ConfigMaps — use Fortanix instead</li>
              <li>Re-run validation to confirm all checks pass</li>
            </ul>
          </div>
        )}

        {/* PASS: confirmation */}
        {isPass && (
          <div className="info-box info-box-pass">
            ✓ All token governance checks passed. Proceed through the Jenkins pipeline to promote this build.
          </div>
        )}
      </div>

      {/* ── Fortanix pipeline guide ──────────────────────────────────────── */}
      <div className="card">
        <div className="deploy-label" style={{ marginBottom: 12 }}>
          Fortanix Pipeline — Password Token Management
        </div>
        <ol className="action-list" style={{ lineHeight: 2.3 }}>
          <li>
            <strong style={{ color: 'var(--text-primary)' }}>FortanixCreateSecret</strong>
            <span style={{ color: 'var(--text-muted)', marginLeft: 6 }}>— registers the secret in the Fortanix vault</span>
          </li>
          <li>
            <strong style={{ color: 'var(--text-primary)' }}>FortanixSyncSecret</strong>
            <span style={{ color: 'var(--text-muted)', marginLeft: 6 }}>— syncs the secret into the pod at runtime</span>
          </li>
        </ol>
        <p style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 12, lineHeight: 1.6 }}>
          Run both jobs after removing password tokens from ConfigMaps.
          The pod receives the secret value at startup — it never appears in a ConfigMap.
        </p>
      </div>
    </div>
  );
}

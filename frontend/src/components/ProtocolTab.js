import React, { useState } from 'react';

/** Dark-mode colour palette per protocol */
const PROTO_CONFIG = {
  REST:     { icon: '🌐', color: '#60a5fa', bg: 'rgba(59,130,246,.12)',  border: 'rgba(59,130,246,.28)',  label: 'HTTP / REST'  },
  JMS:      { icon: '📨', color: '#c084fc', bg: 'rgba(139,92,246,.12)', border: 'rgba(139,92,246,.28)', label: 'JMS / EMS'    },
  Kafka:    { icon: '⚡', color: '#fbbf24', bg: 'rgba(245,158,11,.12)', border: 'rgba(245,158,11,.28)', label: 'Apache Kafka'  },
  MQTT:     { icon: '📡', color: '#38bdf8', bg: 'rgba(56,189,248,.12)', border: 'rgba(56,189,248,.28)', label: 'MQTT'         },
  Database: { icon: '🗄️', color: '#94a3b8', bg: 'rgba(148,163,184,.10)', border: 'rgba(148,163,184,.22)', label: 'JDBC / DB'  },
  File:     { icon: '📁', color: '#34d399', bg: 'rgba(52,211,153,.12)', border: 'rgba(52,211,153,.28)', label: 'FTP / SFTP'   },
  SAP:      { icon: '🏢', color: '#f87171', bg: 'rgba(239,68,68,.12)',  border: 'rgba(239,68,68,.28)',  label: 'SAP'          },
  SOAP:     { icon: '🔌', color: '#a78bfa', bg: 'rgba(167,139,250,.12)', border: 'rgba(167,139,250,.28)', label: 'SOAP / WSDL' },
  SSL:      { icon: '🔒', color: '#94a3b8', bg: 'rgba(148,163,184,.10)', border: 'rgba(148,163,184,.22)', label: 'SSL / TLS'   },
  Unknown:  { icon: '❓', color: '#475569', bg: 'rgba(71,85,105,.10)',  border: 'rgba(71,85,105,.22)',  label: 'Not Detected' },
};

function cfg(proto) {
  return PROTO_CONFIG[proto] || PROTO_CONFIG.Unknown;
}

/** Source or Target protocol display card */
function ProtoRoleCard({ role, protocol, confidence }) {
  const c = cfg(protocol);
  return (
    <div className="proto-role-card" style={{ background: c.bg, borderColor: c.border }}>
      <div className="proto-role-direction">
        {role === 'Source' ? '↓ Inbound' : '↑ Outbound'}
      </div>
      <div className="proto-role-icon-lg">{c.icon}</div>
      <div className="proto-role-name" style={{ color: c.color }}>
        {protocol === 'Unknown' ? 'Not Detected' : protocol}
      </div>
      <div className="proto-role-sublabel">{role} Protocol</div>
      <div className="proto-role-desc">{c.label}</div>
      {confidence !== undefined && protocol !== 'Unknown' && (
        <div style={{
          marginTop: 6,
          fontSize: 10, fontWeight: 700,
          padding: '2px 8px', borderRadius: 8,
          background: 'rgba(0,0,0,.25)', color: c.color,
          display: 'inline-block',
        }}>
          {confidence}% confidence
        </div>
      )}
    </div>
  );
}

/** PASS / FAIL status banner */
function StatusBanner({ status, message }) {
  const pass = status === 'PASS';
  return (
    <div className={`proto-status-banner ${pass ? 'proto-status-pass' : 'proto-status-fail'}`}>
      <span className="proto-status-icon">{pass ? '✅' : '⚠️'}</span>
      <div>
        <div className="proto-status-label">{pass ? 'PASS' : 'FAIL'}</div>
        <div className="proto-status-msg">{message}</div>
      </div>
    </div>
  );
}

// ── Protocol Detection Signals ────────────────────────────────────────────────
// Replaces the old "Detected Activities" section with a multi-layer view that
// groups every inference signal by the evidence layer it came from.

/** Names treated as BWCE binding markers rather than plain activities. */
const _BINDING_NAMES = new Set(['RestBinding']);

/** Infer the protocol key from a raw activity or signal name (client-side). */
function _guessProto(text) {
  const t = (text || '').toLowerCase();
  if (t.includes('kafka'))                            return 'Kafka';
  if (t.includes('http') || t.includes('rest'))       return 'REST';
  if (t.includes('jms')  || t.includes('ems'))        return 'JMS';
  if (t.includes('sftp') || t.includes('ftp'))        return 'File';
  if (t.includes('jdbc') || t.includes('sql') || t.includes('db')) return 'Database';
  if (t.includes('sap'))                              return 'SAP';
  if (t.includes('mqtt'))                             return 'MQTT';
  if (t.includes('soap') || t.includes('wsdl'))       return 'SOAP';
  return null;
}

/**
 * Parse all evidence into signal groups keyed by layer.
 *
 * Activities   — raw whitelist names from process_activities.
 * Resources    — extension + BW resource type lines from detection_evidence.
 * ProcessNames — process filename hints from detection_evidence.
 * ModuleProps  — property name hints from detection_evidence.
 * Bindings     — synthetic binding markers (RestBinding).
 *
 * Each item: { text: string, proto: string|null }
 */
function _parseSignals(processActivities, evidence) {
  const activities  = [];
  const bindings    = [];
  const resources   = [];
  const processNames = [];
  const moduleProps = [];

  const seen = { act: new Set(), bind: new Set(), res: new Set(), proc: new Set(), prop: new Set() };

  // Layer 1 — raw activity names from processActivities
  Object.values(processActivities || {}).flat().forEach(act => {
    if (_BINDING_NAMES.has(act)) {
      if (!seen.bind.has(act)) { seen.bind.add(act); bindings.push({ text: act, proto: _guessProto(act) }); }
    } else {
      if (!seen.act.has(act))  { seen.act.add(act);  activities.push({ text: act, proto: _guessProto(act) }); }
    }
  });

  // Layers 2-4 — lines from detection_evidence (keyed by protocol)
  Object.entries(evidence || {}).forEach(([proto, lines]) => {
    (lines || []).forEach(line => {
      if (line.startsWith('Resource Extension:') || line.startsWith('BW Resource Type:')) {
        const detail = line.split(': ').slice(1).join(': ').trim();
        if (detail && !seen.res.has(detail)) { seen.res.add(detail); resources.push({ text: detail, proto }); }
      } else if (line.startsWith('Process Naming:')) {
        const detail = line.split(': ').slice(1).join(': ').trim();
        if (detail && !seen.proc.has(detail)) { seen.proc.add(detail); processNames.push({ text: detail, proto }); }
      } else if (line.startsWith('Module Property:')) {
        const detail = line.split(': ').slice(1).join(': ').trim();
        if (detail && !seen.prop.has(detail)) { seen.prop.add(detail); moduleProps.push({ text: detail, proto }); }
      }
    });
  });

  return { activities, bindings, resources, processNames, moduleProps };
}

/** Layer metadata: icon, label, description shown below the header. */
const _LAYER_DEFS = [
  {
    key: 'activities',
    label: 'Activities',
    icon: '⚡',
    color: '#a78bfa',
    hint: 'BWCE activity names matched from the process whitelist (Layer 1)',
  },
  {
    key: 'resources',
    label: 'Resource Signals',
    icon: '🔗',
    color: '#38bdf8',
    hint: 'BW shared resource types and file extensions (Layer 2)',
  },
  {
    key: 'processNames',
    label: 'Process Signals',
    icon: '↬',
    color: '#34d399',
    hint: 'Protocol inferred from BWCE process file naming conventions (Layer 4)',
  },
  {
    key: 'moduleProps',
    label: 'Module Property Signals',
    icon: '⚙',
    color: '#fbbf24',
    hint: 'Property names carrying unambiguous protocol keywords (Layer 3)',
  },
  {
    key: 'bindings',
    label: 'Binding Signals',
    icon: '⬡',
    color: '#60a5fa',
    hint: 'BWCE binding markers such as RestBinding (Layer 1 / Layer 5)',
  },
];

/** A single signal chip, colored by its associated protocol. */
function _SignalChip({ text, proto }) {
  const c = proto ? cfg(proto) : PROTO_CONFIG.Unknown;
  return (
    <span className="signal-chip" title={proto ? proto : undefined} style={{
      display: 'inline-flex', alignItems: 'center',
      padding: '3px 10px', borderRadius: 9999,
      fontSize: 11, fontWeight: 600,
      background: c.bg, color: c.color, border: `1px solid ${c.border}`,
      fontFamily: "'SFMono-Regular', Consolas, monospace",
      cursor: proto ? 'default' : undefined,
    }}>
      {text}
    </span>
  );
}

/** One evidence layer rendered as a labeled chip group. Hidden when empty. */
function _SignalGroup({ def, items }) {
  if (!items.length) return null;
  return (
    <div style={{ marginBottom: 14 }}>
      <div className="signal-group-header" style={{
        display: 'flex', alignItems: 'center', gap: 6,
        marginBottom: 6,
        fontSize: 11, fontWeight: 700,
        color: def.color,
        textTransform: 'uppercase', letterSpacing: '0.6px',
      }}>
        <span style={{ fontSize: 13 }}>{def.icon}</span>
        <span>{def.label}</span>
        <span style={{ opacity: 0.5, fontWeight: 400, fontSize: 10 }}>({items.length})</span>
      </div>
      <div className="signal-group-hint" style={{ fontSize: 10, color: '#4b5563', marginBottom: 7 }}>{def.hint}</div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
        {items.map((item, i) => <_SignalChip key={i} text={item.text} proto={item.proto} />)}
      </div>
    </div>
  );
}

/**
 * Multi-layer collapsible "Protocol Detection Signals" section.
 *
 * Replaces the old "Detected Activities" summary with a comprehensive view
 * that shows every signal layer that contributed to protocol inference —
 * activities, resources, process names, module properties, and bindings.
 *
 * This makes it immediately clear WHY a protocol was inferred even when the
 * exact BWCE activity names were not present in the whitelist.
 */
function DetectionSignals({ processActivities, evidence }) {
  const [open, setOpen] = useState(false);

  const signals   = _parseSignals(processActivities, evidence);
  const total     = Object.values(signals).reduce((s, a) => s + a.length, 0);
  const layerCount = _LAYER_DEFS.filter(d => signals[d.key].length > 0).length;

  if (total === 0) return null;

  return (
    <div style={{ marginTop: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div className="detection-signals-header" style={{ fontSize: 11, fontWeight: 700, color: '#9ca3af', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
          Protocol Detection Signals
          <span style={{ marginLeft: 6, fontWeight: 400, opacity: 0.6 }}>
            {total} signal{total !== 1 ? 's' : ''} across {layerCount} layer{layerCount !== 1 ? 's' : ''}
          </span>
        </div>
        <button className="btn btn-ghost" onClick={() => setOpen(o => !o)}>
          {open ? 'Hide' : 'Show'}
        </button>
      </div>

      {open && (
        <div className="detection-signals-panel" style={{
          marginTop: 10,
          padding: '14px 16px',
          borderRadius: 8,
          background: 'rgba(15,23,42,.45)',
          border: '1px solid rgba(71,85,105,.22)',
        }}>
          <p className="detection-panel-intro" style={{ fontSize: 11, color: '#64748b', margin: '0 0 14px 0', lineHeight: 1.5 }}>
            Protocols may be inferred using multiple evidence layers, not only activity extraction.
            Chips are coloured by their associated protocol.
          </p>
          {_LAYER_DEFS.map(def => (
            <_SignalGroup key={def.key} def={def} items={signals[def.key]} />
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * Collapsible section listing properties that were excluded from protocol
 * mismatch checks because they carry a framework/utility name prefix
 * (FW or Framework).  Informational only — no impact on governance status.
 */
function IgnoredFrameworkSection({ names }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="section">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
        <div className="section-title" style={{ marginBottom: 0, borderBottom: 'none' }}>
          Framework Utility Properties — Excluded from Governance &nbsp;({names.length})
        </div>
        <button className="btn btn-ghost" onClick={() => setOpen(o => !o)}>
          {open ? 'Hide' : 'Show'}
        </button>
      </div>
      <div className="divider" />
      {open && (
        <>
          <p style={{ fontSize: 12, color: '#9ca3af', marginBottom: 10 }}>
            These properties begin with a framework utility prefix (<code>FW</code> or{' '}
            <code>Framework</code>) and are intentionally excluded from protocol mismatch
            governance. They belong to shared infrastructure and do not indicate a
            configuration problem.
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {names.map((name, i) => (
              <span key={i} className="fw-exclusion-chip" style={{
                padding: '2px 10px', borderRadius: 8, fontSize: 11, fontWeight: 600,
                background: '#f9fafb', color: '#9ca3af', border: '1px solid #e5e7eb',
                fontFamily: 'monospace',
              }}>
                {name}
              </span>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

/**
 * Collapsible detection evidence panel.
 * Shows per-protocol evidence lines and confidence scores from all inference layers.
 */
function DetectionEvidence({ evidence, confidence }) {
  const [open, setOpen] = useState(false);

  if (!evidence || Object.keys(evidence).length === 0) return null;

  const entries = Object.entries(evidence).filter(([, lines]) => lines.length > 0);
  if (entries.length === 0) return null;

  return (
    <div style={{ marginTop: 14 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div className="detection-evidence-header" style={{ fontSize: 11, fontWeight: 700, color: '#9ca3af', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
          Detection Evidence
        </div>
        <button className="btn btn-ghost" onClick={() => setOpen(o => !o)}>
          {open ? 'Hide' : 'Show'}
        </button>
      </div>
      {open && (
        <div style={{ marginTop: 10 }}>
          {entries.map(([proto, lines]) => {
            const c = cfg(proto);
            const score = confidence?.[proto];
            return (
              <div key={proto} className="detection-evidence-entry" style={{
                marginBottom: 12,
                padding: '10px 14px',
                borderRadius: 8,
                background: c.bg,
                border: `1px solid ${c.border}`,
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                  <span className="detection-evidence-proto-label" style={{ color: c.color, fontWeight: 700, fontSize: 12 }}>
                    {c.icon}&nbsp;{proto}
                  </span>
                  {score !== undefined && (
                    <span className="detection-evidence-score" style={{
                      fontSize: 10, fontWeight: 700,
                      padding: '1px 7px', borderRadius: 8,
                      background: 'rgba(0,0,0,.2)', color: c.color,
                    }}>
                      {score}%
                    </span>
                  )}
                </div>
                <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                  {lines.map((line, i) => (
                    <li key={i} className="detection-evidence-line" style={{
                      fontSize: 11, color: '#cbd5e1',
                      marginBottom: 2,
                      fontFamily: "'SFMono-Regular', Consolas, monospace",
                    }}>
                      <span style={{ color: '#64748b', marginRight: 6 }}>›</span>
                      {line}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

/**
 * ProtocolTab
 *
 * Props:
 *   protocolCheck     — report.protocol_check
 *   processActivities — report.process_activities
 */
export default function ProtocolTab({ protocolCheck, processActivities }) {
  const [search, setSearch] = useState('');

  if (!protocolCheck) {
    return (
      <p className="empty-state">
        Protocol check data is not available. Ensure the backend is up to date.
      </p>
    );
  }

  const {
    source_protocol              = 'Unknown',
    target_protocol              = 'Unknown',
    protocols_detected           = [],
    protocol_violations          = [],
    ignored_framework_properties = [],
    protocol_confidence          = {},
    detection_evidence           = {},
    status                       = 'PASS',
    message                      = '',
  } = protocolCheck;

  const violations = protocol_violations || [];

  const filtered = search.trim()
    ? violations.filter(v =>
        (v.property_name     || '').toLowerCase().includes(search.toLowerCase()) ||
        (v.property_protocol || '').toLowerCase().includes(search.toLowerCase()) ||
        (v.context           || '').toLowerCase().includes(search.toLowerCase())
      )
    : violations;

  return (
    <div>
      {/* ── Status banner ───────────────────────────────────────────────────── */}
      <StatusBanner status={status} message={message} />

      {/* ── Source → Target flow ────────────────────────────────────────────── */}
      <div className="section" style={{ marginTop: 20 }}>
        <div className="section-title">Integration Protocol Flow</div>

        <div className="proto-flow-row">
          <ProtoRoleCard
            role="Source"
            protocol={source_protocol}
            confidence={protocol_confidence?.[source_protocol]}
          />
          <div className="flow-connector-wrap">
            <div className="flow-connector" />
            <span className="flow-arrow-head">›</span>
          </div>
          <ProtoRoleCard
            role="Target"
            protocol={target_protocol}
            confidence={protocol_confidence?.[target_protocol]}
          />
        </div>

        {/* All detected protocols */}
        {protocols_detected.length > 0 && (
          <div className="proto-detected-row">
            <span style={{ fontSize: 11, color: '#9ca3af', marginRight: 8, flexShrink: 0 }}>
              All detected:
            </span>
            {protocols_detected.map(p => {
              const c = cfg(p);
              return (
                <span key={p} style={{
                  display: 'inline-flex', alignItems: 'center', gap: 4,
                  padding: '2px 10px', borderRadius: 12,
                  fontSize: 11, fontWeight: 600,
                  background: c.bg, color: c.color, border: `1px solid ${c.border}`,
                }}>
                  {c.icon}&nbsp;{p}
                </span>
              );
            })}
          </div>
        )}

        {/* Detection signals — layer-grouped (activities, resources, process names, properties, bindings) */}
        <DetectionSignals processActivities={processActivities} evidence={detection_evidence} />

        {/* Detection evidence — protocol-grouped with confidence scores (collapsible) */}
        <DetectionEvidence evidence={detection_evidence} confidence={protocol_confidence} />
      </div>

      {/* ── Ignored Framework Properties (informational) ───────────────────── */}
      {ignored_framework_properties.length > 0 && (
        <IgnoredFrameworkSection names={ignored_framework_properties} />
      )}

      {/* ── Protocol violations ─────────────────────────────────────────────── */}
      <div className="section">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
          <div className="section-title" style={{ marginBottom: 0, borderBottom: 'none' }}>
            Unrelated Protocol Properties &nbsp;({violations.length})
          </div>
          {violations.length > 4 && (
            <input
              type="search"
              className="search-input"
              placeholder="Filter by name, protocol, context…"
              value={search}
              onChange={e => setSearch(e.target.value)}
            />
          )}
        </div>
        <div className="divider" />

        {violations.length === 0 ? (
          <p className="empty-state">
            {source_protocol === 'Unknown' && target_protocol === 'Unknown'
              ? 'Protocol governance skipped — no active protocols detected.'
              : `✓ All config properties are consistent with ${[...new Set([source_protocol, target_protocol])].join(' / ')}.`}
          </p>
        ) : filtered.length === 0 ? (
          <p className="empty-state">No violations match the current filter.</p>
        ) : (
          <>
            <p style={{ fontSize: 12, color: '#6b7280', marginBottom: 12 }}>
              These properties belong to a protocol that is not active in this project.
              Verify they are not accidentally included in the config.
            </p>
            <table className="data-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Property Name</th>
                  <th>Belongs To</th>
                  <th>Found In</th>
                  <th>Issue</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((v, i) => {
                  const c = cfg(v.property_protocol);
                  return (
                    <tr key={i} className={i % 2 === 1 ? 'row-alt' : ''}>
                      <td style={{ color: '#9ca3af', fontSize: 11, width: 32 }}>{i + 1}</td>
                      <td>
                        <strong style={{ fontFamily: 'monospace', fontSize: 12 }}>
                          {v.property_name}
                        </strong>
                      </td>
                      <td>
                        <span style={{
                          display: 'inline-flex', alignItems: 'center', gap: 4,
                          padding: '2px 9px', borderRadius: 10,
                          fontSize: 11, fontWeight: 600,
                          background: c.bg, color: c.color, border: `1px solid ${c.border}`,
                        }}>
                          {c.icon}&nbsp;{v.property_protocol}
                        </span>
                      </td>
                      <td style={{ fontSize: 11, color: '#9ca3af' }}>
                        {v.context || '—'}
                      </td>
                      <td style={{ fontSize: 12, color: '#92400e' }}>{v.issue}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </>
        )}
      </div>
    </div>
  );
}

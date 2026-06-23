"""
Protocol governance checker for BWCE projects.

Detection pipeline — multi-layer signal inference:

  LAYER 1  Activity Detection (PRIMARY — highest confidence, 95 pts)
           Exact whitelist activity name matching via _INBOUND_ACTIVITIES /
           _OUTBOUND_ACTIVITIES.  Results are never overridden by other layers.

  LAYER 2a Resource Extension (80 pts)
           Resource file extension → protocol (e.g. .jmsConnResource → JMS).

  LAYER 2b BW Resource Type (85 pts)
           Root element name or type attribute from resource XML content
           (e.g. SFTPConnectionResource → File).  Namespace palette keywords
           (e.g. xmlns:kafka="...palette/kafka/...") are also captured.

  LAYER 3  Module Property Detection (50 pts)
           Process file property names with protocol keywords
           (e.g. HTTPConnectionTimeout → REST, SFTPHost → File).

  LAYER 4  Process Naming Heuristics (30 pts)
           BWCE process filename conventions
           (e.g. CP_SFTPPutTmp → File outbound, MP_JMSReceiver → JMS inbound).

  Protocol selection:
    • Layer 1 result is always PRIMARY.
    • Layers 2-4 provide confidence scores and evidence lines.
    • Gaps (Unknown) are filled by supplemental evidence when confidence ≥ 70.
    • Final confidence score = max_layer_weight + 4 pts per extra corroborating layer.
    • All evidence lines are returned for explainability.

  Validation scope (unchanged):
    ✅ env_config keys (config properties across dev/sit/uat/prod)
    ✅ invalid_tokens (tokenised but not in SUBSTVAR)
    ❌ substvar_tokens, valid_hardcoded, should_be_tokenized — excluded
"""

import logging
import os
import re
from typing import Dict, List, Optional, Set, Tuple

_log = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# STEP 1 — Resource file extension → protocol
# ─────────────────────────────────────────────────────────────────────────────

_EXT_PROTO: Dict[str, str] = {
    ".httpConnResource":   "REST",
    ".httpClientResource": "REST",
    ".jmsConnResource":    "JMS",
    ".jndiConfigResource": "JMS",
    ".kafkaConnResource":  "Kafka",
    ".jdbcResource":       "Database",
    ".ftpClientResource":  "File",
    ".sslClientResource":  "SSL",
    ".mqttConnResource":   "MQTT",
}

# Direction hints for resource file extensions.
# "outbound" = explicitly a client connector (connecting OUT to a service).
# Extensions not listed carry no inherent directional signal.
_EXT_DIRECTION: Dict[str, str] = {
    ".httpClientResource": "outbound",   # HTTP client connector
    ".ftpClientResource":  "outbound",   # FTP client connector
    ".jdbcResource":       "outbound",   # DB connections are always outbound
}

# Name-keyword fallback for non-standard resource extensions
_RES_KEYWORD_PROTO: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"kafka",             re.IGNORECASE), "Kafka"),
    (re.compile(r"\bhttp\b",          re.IGNORECASE), "REST"),
    (re.compile(r"\bjms\b|\bems\b",   re.IGNORECASE), "JMS"),
    (re.compile(r"\bftp\b|\bsftp\b",  re.IGNORECASE), "File"),
    (re.compile(r"\bjdbc\b",          re.IGNORECASE), "Database"),
    (re.compile(r"\bsap\b",           re.IGNORECASE), "SAP"),
    (re.compile(r"\bmqtt\b",          re.IGNORECASE), "MQTT"),
    (re.compile(r"\bsoap\b|\bwsdl\b", re.IGNORECASE), "SOAP"),
]


def _resource_proto(path: str) -> Optional[str]:
    """Return the protocol for a resource file path, or None if unrecognised."""
    _, ext = os.path.splitext(path.lower())
    if ext in _EXT_PROTO:
        return _EXT_PROTO[ext]
    name = os.path.basename(path)
    for pattern, proto in _RES_KEYWORD_PROTO:
        if pattern.search(name):
            return proto
    return None


def _is_http_resource(path: str) -> bool:
    _, ext = os.path.splitext(path.lower())
    return ext in (".httpConnResource".lower(), ".httpClientResource".lower())


def _is_jms_resource(path: str) -> bool:
    _, ext = os.path.splitext(path.lower())
    return ext in (".jmsConnResource".lower(), ".jndiConfigResource".lower())


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2 — Centralized protocol pattern catalog
#
# Single source of truth for all known BWCE activity names, organised by
# protocol and direction (inbound / outbound).
#
# Adding support for a new protocol or activity requires a single edit here.
# _INBOUND_ACTIVITIES and _OUTBOUND_ACTIVITIES are derived automatically.
#
# Each list entry is either:
#   • a TIBCO palette display name  (e.g. "HTTP Receiver")
#   • a Java class short name       (e.g. "HTTPReceiveActivity")
#   • a synthetic marker injected by the extractor (e.g. "RestBinding")
# ─────────────────────────────────────────────────────────────────────────────

KNOWN_PROTOCOL_PATTERNS: Dict[str, Dict[str, List[str]]] = {
    "REST": {
        "inbound": [
            # TIBCO palette display names
            "HTTP Receiver",
            # Java class short names
            "HTTPReceiveActivity",          # HTTP Receiver
            "HttpReceiveActivity",          # HTTP Receiver (alternate casing)
            # Synthetic — BWCE REST Binding process (injected by extractor.py)
            "RestBinding",
        ],
        "outbound": [
            # TIBCO palette display names
            "Send HTTP Request",
            "Send HTTP Response",
            "Invoke REST API",
            # Java class short names
            "HTTPClientActivity",           # Send HTTP Request
            "HttpClientActivity",           # Send HTTP Request (alternate casing)
            "HTTPSendReplyActivity",        # Send HTTP Response
            "RESTClientActivity",           # Invoke REST API
            "InvokeRESTAPI",                # Invoke REST API (observed label in CP_RestAPIInvoke.bwp)
            "InvokeRESTAPIActivity",        # Invoke REST API (Activity-suffix variant)
        ],
    },
    "JMS": {
        "inbound": [
            # TIBCO palette display names
            "Get JMS Queue Message",
            "JMS Receive Message",
            "JMS Request Reply",            # shared: also appears as outbound
            # Java class short names
            "JMSQueueGetter",               # Get JMS Queue Message
            "GetJMSQueueMessage",           # Get JMS Queue Message (alternate form)
            "JMSGetMessage",                # Get JMS Queue Message (variant)
            "JMSReceiveActivity",           # JMS Receive Message
            "JMSReceiveMessage",            # JMS Receive Message (no Activity suffix)
            "JMSReceiveMes",                # JMS Receive Message (truncated — observed in BW)
            "JMSRequestReplyActivity",      # JMS Request Reply (shared: also outbound)
            # Synthetic — injected from MP_JMSReceiver filename (extractor.py)
            "JMSReceiver",
        ],
        "outbound": [
            # TIBCO palette display names
            "JMS Send Message",
            "JMS Request Reply",            # shared: also appears as inbound
            "Reply to JMS Message",
            # Java class short names
            "JMSQueueSender",               # JMS Send Message
            "JMSSendMessage",               # JMS Send Message (no Activity suffix)
            "JMSSendMessageActivity",       # JMS Send Message (explicit Activity suffix)
            "JMSQueueSenderActivity",       # JMS Queue Sender (Activity suffix variant)
            "JMSRequestReplyActivity",      # JMS Request Reply (shared: also inbound)
            "JMSReplyActivity",             # Reply to JMS Message
        ],
    },
    "Kafka": {
        "inbound": [
            # TIBCO palette display names
            "Kafka Receive Message",
            "Kafka Get Messages",
            # Java class short names
            "KafkaReceiveMessageActivity",  # Kafka Receive Message
            "KafkaGetMessagesActivity",     # Kafka Get Messages
        ],
        "outbound": [
            # TIBCO palette display names
            "Kafka Send Message",
            # Java class short names
            "KafkaSendMessageActivity",     # Kafka Send Message
        ],
    },
    "File": {
        "inbound": [
            # TIBCO palette display names
            "FTP Get",
            "SFTP Get",
            # Java class short names
            "FTPGetActivity",               # FTP Get
            "SFTPGetActivity",              # SFTP Get
        ],
        "outbound": [
            # TIBCO palette display names
            "FTP Put",
            "SFTP Put",
            # Java class short names
            "FTPPutActivity",               # FTP Put
            "SFTPPutActivity",              # SFTP Put
        ],
    },
    "Database": {
        "inbound": [],
        "outbound": [
            # TIBCO palette display names
            "JDBC Update",
            "SQL Direct",
            # Java class short names
            "JDBCUpdateActivity",           # JDBC Update
            "JDBCGeneralQueryActivity",     # SQL Direct
            "JDBCSQLDirectActivity",        # SQL Direct (alternate)
        ],
    },
    "SAP": {
        "inbound": [
            # TIBCO palette display names
            "IDoc Listener",
            "RFC BAPI Listener",
            # Java class short names
            "SAPIDocListenerActivity",      # IDoc Listener
            "IDocListenerActivity",         # IDoc Listener (alternate)
            "SAPRFCListenerActivity",       # RFC BAPI Listener
            "RFCBAPIListenerActivity",      # RFC BAPI Listener (alternate)
        ],
        "outbound": [
            # TIBCO palette display names
            "Post IDoc to SAP",
            # Java class short names
            "SAPIDocPostActivity",          # Post IDoc to SAP
            "PostIDocToSAPActivity",        # Post IDoc to SAP (alternate)
        ],
    },
    "Messaging": {
        "inbound": [],
        "outbound": [
            # TIBCO palette display names
            "Publish",
            # Java class short names
            "PublishActivity",              # Publish
        ],
    },
}

# Flatten the catalog into the lookup dicts used by the detection engine.
# Dict comprehension preserves all entries; duplicate keys within one direction
# are not possible by construction (each name appears once per direction).
_INBOUND_ACTIVITIES: Dict[str, str] = {
    name: proto
    for proto, dirs in KNOWN_PROTOCOL_PATTERNS.items()
    for name in dirs.get("inbound", [])
}

_OUTBOUND_ACTIVITIES: Dict[str, str] = {
    name: proto
    for proto, dirs in KNOWN_PROTOCOL_PATTERNS.items()
    for name in dirs.get("outbound", [])
}


# ─────────────────────────────────────────────────────────────────────────────
# MULTI-LAYER DETECTION — Layers 2b, 3, 4
# ─────────────────────────────────────────────────────────────────────────────

# Confidence weight per detection layer.  Higher = stronger signal.
_CONF_WEIGHT: Dict[str, int] = {
    "activity":       95,   # Layer 1  — exact whitelist activity match
    "resource_type":  85,   # Layer 2b — BW SharedResource XML type name
    "resource_ext":   80,   # Layer 2a — resource file extension mapping
    "module_prop":    50,   # Layer 3  — process property name keyword
    "process_naming": 30,   # Layer 4  — process filename heuristic
}

# Minimum supplemental confidence needed to fill an Unknown gap.
_SUPP_THRESHOLD = 70

# ── Layer 2b: BW SharedResource type name → protocol ─────────────────────────
# Root element names / type-attribute last-segments extracted by extractor.py.
_BW_RESOURCE_TYPE_CATALOG: Dict[str, str] = {
    # HTTP / REST
    "HTTPClientConnectionResource": "REST",
    "HTTPClientResource":           "REST",
    "HTTPServerConnectionResource": "REST",
    "HTTPConnectorConfig":          "REST",
    "HTTPSharedResource":           "REST",
    # JMS
    "JMSConnectionResource":        "JMS",
    "JmsConnectionResource":        "JMS",
    "EmsConnectionResource":        "JMS",
    "JNDIConfigurationResource":    "JMS",
    "JMSSharedResource":            "JMS",
    # File / SFTP / FTP
    "SFTPConnectionResource":       "File",
    "SFTPClientConnectionResource": "File",
    "FTPClientConnectionResource":  "File",
    "FTPClientResource":            "File",
    "SFTPSharedResource":           "File",
    # Kafka
    "KafkaConnectionResource":      "Kafka",
    "KafkaSharedResource":          "Kafka",
    "KafkaPublisherResource":       "Kafka",
    # Database / JDBC
    "JDBCConnectionResource":       "Database",
    "DatabaseConnectionResource":   "Database",
    "JDBCSharedResource":           "Database",
    # SAP
    "SAPConnectionResource":        "SAP",
    "SAPSharedResource":            "SAP",
    # MQTT
    "MQTTConnectionResource":       "MQTT",
    "MQTTSharedResource":           "MQTT",
    # SOAP
    "SOAPConnectionResource":       "SOAP",
    "SOAPSharedResource":           "SOAP",
}

# Per-resource-type direction hints used by Layer 2b directional scoring.
# "outbound" = client resource connecting OUT to a service (target evidence).
# "inbound"  = server resource accepting incoming connections (source evidence).
# None       = symmetric / ambiguous — direction must come from activity signals.
_RESOURCE_DIRECTION_HINTS: Dict[str, Optional[str]] = {
    # HTTP
    "HTTPClientConnectionResource":    "outbound",
    "HTTPClientResource":              "outbound",
    "HTTPServerConnectionResource":    "inbound",
    "HTTPConnectorConfig":             "inbound",
    "HTTPSharedResource":              None,
    # File / SFTP / FTP (all "client" connectors → outbound)
    "SFTPConnectionResource":          "outbound",
    "SFTPClientConnectionResource":    "outbound",
    "FTPClientConnectionResource":     "outbound",
    "FTPClientResource":               "outbound",
    "SFTPSharedResource":              None,
    # Kafka
    "KafkaPublisherResource":          "outbound",
    "KafkaConnectionResource":         None,
    "KafkaSharedResource":             None,
    # Database / JDBC — always a client calling outbound
    "JDBCConnectionResource":          "outbound",
    "DatabaseConnectionResource":      "outbound",
    "JDBCSharedResource":              "outbound",
    # JMS — symmetric; direction comes from listener/sender activity signals
    "JMSConnectionResource":           None,
    "JmsConnectionResource":           None,
    "EmsConnectionResource":           None,
    "JNDIConfigurationResource":       None,
    "JMSSharedResource":               None,
    # SAP
    "SAPConnectionResource":           None,
    "SAPSharedResource":               None,
    # MQTT / SOAP
    "MQTTConnectionResource":          None,
    "MQTTSharedResource":              None,
    "SOAPConnectionResource":          None,
    "SOAPSharedResource":              None,
}

# Generic/shared HTTP infrastructure resources that appear in many projects
# regardless of whether REST is the actual business integration target.  When a
# protocol's ONLY outbound target evidence comes from entries in this set it is
# treated as a lower-priority target candidate than one with dedicated
# business-flow resources (e.g. SFTPConnectionResource, KafkaConnectionResource).
_GENERIC_HTTP_RESOURCE_TYPES: frozenset = frozenset({
    "HTTPClientConnectionResource",
    "HTTPClientResource",
    "HTTPSharedResource",
    "HTTPConnectorConfig",
})

# Palette namespace keyword (from __ns__<keyword> markers) → protocol.
_NS_KEYWORD_PROTO: Dict[str, str] = {
    "http":  "REST",   "rest":  "REST",
    "jms":   "JMS",    "ems":   "JMS",
    "kafka": "Kafka",
    "ftp":   "File",   "sftp":  "File",
    "jdbc":  "Database",
    "sap":   "SAP",
    "mqtt":  "MQTT",
    "soap":  "SOAP",   "wsdl":  "SOAP",
}

# ── Layer 4: Process filename → protocol heuristics ──────────────────────────
# Tuple: (compiled_pattern, protocol, direction)
# "direction" is informational only — does not override Layer 1 detection.
_PROCESS_NAME_PATTERNS: List[Tuple[re.Pattern, str, str]] = [
    # REST outbound (CP_ = callable process)
    (re.compile(r"cp_?rest(?:api|invoke|call|request|send)", re.IGNORECASE),    "REST",     "outbound"),
    # REST inbound (MP_ = main process)
    (re.compile(r"mp_?rest(?:receive|listen|inbound|bind)",  re.IGNORECASE),    "REST",     "inbound"),
    # File / SFTP outbound
    (re.compile(r"cp_?sftp(?:put|rename|move|deliver|upload)", re.IGNORECASE),  "File",     "outbound"),
    (re.compile(r"cp_?ftp(?:put|upload|deliver)",              re.IGNORECASE),  "File",     "outbound"),
    # File / SFTP inbound
    (re.compile(r"mp_?sftp(?:get|pick|poll|download|read)",  re.IGNORECASE),    "File",     "inbound"),
    (re.compile(r"mp_?ftp(?:get|poll|download)",             re.IGNORECASE),    "File",     "inbound"),
    # Kafka outbound
    (re.compile(r"cp_?kafka(?:publish|produce|send)",        re.IGNORECASE),    "Kafka",    "outbound"),
    # Kafka inbound
    (re.compile(r"mp_?kafka(?:consume|receive|subscribe)",   re.IGNORECASE),    "Kafka",    "inbound"),
    # Database outbound
    (re.compile(r"cp_?(?:jdbc|sql|db)(?:update|query|insert|call)", re.IGNORECASE), "Database", "outbound"),
    # SAP outbound
    (re.compile(r"cp_?sap(?:post|invoke|send|idoc)",         re.IGNORECASE),    "SAP",      "outbound"),
    # SAP inbound
    (re.compile(r"mp_?sap(?:idoc|rfc|bapi|receive|listen)",  re.IGNORECASE),    "SAP",      "inbound"),
]


# ─────────────────────────────────────────────────────────────────────────────
# Evidence + confidence helpers
# ─────────────────────────────────────────────────────────────────────────────

def _compute_confidence(weights: List[int]) -> int:
    """
    Compute overall confidence (0–98) from a list of per-layer weights.

    Formula: highest single-layer weight + 4 pts per additional corroborating
    layer, capped at 98 (100 is intentionally reserved for "absolute certainty").
    """
    if not weights:
        return 0
    base    = max(weights)
    n_extra = len(weights) - 1
    return min(98, base + n_extra * 4)


def _collect_activity_evidence(
    process_activities: Dict[str, List[str]],
) -> Tuple[Dict[str, List[str]], Dict[str, int], Dict[str, List[int]], Dict[str, List[int]]]:
    """
    Build Layer 1 evidence and confidence scores from process activity names.

    Returns:
        evidence:       {protocol: ["Activity: <name> (inbound|outbound, <file>)", ...]}
        confidence:     {protocol: score}
        src_weight_acc: {protocol: [weights]}  — inbound (source) activity signals
        tgt_weight_acc: {protocol: [weights]}  — outbound (target) activity signals
    """
    evidence:       Dict[str, List[str]]  = {}
    weight_acc:     Dict[str, List[int]]  = {}
    src_weight_acc: Dict[str, List[int]]  = {}
    tgt_weight_acc: Dict[str, List[int]]  = {}

    for file_path, acts in process_activities.items():
        bname = os.path.basename(file_path)
        for act in acts:
            normalized = act.replace("Activity", "").strip()

            for lookup_name, direction, catalog in [
                (act,        "inbound",  _INBOUND_ACTIVITIES),
                (normalized, "inbound",  _INBOUND_ACTIVITIES),
                (act,        "outbound", _OUTBOUND_ACTIVITIES),
                (normalized, "outbound", _OUTBOUND_ACTIVITIES),
            ]:
                proto = catalog.get(lookup_name)
                if not proto:
                    continue
                if proto not in evidence:
                    evidence[proto]       = []
                    weight_acc[proto]     = []
                    src_weight_acc[proto] = []
                    tgt_weight_acc[proto] = []
                line = f"Activity: {act} ({direction}, {bname})"
                if line not in evidence[proto]:
                    evidence[proto].append(line)
                    w = _CONF_WEIGHT["activity"]
                    weight_acc[proto].append(w)
                    if direction == "inbound":
                        src_weight_acc[proto].append(w)
                    else:
                        tgt_weight_acc[proto].append(w)
                break   # stop after first hit per (act, direction) pair

    confidence = {p: _compute_confidence(w) for p, w in weight_acc.items()}
    return evidence, confidence, src_weight_acc, tgt_weight_acc


def _collect_supplemental_evidence(
    resource_by_file:   Dict[str, List[dict]],
    bw_resource_types:  List[str],
    process_by_file:    Dict[str, List[dict]],
    process_activities: Dict[str, List[str]],
) -> Tuple[Dict[str, List[str]], Dict[str, int], Dict[str, List[int]], Dict[str, List[int]]]:
    """
    Collect Layers 2a, 2b, 3, 4 supplemental evidence for protocol inference.

    Returns:
        evidence:       {protocol: [reason_string, ...]}
        confidence:     {protocol: score}
        src_weight_acc: {protocol: [weights]}  — inbound-directed signals (Layers 2a/2b/4)
        tgt_weight_acc: {protocol: [weights]}  — outbound-directed signals (Layers 2a/2b/4)
    """
    evidence:       Dict[str, List[str]] = {}
    weight_acc:     Dict[str, List[int]] = {}
    src_weight_acc: Dict[str, List[int]] = {}
    tgt_weight_acc: Dict[str, List[int]] = {}

    _LAYER_LABELS = {
        "resource_ext":   "Resource Extension",
        "resource_type":  "BW Resource Type",
        "module_prop":    "Module Property",
        "process_naming": "Process Naming",
    }

    def _add(proto: str, layer: str, detail: str, direction: Optional[str] = None) -> None:
        if proto not in evidence:
            evidence[proto]       = []
            weight_acc[proto]     = []
            src_weight_acc[proto] = []
            tgt_weight_acc[proto] = []
        label = _LAYER_LABELS.get(layer, layer.title())
        line  = f"{label}: {detail}"
        if line not in evidence[proto]:
            evidence[proto].append(line)
            w = _CONF_WEIGHT.get(layer, 10)
            weight_acc[proto].append(w)
            if direction == "inbound":
                src_weight_acc[proto].append(w)
            elif direction == "outbound":
                tgt_weight_acc[proto].append(w)

    # ── Layer 2a: resource file extension ─────────────────────────────────────
    for path in resource_by_file:
        # Framework/infrastructure resource files (FW*, Framework*) are not
        # business integration connections and must not activate protocols.
        if _is_framework_property(os.path.basename(path)):
            continue
        proto = _resource_proto(path)
        if proto:
            ext       = os.path.splitext(path)[1] or ("." + path.rsplit(".", 1)[-1])
            direction = _EXT_DIRECTION.get(ext.lower())
            _add(proto, "resource_ext", ext, direction)

    # ── Layer 2b: BW SharedResource type names + namespace keywords ───────────
    for type_signal in bw_resource_types:
        if type_signal.startswith("__ns__"):
            keyword = type_signal[6:]
            proto   = _NS_KEYWORD_PROTO.get(keyword)
            if proto:
                _add(proto, "resource_type", f"palette/{keyword} namespace")
        else:
            # Framework/infrastructure resource types (FW*, Framework*) must not
            # contribute to protocol activation or confidence scoring.  The keyword
            # fallback below is particularly susceptible: FWLogHTTPClient and
            # FrameworkRestConnection both match the HTTP/REST keyword rules and
            # would incorrectly activate REST in JMS→FILE/SFTP projects.
            if _is_framework_property(type_signal):
                continue
            proto = _BW_RESOURCE_TYPE_CATALOG.get(type_signal)
            if proto:
                direction = _RESOURCE_DIRECTION_HINTS.get(type_signal)
                _add(proto, "resource_type", type_signal, direction)
            else:
                # Keyword-based fallback for unknown type names.
                # File/Database/SAP resources are always outbound client connections;
                # assign outbound direction so they compete correctly in target selection.
                for keywords, p in _NAME_PROTO_RULES:
                    if any(kw in type_signal.upper() for kw in keywords):
                        fallback_dir = "outbound" if p in _KEYWORD_OUTBOUND_PROTOS else None
                        _add(p, "resource_type", type_signal, fallback_dir)
                        break

    # ── Layer 3: module property name keywords from process files ─────────────
    # Properties reinforce global protocol confidence but carry no directional
    # signal — direction is established by Layers 1, 2, and 4 only.
    seen_props: Set[str] = set()
    for tokens in process_by_file.values():
        for tok in tokens:
            pname = (tok.get("property_name") or "").strip()
            if not pname or pname in seen_props or _is_framework_property(pname):
                continue
            seen_props.add(pname)
            proto = _name_protocol(pname)
            if proto:
                _add(proto, "module_prop", pname)

    # ── Layer 4: process filename heuristics ──────────────────────────────────
    for file_path in process_activities:
        bname = os.path.basename(file_path)
        for pattern, proto, direction in _PROCESS_NAME_PATTERNS:
            if pattern.search(bname):
                _add(proto, "process_naming", bname, direction)
                break  # one match per file

    confidence = {p: _compute_confidence(w) for p, w in weight_acc.items()}
    return evidence, confidence, src_weight_acc, tgt_weight_acc


def _detect_from_activities(
    process_activities: Dict[str, List[str]],
    all_protos: Set[str],
) -> Tuple[str, str]:
    """
    Determine source and target protocols using exact activity name matching.

    Rules (per design spec):
      1. Iterate all process_activities.
      2. First matching INBOUND activity → source_protocol.
      3. First matching OUTBOUND activity → target_protocol.
      4. If target_protocol is still Unknown after scanning all activities:
           target_protocol = first(sorted(all_protos - {source_protocol}))

    For each activity two forms are tried (in order, stopping at first hit):
      a. Exact name            — e.g. "JMSQueueSenderActivity"
      b. Without "Activity"    — e.g. "JMSQueueSender"
    This handles variation in the Activity suffix without introducing
    substring or heuristic logic.

    Returns (source_protocol, target_protocol); 'Unknown' when undetermined.
    """
    source_protocol = "Unknown"
    target_protocol = "Unknown"

    for file_path, activities in process_activities.items():
        _log.debug("activities for detection: %s: %s", file_path, activities)

    # ── Exact + normalized lookup ─────────────────────────────────────────────
    for activities in process_activities.values():
        for act in activities:
            # Normalized form: strip trailing "Activity" (e.g. JMSSendMessageActivity
            # → JMSSendMessage).  Guard ensures we only do a second lookup when the
            # name actually changed, avoiding a redundant dict hit.
            normalized = act.replace("Activity", "").strip()

            if source_protocol == "Unknown":
                if act in _INBOUND_ACTIVITIES:
                    source_protocol = _INBOUND_ACTIVITIES[act]
                elif normalized != act and normalized in _INBOUND_ACTIVITIES:
                    source_protocol = _INBOUND_ACTIVITIES[normalized]

            if target_protocol == "Unknown":
                if act in _OUTBOUND_ACTIVITIES:
                    target_protocol = _OUTBOUND_ACTIVITIES[act]
                elif normalized != act and normalized in _OUTBOUND_ACTIVITIES:
                    target_protocol = _OUTBOUND_ACTIVITIES[normalized]

        if source_protocol != "Unknown" and target_protocol != "Unknown":
            break

    _log.debug(
        "detected: source_protocol=%r, target_protocol=%r",
        source_protocol, target_protocol,
    )

    # Fallback rule: if target undetermined, pick from remaining detected protocols
    if target_protocol == "Unknown" and source_protocol != "Unknown":
        remaining = sorted(all_protos - {source_protocol})
        if remaining:
            target_protocol = remaining[0]

    return source_protocol, target_protocol


def _detect_from_resources(
    resource_by_file: Dict[str, List[dict]]
) -> Tuple[str, str, Set[str]]:
    """
    Simplified resource-based fallback:
      HTTP resource  → Source = REST
      JMS resource   → Target = JMS
      Single protocol → Source = Target = that protocol
    Returns (source, target, all_detected).
    """
    all_protos: Set[str] = set()
    has_http = False
    has_jms  = False

    for path in resource_by_file:
        proto = _resource_proto(path)
        if proto:
            all_protos.add(proto)
        if _is_http_resource(path):
            has_http = True
        if _is_jms_resource(path):
            has_jms = True

    if has_http and has_jms:
        return "REST", "JMS", all_protos
    if has_http:
        return "REST", "REST", all_protos
    if has_jms:
        return "JMS", "JMS", all_protos
    if len(all_protos) == 1:
        p = next(iter(all_protos))
        return p, p, all_protos
    if len(all_protos) > 1:
        ps = sorted(all_protos)
        return ps[0], ps[-1], all_protos
    return "Unknown", "Unknown", all_protos


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4 — Property name → protocol classification
# ─────────────────────────────────────────────────────────────────────────────

# Keyword sets for property / config-key name classification
_NAME_PROTO_RULES: List[Tuple[Set[str], str]] = [
    ({"KAFKA"},                                                          "Kafka"),
    ({"HTTP", "HTTPS", "REST"},                                          "REST"),
    ({"JMS", "EMS", "JNDI"},                                             "JMS"),
    ({"FTP", "SFTP"},                                                    "File"),
    ({"JDBC", "DATABASE", "ORACLE", "MYSQL", "POSTGRES", "MSSQL"},       "Database"),
    ({"SAP"},                                                             "SAP"),
    ({"MQTT"},                                                            "MQTT"),
    ({"SOAP", "WSDL"},                                                    "SOAP"),
]

# Protocols for which keyword-matched resource types (Layer 2b fallback) are
# always outbound client connections.  When a resource type name is not found
# in _BW_RESOURCE_TYPE_CATALOG but matches a keyword, these protocols receive an
# "outbound" direction hint so they participate correctly in target selection.
# HTTP/REST and JMS are excluded because their direction is ambiguous (servers vs
# clients); File/Database/SAP connections are exclusively client-side (outbound).
_KEYWORD_OUTBOUND_PROTOS: frozenset = frozenset({"File", "Database", "SAP"})

_DB_PREFIX_RE = re.compile(r"(?:^|(?<=[a-z_.]))DB(?=[A-Z_.]|$)")


def _name_protocol(name: str) -> Optional[str]:
    """
    Return the protocol associated with a token / property / config-key name.
    Returns None when no clear protocol signal is detected (generic names).
    Only names with an unambiguous protocol keyword are classified.
    """
    upper = name.upper()
    for keywords, proto in _NAME_PROTO_RULES:
        if any(kw in upper for kw in keywords):
            return proto
    # "DB" as a genuine segment prefix (e.g. DBConnectionString, DB_HOST)
    if _DB_PREFIX_RE.search(name):
        return "Database"
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Framework / utility property exclusion
# ─────────────────────────────────────────────────────────────────────────────
# Properties whose names begin with these prefixes belong to shared framework
# or monitoring utilities (e.g. FWErrorHTTPClient, FWLogHTTPClient,
# FWRestInvokeTimeOut).  They are not business-integration protocol properties
# and must not trigger protocol mismatch violations regardless of the active
# source/target protocol set.
#
# Matching is case-insensitive so "FW", "fw", "Framework", "FRAMEWORK" all
# resolve to the same exclusion.

_FW_PREFIXES: Tuple[str, ...] = ("FW", "FRAMEWORK")


def _is_framework_property(name: str) -> bool:
    """Return True when *name* belongs to a framework/utility namespace."""
    upper = name.upper()
    return any(upper.startswith(p) for p in _FW_PREFIXES)


def _outbound_business_flow_tier(
    proto: str,
    act_evidence:  Dict[str, List[str]],
    supp_evidence: Dict[str, List[str]],
) -> int:
    """
    Return the business-flow priority tier (3 = highest, 0 = lowest) for a
    protocol when selecting the outbound target slot.  Used as the primary sort
    key so genuine business-integration evidence beats generic HTTP-utility
    resources in tie-breaking scenarios.

    Tier 3 — has an explicit outbound activity (e.g. InvokeRESTAPI, SFTPPutActivity)
    Tier 2 — has a dedicated, non-generic outbound resource (e.g. SFTPConnectionResource)
    Tier 1 — has outbound process naming only (e.g. CP_SFTPPutTmp)
    Tier 0 — outbound evidence is generic/utility HTTP resources alone
    """
    for line in act_evidence.get(proto, []):
        if "(outbound," in line:
            return 3

    tier = 0
    for line in supp_evidence.get(proto, []):
        if line.startswith("BW Resource Type:"):
            rtype = line.split(":", 1)[1].strip()
            if rtype not in _GENERIC_HTTP_RESOURCE_TYPES:
                tier = max(tier, 2)
        elif line.startswith("Process Naming:"):
            tier = max(tier, 1)
    return tier


# ─────────────────────────────────────────────────────────────────────────────
# STEP 5 — Validation scope: env_config + invalid_tokens only
# ─────────────────────────────────────────────────────────────────────────────

def _collect_violations(
    env_config:     Dict[str, Dict[str, str]],
    invalid_tokens: List[dict],
    allowed:        Set[str],
) -> Tuple[List[dict], List[str]]:
    """
    Check config keys and invalid tokens against the allowed protocol set.

    Returns:
        violations                  — property dicts for protocol mismatch issues
        ignored_framework_properties — names skipped because they carry a framework
                                       utility prefix (FW / Framework); informational only

    Framework/utility properties are excluded from mismatch checks — they belong
    to shared infrastructure (e.g. FWLogHTTPClient, FWRestInvokeTimeOut) and must
    not trigger governance violations regardless of the active protocol set.
    """
    violations: List[dict] = []
    ignored_fw: List[str]  = []
    seen:       Set[str]   = set()
    seen_fw:    Set[str]   = set()

    # Config keys from all environments
    for env_name, kv in (env_config or {}).items():
        for key in kv:
            if key in seen or key in seen_fw:
                continue
            if _is_framework_property(key):          # ← framework exclusion
                seen_fw.add(key)
                ignored_fw.append(key)
                _log.debug("framework utility property excluded from governance: %s", key)
                continue
            proto = _name_protocol(key)
            if proto and proto not in allowed:
                seen.add(key)
                violations.append({
                    "property_name":     key,
                    "property_protocol": proto,
                    "context":           f"config:{env_name}",
                    "issue": (
                        f"Property belongs to {proto} but active protocols "
                        f"are: {', '.join(sorted(allowed))}"
                    ),
                })

    # Tokenised properties that failed SUBSTVAR check
    for item in (invalid_tokens or []):
        name = item.get("token_name", "")
        if not name or name in seen or name in seen_fw:
            continue
        if _is_framework_property(name):             # ← framework exclusion
            seen_fw.add(name)
            ignored_fw.append(name)
            _log.debug("framework utility token excluded from governance: %s", name)
            continue
        proto = _name_protocol(name)
        if proto and proto not in allowed:
            seen.add(name)
            violations.append({
                "property_name":     name,
                "property_protocol": proto,
                "context":           "tokenized",
                "issue": (
                    f"Property belongs to {proto} but active protocols "
                    f"are: {', '.join(sorted(allowed))}"
                ),
            })

    return violations, sorted(ignored_fw)


# ─────────────────────────────────────────────────────────────────────────────
# PUBLIC ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

def detect_protocol_violations(
    resource_by_file:   Dict[str, List[dict]],
    process_by_file:    Optional[Dict[str, List[dict]]] = None,
    process_activities: Optional[Dict[str, List[str]]]  = None,
    validation_global:  Optional[dict]                  = None,
    env_config:         Optional[Dict[str, Dict[str, str]]] = None,
    substvar_tokens:    Optional[List[str]]             = None,   # kept for compat
    bw_resource_types:  Optional[List[str]]             = None,   # Layer 2b signals
) -> dict:
    """
    Full protocol governance check with strict-activation multi-layer inference.

    Detection layers (in priority order):
      Layer 1  Activity Detection    — PRIMARY; results never overridden.
      Layer 2a Resource Extension    — PRIMARY ACTIVATOR; can activate protocols.
      Layer 2b BW Resource Type      — PRIMARY ACTIVATOR; can activate protocols.
      Layer 3  Module Properties     — SECONDARY REINFORCER; cannot activate alone.
      Layer 4  Process Naming        — SECONDARY REINFORCER; cannot activate alone.

    Activation gating:
      A protocol is PRIMARY-ACTIVATED only when it has activity OR resource
      evidence (Layers 1, 2a, 2b).  Module properties and process naming (Layers
      3, 4) NEVER activate a protocol on their own — they only reinforce and
      explain already-activated protocols.

    Gap-filling respects gating: candidates for filling an Unknown slot are
    restricted to primary-activated protocols with confidence ≥ _SUPP_THRESHOLD.

    Evidence output: secondary-only evidence is suppressed for protocols that
    lack a primary activator, preventing protocol inflation in the UI.

    Validation scope (unchanged):
      ✅ env_config keys (config properties per environment)
      ✅ invalid_tokens from validation_global
      ❌ substvar_tokens, valid_hardcoded, should_be_tokenized — excluded

    Returns all existing fields plus:
      "protocol_confidence": {protocol: score (0–98)}  — primary-activated only
      "detection_evidence":  {protocol: [reason_string, ...]}  — primary-activated only
    """
    resources  = resource_by_file   or {}
    activities = process_activities or {}
    vg         = validation_global  or {}
    env_cfg    = env_config         or {}
    proc_files = process_by_file    or {}
    bw_types   = bw_resource_types  or []

    # ── Step 1: Collect all protocols from resource file extensions ───────────
    all_protos: Set[str] = set()
    for path in resources:
        proto = _resource_proto(path)
        if proto:
            all_protos.add(proto)

    # ── Step 2: Layer 1 — primary activity-based detection (UNCHANGED) ────────
    source_protocol, target_protocol = _detect_from_activities(activities, all_protos)

    # ── Step 3: Collect multi-layer evidence (Layers 1–4) ────────────────────
    act_evidence,  act_confidence,  act_src_w,  act_tgt_w  = _collect_activity_evidence(activities)
    supp_evidence, supp_confidence, supp_src_w, supp_tgt_w = _collect_supplemental_evidence(
        resources, bw_types, proc_files, activities,
    )

    # ── Step 3b: Strict-activation gating ───────────────────────────────────────
    # Determine which protocols are PRIMARY-ACTIVATED, i.e. backed by at least
    # one strong signal: activity (Layer 1) or resource evidence (Layers 2a/2b).
    # Module properties and process naming NEVER activate protocols on their own.

    # Evidence line prefixes that count as primary activators
    _PRIMARY_PREFIXES = ("Resource Extension:", "BW Resource Type:")

    primary_activated: Set[str] = set()

    # Layer 1 — activities are always primary activators
    primary_activated.update(act_evidence.keys())

    # Layers 2a + 2b — resource evidence is a primary activator
    for proto, lines in supp_evidence.items():
        if any(line.startswith(_PRIMARY_PREFIXES) for line in lines):
            primary_activated.add(proto)

    # ── Step 3c: Merge evidence, restricted to primary-activated protocols ──────
    # Secondary-only evidence (module props / process naming) is kept for
    # primary-activated protocols (adds confidence + explainability) but is
    # entirely suppressed for protocols that have no primary activator.

    all_evidence:    Dict[str, List[str]] = {}
    all_weights_acc: Dict[str, List[int]] = {}

    _LAYER_WEIGHT_MAP = {
        "BW Resource Type":  "resource_type",
        "Resource Extension": "resource_ext",
        "Module Property":   "module_prop",
        "Process Naming":    "process_naming",
    }

    for proto in primary_activated:
        lines: List[str] = act_evidence.get(proto, []) + supp_evidence.get(proto, [])
        all_evidence[proto] = lines

        act_w = [_CONF_WEIGHT["activity"]] * len(act_evidence.get(proto, []))
        supp_w: List[int] = []
        for line in supp_evidence.get(proto, []):
            layer_key = next(
                (lk for lbl, lk in _LAYER_WEIGHT_MAP.items()
                 if line.startswith(lbl + ":")),
                None,
            )
            supp_w.append(_CONF_WEIGHT.get(layer_key, 10) if layer_key else 10)
        all_weights_acc[proto] = act_w + supp_w

    all_confidence: Dict[str, int] = {
        p: _compute_confidence(w) for p, w in all_weights_acc.items() if w
    }

    # ── Step 3d: Directional confidence — source (inbound) and target (outbound)
    # Merge inbound/outbound weight accumulators from Layer 1 (activities) and
    # Layers 2a/2b/4 (resources + process naming) for primary-activated protocols.
    # Layer 3 (module properties) is intentionally excluded — properties carry no
    # directional signal and must not influence source/target slot assignment.

    all_source_confidence: Dict[str, int] = {}
    all_target_confidence: Dict[str, int] = {}

    for proto in primary_activated:
        src_w = act_src_w.get(proto, []) + supp_src_w.get(proto, [])
        tgt_w = act_tgt_w.get(proto, []) + supp_tgt_w.get(proto, [])
        if src_w:
            all_source_confidence[proto] = _compute_confidence(src_w)
        if tgt_w:
            all_target_confidence[proto] = _compute_confidence(tgt_w)

    # ── Step 4: Fill Unknown gaps — only primary-activated candidates ──────────
    # Layer 1 results are NEVER overridden; only Unknown slots are filled.
    # Candidates are restricted to primary_activated so that module-property-only
    # or process-naming-only protocols can never inflate the active protocol set.

    if source_protocol == "Unknown" and target_protocol == "Unknown":
        # No activity match — existing resource-based fallback runs first
        source_protocol, target_protocol, _ = _detect_from_resources(resources)

        # If still unknown, prefer directional confidence; fall back to global
        if source_protocol == "Unknown" and all_confidence:
            src_directed = {
                p: c for p, c in all_source_confidence.items()
                if c >= _SUPP_THRESHOLD
            }
            if src_directed:
                source_protocol = max(src_directed, key=src_directed.get)
            else:
                best = max(all_confidence, key=all_confidence.get)
                if all_confidence[best] >= _SUPP_THRESHOLD:
                    source_protocol = best
                    target_protocol = best   # symmetric when no directional data

        # Source identified above; fill target from outbound-directed evidence
        if source_protocol != "Unknown" and target_protocol == "Unknown":
            tgt_directed = {
                p: c for p, c in all_target_confidence.items()
                if p != source_protocol and c >= _SUPP_THRESHOLD
            }
            if tgt_directed:
                target_protocol = max(
                    tgt_directed,
                    key=lambda p: (
                        _outbound_business_flow_tier(p, act_evidence, supp_evidence),
                        tgt_directed[p],
                    ),
                )
            elif all_confidence:
                candidates = {
                    p: c for p, c in all_confidence.items()
                    if p != source_protocol and c >= _SUPP_THRESHOLD
                }
                if candidates:
                    target_protocol = max(
                        candidates,
                        key=lambda p: (
                            _outbound_business_flow_tier(p, act_evidence, supp_evidence),
                            candidates[p],
                        ),
                    )

    elif source_protocol != "Unknown" and target_protocol == "Unknown":
        # Prefer protocols with outbound-directed evidence (Layer 1 outbound
        # activities + directional resource types + CP_* process names).
        # Apply business-flow prioritization so explicit integration evidence
        # (dedicated resources, outbound activities) beats generic HTTP-utility
        # evidence (HTTPClientConnectionResource used as shared infrastructure).
        tgt_directed = {
            p: c for p, c in all_target_confidence.items()
            if p != source_protocol and c >= _SUPP_THRESHOLD
        }
        if tgt_directed:
            target_protocol = max(
                tgt_directed,
                key=lambda p: (
                    _outbound_business_flow_tier(p, act_evidence, supp_evidence),
                    tgt_directed[p],
                ),
            )
        else:
            candidates = {
                p: c for p, c in all_confidence.items()
                if p != source_protocol and c >= _SUPP_THRESHOLD
            }
            if candidates:
                target_protocol = max(
                    candidates,
                    key=lambda p: (
                        _outbound_business_flow_tier(p, act_evidence, supp_evidence),
                        candidates[p],
                    ),
                )

    # ── Step 5: Allowed protocol set ─────────────────────────────────────────
    allowed: Set[str] = set()
    if source_protocol != "Unknown":
        allowed.add(source_protocol)
    if target_protocol != "Unknown":
        allowed.add(target_protocol)

    if not allowed:
        return {
            "source_protocol":              "Unknown",
            "target_protocol":              "Unknown",
            "protocols_detected":           sorted(all_protos),
            "protocol_violations":          [],
            "ignored_framework_properties": [],
            "protocol_confidence":          all_confidence,
            "source_confidence":            all_source_confidence,
            "target_confidence":            all_target_confidence,
            "detection_evidence":           all_evidence,
            "status":                       "PASS",
            "message":                      "No protocols detected — governance skipped.",
        }

    # ── Steps 6 + 7: Validate env_config + invalid_tokens (unchanged) ─────────
    invalid_tokens         = vg.get("invalid_tokens", [])
    violations, ignored_fw = _collect_violations(env_cfg, invalid_tokens, allowed)

    if violations:
        count  = len(violations)
        status = "FAIL"
        message = (
            f"{count} module propert{'y' if count == 1 else 'ies'} not related "
            f"to the detected protocols ({', '.join(sorted(allowed))})"
        )
    else:
        status  = "PASS"
        message = (
            f"No unrelated protocol module properties detected "
            f"(active: {', '.join(sorted(allowed))})"
        )

    return {
        "source_protocol":              source_protocol,
        "target_protocol":              target_protocol,
        "protocols_detected":           sorted(all_protos),
        "protocol_violations":          violations,
        "ignored_framework_properties": ignored_fw,
        "protocol_confidence":          all_confidence,
        "source_confidence":            all_source_confidence,
        "target_confidence":            all_target_confidence,
        "detection_evidence":           all_evidence,
        "status":                       status,
        "message":                      message,
    }

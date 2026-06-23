"""
Handles ZIP extraction and per-file-type token extraction for BWCE projects.

Three extraction strategies are strictly separated — never mixed:

  Process files (.bwp, .bwm)
      Hybrid extraction: lightweight XML metadata pass + regex token fallback.
      Phase 1 — ElementTree parse (best effort) extracts structured property
                 metadata: property_name, property_value, is_tokenized, token_name.
      Phase 2 — Regex scan of the raw text captures any %%TOKEN%% not covered
                 by Phase 1 (attributes, malformed XML, non-standard layouts).
      XML parse failures are silently swallowed; Phase 2 always runs.

  Resource files (.httpClientResource, .jmsConnResource, etc.)
      XML parse of <substitutionBindings propName="..."> attributes only.
      The last non-empty path segment of propName becomes the token name.
      Files are identified by content (XML with substitutionBindings),
      not by extension — see scanner.py for detection logic.

  SUBSTVAR files (.substvar)
      Regex scan for #TOKEN# patterns. The resulting set is the authoritative
      reference list against which all process and resource tokens are validated.
"""

import logging
import os
import re
import sys
import string
import random
import xml.etree.ElementTree as ET
import zipfile
import tempfile
from pathlib import Path
from typing import List, Set


# Windows MAX_PATH is 260 chars (including the null terminator, so effective
# maximum is 259 printable characters).
_WIN_MAX_PATH = 259

_log = logging.getLogger(__name__)


def _apply_win_longpath(raw: str) -> str:
    """Prepend \\\\?\\ prefix on Windows to bypass the 260-char MAX_PATH limit."""
    if sys.platform != "win32":
        return raw
    abs_path = os.path.abspath(raw)
    return abs_path if abs_path.startswith("\\\\?\\") else "\\\\?\\" + abs_path


def _extract_safe(zf: "zipfile.ZipFile", dest_dir: str) -> None:
    """
    Extract every entry in *zf* to *dest_dir* without using extractall().

    Each file is written individually via open(..., "wb") so Windows
    extended-length path names (\\\\?\\...) can be applied per-entry,
    bypassing the 260-character MAX_PATH limit that causes extractall() to
    silently fail on deeply-nested BWCE project ZIPs.
    """
    base = os.path.abspath(dest_dir)

    for entry in zf.infolist():
        # Normalise internal ZIP path separators to the OS separator
        parts = [p for p in entry.filename.replace("\\", "/").split("/") if p]
        if not parts:
            continue

        raw_dest = os.path.join(base, *parts)
        raw_parent = os.path.dirname(raw_dest)

        # Directory entries (trailing "/" → empty last segment after split)
        is_dir = entry.filename.endswith("/") or entry.is_dir()
        if is_dir:
            os.makedirs(_apply_win_longpath(raw_dest), exist_ok=True)
            continue

        os.makedirs(_apply_win_longpath(raw_parent), exist_ok=True)
        data = zf.read(entry)
        with open(_apply_win_longpath(raw_dest), "wb") as fh:
            fh.write(data)


def _longpath_str(path: Path) -> str:
    """Return \\\\?\\-prefixed absolute path on Windows to bypass MAX_PATH (260 char) limit."""
    if sys.platform != "win32":
        return str(path)
    s = str(path.resolve())
    return s if s.startswith("\\\\?\\") else "\\\\?\\" + s


def _read_text_lp(path: Path) -> str:
    """
    Read a file as UTF-8 text.

    On Windows: if the initial read raises OSError (e.g. path > 260 chars), retries
    automatically with the \\\\?\\ extended-length path prefix. Raises OSError if both
    attempts fail so the caller can skip or log the file.
    """
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        if sys.platform == "win32":
            return Path(_longpath_str(path)).read_text(encoding="utf-8", errors="replace")
        raise


def _make_temp_dir(max_internal_path: int) -> str:
    """
    Create a temporary extraction directory whose path fits within Windows
    MAX_PATH (260 chars) when combined with the ZIP's longest internal entry.

    On non-Windows platforms the standard temp directory is always used.

    On Windows the standard %TEMP% path is typically ~55 chars long.  For a
    BWCE project whose deepest ZIP entry is 253 chars, that gives a combined
    length of 308 — well over the 260-char limit, causing extractall() to fail
    with [Errno 2] even though the error message looks like a missing-file error.

    Strategy:
      1. Estimate the combined path length using the standard temp dir.
      2. If it fits (≤ 259), use it — nothing special needed.
      3. If it would overflow, create a minimal-length directory directly at
         the system drive root (e.g.  C:\\b4f\\) so the base path is ≤ 6 chars,
         leaving 253 chars for ZIP content.
      4. If the drive root is not writable, fall back to the standard temp dir
         and let the caller surface any extraction failure naturally.
    """
    if sys.platform != "win32":
        return tempfile.mkdtemp(prefix="bwce_scan_")

    # Estimate: tempdir  +  separator  +  "bwce_scan_"  +  8-char mkdtemp suffix
    std_base     = tempfile.gettempdir()
    estimated    = len(std_base) + 1 + len("bwce_scan_") + 8 + 1 + max_internal_path
    if estimated <= _WIN_MAX_PATH:
        return tempfile.mkdtemp(prefix="bwce_scan_")

    # Need a shorter base. Budget for the drive root path: "C:\" = 3 chars.
    # Directory name budget = MAX_PATH - max_internal_path - 3 (drive root) - 1 (sep)
    name_budget = max(1, _WIN_MAX_PATH - max_internal_path - 3 - 1)
    name_budget = min(name_budget, 4)   # cap at 4 for readability

    drive  = os.environ.get("SYSTEMDRIVE", "C:")
    chars  = string.ascii_lowercase + string.digits

    for _ in range(200):
        name      = "b" + "".join(random.choices(chars, k=name_budget - 1))
        candidate = os.path.join(drive + os.sep, name)
        try:
            os.makedirs(candidate, exist_ok=False)
            return candidate
        except FileExistsError:
            continue          # try another random name
        except (PermissionError, OSError):
            break             # drive root not writable; fall through

    # Last resort: standard temp (extraction will fail if path is too long)
    return tempfile.mkdtemp(prefix="bwce_scan_")


def extract_zip(zip_path: str) -> str:
    """
    Validate and extract a ZIP archive to a new temporary directory.

    Returns the absolute path to the temp directory.
    The caller is responsible for deleting it (use shutil.rmtree).

    On Windows, automatically selects a short-path temp directory when the
    ZIP's internal directory nesting would exceed the MAX_PATH (260 char)
    limit with the standard %TEMP% location.

    Raises:
        FileNotFoundError: if zip_path does not exist.
        ValueError: if the file is not a valid ZIP archive.
    """
    path = Path(zip_path)

    if not path.exists():
        raise FileNotFoundError(f"ZIP file not found: {zip_path}")

    if not zipfile.is_zipfile(path):
        raise ValueError(f"Not a valid ZIP archive: {zip_path}")

    with zipfile.ZipFile(path, "r") as zf:
        max_internal = max((len(n) for n in zf.namelist()), default=0)
        tmp_dir = _make_temp_dir(max_internal)
        _extract_safe(zf, tmp_dir)   # safe: file-by-file with \\?\\ prefix on Windows

    return tmp_dir


# ── Regex patterns ────────────────────────────────────────────────────────────

# Matches %%TOKEN%% anywhere in process file content
_PROCESS_TOKEN_RE = re.compile(r"%%([A-Za-z0-9_.]+)%%")

# Matches #TOKEN# in SUBSTVAR XML content
_SUBSTVAR_TOKEN_RE = re.compile(r"#([A-Za-z0-9_.]+)#")

# Resource file extensions that carry <substitutionBindings> elements
RESOURCE_EXTENSIONS = (
    "*.httpClientResource",
    "*.jmsConnResource",
    "*.sslClientResource",
    "*.jndiConfigResource",
    "*.jdbcResource",
    "*.ftpClientResource",
    "*.mqttConnResource",
)


def extract_process_tokens(file_path: Path) -> List[dict]:
    """
    Hybrid extraction for .bwp / .bwm files: XML metadata + regex token fallback.

    Phase 1 — Lightweight XML metadata (best effort):
        Attempts an ElementTree parse and walks every element looking for
        two structural patterns:
          A. <property name="X">VALUE</property>
               property_name = X (the name attribute)
          B. <LeafTag>VALUE</LeafTag>  (any leaf element with plain text)
               property_name = LeafTag (the local tag name, namespace stripped)
        For each entry the value is inspected for %%TOKEN%%:
          %%TOKEN%% present  → is_tokenized=True,  token_name=first match
          literal value      → is_tokenized=False, token_name=None
        ParseError is silently swallowed so Phase 2 covers all tokens.

    Phase 2 — Regex token fallback (always runs):
        Scans the raw file text for %%TOKEN%% patterns. Any token not already
        captured by Phase 1 is appended as a minimal entry (property_name and
        property_value both set to the token itself). This catches tokens in
        XML attributes, malformed XML, or files with no structured elements.

    Returned dict keys:
        source         — "process"
        property_name  — element name attr (A), tag name (B), or token (fallback)
        property_value — element text, or "%%TOKEN%%" for fallback entries
        is_tokenized   — True when value contains at least one %%TOKEN%%
        token_name     — first token name found, or None for literal values
    """
    results:     List[dict] = []
    seen_props:  Set[str]   = set()  # dedup property_name across XML entries
    seen_tokens: Set[str]   = set()  # token_names captured in Phase 1

    try:
        content = _read_text_lp(file_path)
    except OSError:
        _log.debug("Skipping unreadable process file: %s", file_path)
        return results

    # ── Phase 1: Lightweight XML metadata extraction ──────────────────────────
    try:
        root_elem = ET.fromstring(content)
        for elem in root_elem.iter():
            local_tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag

            # Pattern A: <property name="X">VALUE</property>
            if local_tag == "property":
                prop_name = (elem.get("name") or "").strip()
                if not prop_name or prop_name in seen_props:
                    continue
                seen_props.add(prop_name)
                prop_value = (elem.text or "").strip()
                token_matches = _PROCESS_TOKEN_RE.findall(prop_value)
                token_name = token_matches[0] if token_matches else None
                if token_name:
                    seen_tokens.add(token_name)
                results.append({
                    "source":         "process",
                    "property_name":  prop_name,
                    "property_value": prop_value,
                    "is_tokenized":   bool(token_matches),
                    "token_name":     token_name,
                })

            # Pattern B: <LeafTag>VALUE</LeafTag> (leaf element with plain text)
            elif (
                not list(elem)           # no child elements
                and elem.text
                and elem.text.strip()
                and local_tag not in seen_props
            ):
                prop_name  = local_tag
                seen_props.add(prop_name)
                prop_value = elem.text.strip()
                token_matches = _PROCESS_TOKEN_RE.findall(prop_value)
                token_name = token_matches[0] if token_matches else None
                if token_name:
                    seen_tokens.add(token_name)
                results.append({
                    "source":         "process",
                    "property_name":  prop_name,
                    "property_value": prop_value,
                    "is_tokenized":   bool(token_matches),
                    "token_name":     token_name,
                })
    except ET.ParseError:
        pass  # malformed / non-XML file — Phase 2 handles all token extraction

    # ── Phase 2: Regex fallback — tokens not covered by XML phase ─────────────
    for token in _PROCESS_TOKEN_RE.findall(content):
        if token and token not in seen_tokens:
            seen_tokens.add(token)
            results.append({
                "source":         "process",
                "property_name":  token,
                "property_value": f"%%{token}%%",
                "is_tokenized":   True,
                "token_name":     token,
            })

    return results


def extract_resource_tokens(file_path: Path) -> List[dict]:
    """
    Parse a BWCE resource XML file and extract tokens from <substitutionBindings>.

    BWCE stores environment substitutions inside resource files as:
        <substitutionBindings propName="/module/service/TokenName" .../>

    Token name = last non-empty segment when propName is split on "/".

    Examples:
        "/wms3plusnafta/deliverynote/HTTPConnectionTimeout"  →  HTTPConnectionTimeout
        "//bwceLib///Connections/ObjectHTTP/ObjectHTTPPort"  →  ObjectHTTPPort

    Returned dict keys:
        source        — "resource"
        token_name    — normalised last path segment
        prop_name_raw — original propName string (for traceability)
    """
    results: List[dict] = []
    seen:    Set[str]   = set()
    try:
        tree = ET.parse(_longpath_str(file_path))
        for elem in tree.getroot().iter():
            # Strip XML namespace so {http://...}substitutionBindings → substitutionBindings
            local_tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if local_tag != "substitutionBindings":
                continue
            prop_name = (elem.get("propName") or "").strip()
            if not prop_name:
                continue
            # Take the last non-empty slash-delimited segment as the token name
            segments = [s for s in prop_name.split("/") if s.strip()]
            if not segments:
                continue
            token = segments[-1].strip()
            if token and token not in seen:
                seen.add(token)
                results.append({
                    "source":        "resource",
                    "token_name":    token,
                    "prop_name_raw": prop_name,
                })
    except (ET.ParseError, OSError) as exc:
        if isinstance(exc, OSError):
            _log.debug("Skipping unreadable resource file: %s", file_path)
    return results


def extract_substvar_tokens(file_path: Path) -> Set[str]:
    """
    Regex-scan a .substvar file and return all #TOKEN# names (# symbols removed).

    The returned set is the authoritative list of valid substitution variable names.
    Every token found in process files or resource files is validated against it.

    Example:  <value>#DB_HOST#</value>  →  "DB_HOST"
    """
    try:
        content = _read_text_lp(file_path)
        return set(_SUBSTVAR_TOKEN_RE.findall(content))
    except OSError:
        _log.debug("Skipping unreadable substvar file: %s", file_path)
        return set()


# ── Activity extraction ───────────────────────────────────────────────────────
#
# Whitelist-based approach: only exact, known BWCE activity class short names
# are returned.  The previous FQN-based regex strategy was discarded because
# BWCE process XML embeds generated identifiers (e.g. "properties68cf776c")
# in the same <type> nodes as real activity class names.  The greedy package
# path in the old regex consumed the real class name and captured the garbage
# suffix instead — e.g. for:
#
#   com.tibco.plugin.jms.JMSSendMessage.properties68cf776c
#
# the old pattern captured "properties68cf776c", not "JMSSendMessage".
#
# The whitelist approach scans raw content for exact occurrences of each known
# name using \b word-boundary anchors.  Anything not in the whitelist is silently
# ignored — no heuristics, no substring guessing.
#
# REST Binding detection handles the BWCE pattern where the REST inbound entry
# point is implemented as a REST Binding process (e.g. MP_RestBinding.bwp) rather
# than an HTTP Receiver activity.  A synthetic marker "RestBinding" is injected
# into the activity list when the filename or content identifies such a process.

# ── Whitelist of known BWCE activity class short names ───────────────────────

_KNOWN_ACTIVITY_NAMES: frozenset = frozenset({
    # ── HTTP / REST ───────────────────────────────────────────────────────────
    "HTTPReceiveActivity",    "HttpReceiveActivity",
    "HTTPClientActivity",     "HttpClientActivity",
    "HTTPSendReplyActivity",
    "RESTClientActivity",
    "InvokeRESTAPI",          "InvokeRESTAPIActivity",
    # ── JMS ──────────────────────────────────────────────────────────────────
    "JMSSendMessage",           "JMSSendMessageActivity",
    "JMSQueueSender",           "JMSQueueSenderActivity",
    "JMSReceiveActivity",       "JMSReceiveMessage",    "JMSReceiveMes",
    "JMSQueueGetter",           "GetJMSQueueMessage",   "JMSGetMessage",
    "JMSRequestReplyActivity",  "JMSReplyActivity",
    # ── Kafka ─────────────────────────────────────────────────────────────────
    "KafkaSendMessageActivity",
    "KafkaReceiveMessageActivity",
    "KafkaGetMessagesActivity",
    # ── FTP / SFTP ───────────────────────────────────────────────────────────
    "FTPGetActivity",  "FTPPutActivity",
    "SFTPGetActivity", "SFTPPutActivity",
    # ── Database ─────────────────────────────────────────────────────────────
    "JDBCUpdateActivity",
    "JDBCGeneralQueryActivity",
    "JDBCSQLDirectActivity",
    # ── SAP ──────────────────────────────────────────────────────────────────
    "SAPIDocListenerActivity",  "IDocListenerActivity",
    "SAPRFCListenerActivity",   "RFCBAPIListenerActivity",
    "SAPIDocPostActivity",      "PostIDocToSAPActivity",
    # ── Messaging ─────────────────────────────────────────────────────────────
    "PublishActivity",
    # ── Utility (known; will not affect protocol detection downstream) ─────────
    "MappingActivity", "LogActivity",
})

# Sort longest-first so that longer names (e.g. JMSSendMessageActivity) are
# tried before shorter prefixes (e.g. JMSSendMessage) in the alternation.
_WHITELIST_ACT_RE = re.compile(
    r"\b(" +
    "|".join(re.escape(n) for n in sorted(_KNOWN_ACTIVITY_NAMES, key=len, reverse=True)) +
    r")\b"
)

# ── REST Binding detection markers ────────────────────────────────────────────
# BWCE projects may expose REST inbound flows via REST Binding processes
# instead of HTTP Receiver activities.  We detect this by:
#   a) filename:  basename contains "RestBinding" (case-insensitive)
#   b) content:   text contains "RestBinding/post", "/get", "/put", etc.
#
# The synthetic name "RestBinding" is added to the activity list so
# protocol_checker.py can map it to REST source protocol.

_RESTBINDING_FILENAME_RE = re.compile(r"RestBinding", re.IGNORECASE)
_RESTBINDING_CONTENT_RE  = re.compile(
    r"RestBinding/(post|get|put|delete|patch)", re.IGNORECASE
)
_RESTBINDING_SYNTHETIC = "RestBinding"

# ── JMS Receiver filename detection markers ───────────────────────────────────
# BWCE projects may name their JMS inbound process "MP_JMSReceiver.bwp" or
# "JMSReceiver.bwp" without containing a class name already covered by the
# whitelist (e.g. when the BW designer used an abbreviated label).
# The synthetic name "JMSReceiver" is injected so protocol_checker.py maps
# it to JMS source protocol.

_JMS_RECEIVER_FILENAME_RE = re.compile(r"JMSReceiver", re.IGNORECASE)
_JMS_RECEIVER_SYNTHETIC   = "JMSReceiver"


def extract_process_activities(file_path: Path) -> List[str]:
    """
    Extract known BWCE activity names from a .bwp / .bwm process file.

    Strategy:
      1. Filename check — if the basename contains "RestBinding", inject the
         synthetic marker "RestBinding" (signals a REST inbound entry point
         implemented via BWCE REST Binding rather than HTTP Receiver).
      2. Read raw file content.
      3. Content REST Binding check — if "RestBinding/post" (or /get, /put …)
         is found and the marker was not already injected, inject it now.
      4. Whitelist scan — search raw content for exact occurrences of each name
         in _KNOWN_ACTIVITY_NAMES using \b word-boundary anchors.  Anything not
         in the whitelist is ignored (no regex garbage, no generated identifiers).

    This function is completely independent of extract_process_tokens(); it does
    not modify or reuse any of its data structures.
    """
    activities: List[str] = []
    seen: Set[str] = set()

    _log.debug("scanning activities: %s", file_path)

    # ── Step 1a: filename-based REST Binding detection ────────────────────────
    if _RESTBINDING_FILENAME_RE.search(file_path.name):
        activities.append(_RESTBINDING_SYNTHETIC)
        seen.add(_RESTBINDING_SYNTHETIC)
        _log.debug("REST Binding detected via filename: %s", file_path.name)

    # ── Step 1b: filename-based JMS Receiver detection ────────────────────────
    if _JMS_RECEIVER_FILENAME_RE.search(file_path.name) and _JMS_RECEIVER_SYNTHETIC not in seen:
        activities.append(_JMS_RECEIVER_SYNTHETIC)
        seen.add(_JMS_RECEIVER_SYNTHETIC)
        _log.debug("JMS Receiver detected via filename: %s", file_path.name)

    # ── Read file content ─────────────────────────────────────────────────────
    try:
        content = _read_text_lp(file_path)
    except OSError:
        _log.debug("Skipping unreadable process file (activity scan): %s", file_path)
        return activities

    # ── Step 2: content-based REST Binding detection ──────────────────────────
    if _RESTBINDING_SYNTHETIC not in seen and _RESTBINDING_CONTENT_RE.search(content):
        activities.append(_RESTBINDING_SYNTHETIC)
        seen.add(_RESTBINDING_SYNTHETIC)
        _log.debug("REST Binding detected via content: %s", file_path.name)

    # ── Step 3: whitelist scan — only known BWCE activity names ──────────────
    for m in _WHITELIST_ACT_RE.finditer(content):
        name = m.group(1)
        if name not in seen:
            seen.add(name)
            activities.append(name)

    _log.debug("activities extracted from %s: %s", file_path, activities)
    return activities


# ── BW Shared Resource type extraction ───────────────────────────────────────
#
# BWCE resource XML files carry BW SharedResource type information in:
#   a) Root element local name  e.g. <HTTPClientResource ...>
#   b) A 'type' attribute on the root element (fully-qualified class name,
#      last dot-segment used)  e.g. type="...palette.http.HTTPClientResource"
#   c) BWCE palette namespace URIs embedded as xmlns attributes
#      e.g. xmlns:jms="http://xmlns.tibco.com/bw/palette/jms/2.0" → "jms"
#
# These type signals feed Layer 2 (BW Resource Detection) in protocol_checker.py.
# Namespace keywords are returned with the prefix "__ns__" so the checker can
# distinguish them from element-name signals and map them via _NS_KEYWORD_PROTO.

_BW_PALETTE_NS_RE = re.compile(
    r'xmlns(?::\w+)?="[^"]*palette/([a-z]+)[^"]*"',
    re.IGNORECASE,
)


def extract_resource_bw_types(file_path: Path) -> List[str]:
    """
    Extract BW SharedResource type signals from a BWCE resource XML file.

    Strategy (all results returned; protocol mapping happens in the checker):
      1. XML root element local name  (e.g. HTTPClientResource).
      2. Last segment of the root 'type' attribute  (e.g. HTTPClientResource).
      3. BWCE palette namespace keyword  (e.g. /palette/jms/ → "__ns__jms").

    Returns a deduplicated list of strings; empty for unreadable / non-XML files.
    """
    types: List[str] = []
    seen:  Set[str]  = set()

    try:
        content = _read_text_lp(file_path)
    except OSError:
        return types

    # ── XML parse: root element name + type attribute ─────────────────────────
    try:
        root = ET.fromstring(content)
        local = root.tag.split("}")[-1] if "}" in root.tag else root.tag
        if local and local not in seen:
            seen.add(local)
            types.append(local)
        type_attr = (root.get("type") or "").strip()
        if type_attr:
            last_seg = type_attr.rsplit(".", 1)[-1].strip()
            if last_seg and last_seg not in seen and last_seg != local:
                seen.add(last_seg)
                types.append(last_seg)
    except ET.ParseError:
        pass

    # ── Namespace scan (raw content for robustness) ───────────────────────────
    for m in _BW_PALETTE_NS_RE.finditer(content):
        keyword = m.group(1).lower()
        marker  = f"__ns__{keyword}"
        if marker not in seen:
            seen.add(marker)
            types.append(marker)

    return types

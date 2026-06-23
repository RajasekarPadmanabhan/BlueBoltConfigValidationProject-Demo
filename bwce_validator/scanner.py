"""
Orchestrates file discovery and dispatches to the correct extractor per file type.

Three independent scanners — never mixed:

  scan_process_files   Regex-only %%TOKEN%% scan of .bwp / .bwm files.
                       Detection: file extension (.bwp / .bwm).

  scan_resource_files  XML <substitutionBindings> scan of resource files.
                       Detection: content-based — scans ALL files, identifies
                       XML files that contain substitutionBindings elements.
                       Extension-agnostic: works for any BWCE resource type.

  scan_substvar_file   Locates the .substvar file; returns authoritative token set.
                       Detection: extension-based (*.substvar) with a content-based
                       fallback for XML files containing #TOKEN# patterns.
"""

import logging
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set

_log = logging.getLogger(__name__)

from .extractor import (
    extract_process_tokens,
    extract_resource_tokens,
    extract_substvar_tokens,
    extract_process_activities,
    extract_resource_bw_types,
)

# %%TOKEN%% pattern — kept for any downstream or legacy use
TOKEN_PATTERN = re.compile(r"%%([A-Za-z0-9_.]+)%%")

# Process file extensions — plain-text regex scan only
PROCESS_EXTENSIONS = ("*.bwp", "*.bwm")

# ── Content-based XML detection helpers ──────────────────────────────────────

_XML_DECL_RE    = re.compile(r"<\?xml", re.IGNORECASE)
_SUBSTVAR_TOK_RE = re.compile(r"#[A-Za-z0-9_.]+#")
# Process file suffixes — excluded from the content-based XML scan
_PROCESS_SUFFIXES = {".bwp", ".bwm"}


def _read_file_safe(file_path: Path) -> Optional[str]:
    """
    Read a file as UTF-8 text, returning None for binary or unreadable files.

    Reads raw bytes first so null-byte detection can run before any decode.
    Binary files (containing null bytes in the first 2 KB) are skipped to
    avoid passing garbage to XML or regex detectors.

    On Windows, if the initial read raises OSError (path > 260 chars), retries
    automatically with the \\\\?\\ extended-length prefix. Logs and returns None
    if still unreadable so the scan continues without crashing.
    """
    try:
        raw = file_path.read_bytes()
    except OSError:
        if sys.platform == "win32":
            try:
                lp = str(file_path.resolve())
                if not lp.startswith("\\\\?\\"):
                    lp = "\\\\?\\" + lp
                raw = Path(lp).read_bytes()
            except OSError:
                _log.debug("Skipping unreadable file (long path): %s", file_path)
                return None
        else:
            return None
    if b"\x00" in raw[:2048]:   # null bytes → binary file
        return None
    return raw.decode("utf-8", errors="replace")


def _is_xml_content(content: str) -> bool:
    """Return True if content starts with an XML declaration (<?xml …>)."""
    return bool(_XML_DECL_RE.search(content[:200]))


def _has_substitution_bindings(content: str) -> bool:
    """Return True if the XML content contains substitutionBindings elements."""
    return "substitutionBindings" in content


def _has_substvar_tokens(content: str) -> bool:
    """Return True if the content contains at least one #TOKEN# pattern."""
    return bool(_SUBSTVAR_TOK_RE.search(content))


def scan_process_files(root_dir: str) -> Dict[str, List[dict]]:
    """
    Recursively scan all .bwp and .bwm files using plain-text regex only.

    Calls extract_process_tokens() for each file, which scans for %%TOKEN%%
    occurrences. No XML DOM parsing is performed here or in the extractor.

    Returns:
        {relative_path: [token_dict, ...]}  — files with no tokens omitted.
    """
    root = Path(root_dir)
    result: Dict[str, List[dict]] = {}
    for pattern in PROCESS_EXTENSIONS:
        for fp in root.rglob(pattern):
            tokens = extract_process_tokens(fp)
            if tokens:
                result[str(fp.relative_to(root))] = tokens
    return result


def scan_resource_files(root_dir: str) -> Dict[str, List[dict]]:
    """
    Scan ALL files under root_dir and return those identified as BWCE resource
    files via content-based XML detection.

    Detection is extension-agnostic — every file is inspected:
      1. Read content safely; skip binary files (null bytes) and unreadable files.
      2. Skip process files (.bwp, .bwm) — handled by scan_process_files.
      3. Require an XML declaration (<?xml) in the first 200 characters.
      4. Require the text "substitutionBindings" anywhere in the content.

    Files passing all four checks are XML-parsed by extract_resource_tokens()
    to pull <substitutionBindings propName="..."> tokens.

    Returns:
        {relative_path: [resource_token_dict, ...]}  — empty results omitted.
    """
    root = Path(root_dir)
    result: Dict[str, List[dict]] = {}

    for fp in root.rglob("*"):
        if not fp.is_file():
            continue
        if fp.suffix.lower() in _PROCESS_SUFFIXES:
            continue                          # process files handled separately

        content = _read_file_safe(fp)
        if content is None:
            continue
        if not _is_xml_content(content):
            continue
        if not _has_substitution_bindings(content):
            continue

        tokens = extract_resource_tokens(fp)
        if tokens:
            result[str(fp.relative_to(root))] = tokens

    return result


def scan_substvar_file(root_dir: str) -> Set[str]:
    """
    Locate the .substvar file under root_dir and return its authoritative token set.

    Detection strategy (in order):
      1. Extension-based: look for *.substvar files first (fast path).
      2. Content-based fallback: if no *.substvar file exists, scan all files
         for XML content that contains #TOKEN# patterns but does NOT contain
         substitutionBindings (to avoid misidentifying resource files).

    Returns an empty set if no SUBSTVAR file is found; SUBSTVAR validation
    is then skipped entirely and all tokens are treated as valid.
    """
    root = Path(root_dir)

    # Primary: extension-based detection (covers the standard BWCE layout)
    for fp in root.rglob("*.substvar"):
        tokens = extract_substvar_tokens(fp)
        if tokens:
            return tokens

    # Fallback: content-based detection for non-standard file extensions
    for fp in root.rglob("*"):
        if not fp.is_file():
            continue
        if fp.suffix.lower() in _PROCESS_SUFFIXES:
            continue
        content = _read_file_safe(fp)
        if content is None:
            continue
        if (
            _is_xml_content(content)
            and _has_substvar_tokens(content)
            and not _has_substitution_bindings(content)   # not a resource file
        ):
            tokens = extract_substvar_tokens(fp)
            if tokens:
                return tokens

    return set()


def collect_all_process_tokens(process_by_file: Dict[str, List[dict]]) -> List[dict]:
    """
    Flatten per-file process token lists, deduplicating by property_name.

    property_name is the primary key because two files can reference the same
    %%TOKEN%% through differently named properties; both are valid entries for
    the "should_be_tokenized" / "valid_hardcoded" governance checks.
    Falls back to token_name for regex-fallback entries that lack a property_name.

    Returns a single list where each property_name appears at most once,
    preserving the first occurrence encountered across all files.
    """
    seen:   Set[str]   = set()
    result: List[dict] = []
    for tokens in process_by_file.values():
        for t in tokens:
            name = t.get("property_name") or t.get("token_name")
            if name and name not in seen:
                seen.add(name)
                result.append(t)
    return result


def collect_all_resource_tokens(resource_by_file: Dict[str, List[dict]]) -> List[dict]:
    """
    Flatten per-file resource token lists, deduplicating by token_name.

    Returns a single list where each token_name appears at most once.
    """
    seen:   Set[str]   = set()
    result: List[dict] = []
    for tokens in resource_by_file.values():
        for t in tokens:
            name = t.get("token_name")
            if name and name not in seen:
                seen.add(name)
                result.append(t)
    return result


# ── Legacy helpers (kept for backward compatibility) ──────────────────────────

def collect_all_tokens(properties_by_file: Dict[str, List[dict]]) -> Set[str]:
    """Return the set of all token names from a properties-by-file dict."""
    return {
        p["token_name"]
        for props in properties_by_file.values()
        for p in props
        if p.get("token_name")
    }


def collect_all_properties(properties_by_file: Dict[str, List[dict]]) -> List[dict]:
    """Flatten per-file property lists into a single list (no deduplication)."""
    return [p for props in properties_by_file.values() for p in props]


def scan_resource_bw_types(root_dir: str) -> List[str]:
    """
    Collect BW SharedResource type signals from all XML resource files.

    Scans the same file set as scan_resource_files() — XML files that contain
    substitutionBindings elements — and extracts root element names, type
    attribute last-segments, and BWCE palette namespace keywords.

    Returns a flat deduplicated list of type / namespace-keyword strings used
    as Layer 2 evidence by the protocol inference engine in protocol_checker.py.
    Namespace keywords are prefixed with "__ns__" (e.g. "__ns__jms").
    """
    root      = Path(root_dir)
    all_types: List[str] = []
    seen:      Set[str]  = set()

    for fp in root.rglob("*"):
        if not fp.is_file():
            continue
        if fp.suffix.lower() in _PROCESS_SUFFIXES:
            continue
        content = _read_file_safe(fp)
        if content is None:
            continue
        if not _is_xml_content(content):
            continue
        if not _has_substitution_bindings(content):
            continue
        for t in extract_resource_bw_types(fp):
            if t not in seen:
                seen.add(t)
                all_types.append(t)

    return all_types


def scan_process_activities(root_dir: str) -> Dict[str, List[str]]:
    """
    Scan all .bwp and .bwm files and extract BWCE activity type short names.

    Calls extract_process_activities() for each process file found under
    root_dir.  Files that yield no recognised activity types are omitted from
    the result so the dict stays compact.

    Returns:
        { "relative/path/SomeProcess.bwp": ["JMSQueueSender", "HttpReceiver"] }

    This function is completely independent of scan_process_files(); it does not
    alter or re-use any of that function's data structures.
    """
    root = Path(root_dir)
    result: Dict[str, List[str]] = {}
    for pattern in PROCESS_EXTENSIONS:
        for fp in root.rglob(pattern):
            acts = extract_process_activities(fp)
            if acts:
                result[str(fp.relative_to(root))] = acts
    return result

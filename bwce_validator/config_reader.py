"""
Reads configuration files and extracts key-value pairs per deployment environment.

Supported formats
-----------------
.properties        Java-style key=value or key: value pairs.
.yaml / .yml       Two sub-modes detected automatically:
  ConfigMap YAML   Kubernetes ConfigMap — only the "data" section is extracted.
                   Detected when the document has a "data" key whose value is a mapping.
  Generic YAML     All other YAML — keys flattened to dot notation.

Environment detection
---------------------
Files are assigned to an environment based on their folder path:
    .../configs/dev/...   → "dev"
    .../configs/sit/...   → "sit"
    .../configs/uat/...   → "uat"
    .../configs/prod/...  → "prod"
    .../configs/qa/...    → skipped (ignored entirely)
Files not under a recognised configs/<env>/ path are also skipped by read_env_configs().
"""

import logging
import re
import sys
from pathlib import Path
from typing import Dict, Optional, Set

try:
    import yaml
    _YAML_AVAILABLE = True
except ImportError:
    _YAML_AVAILABLE = False

# Matches the key portion of a .properties line before the first = or : delimiter.
# Supports keys like: DB_HOST, MODULE.DB_HOST, service.endpoint.url
_PROPS_KEY_RE = re.compile(r"^([\w.]+)\s*[=:]")

_log = logging.getLogger(__name__)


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
    with the \\\\?\\ extended-length path prefix. Raises OSError if both fail.
    """
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        if sys.platform == "win32":
            return Path(_longpath_str(path)).read_text(encoding="utf-8", errors="replace")
        raise


def read_env_configs(root_dir: str) -> Dict[str, Dict[str, str]]:
    """
    Scan all YAML ConfigMap files under root_dir and group their key-value pairs
    by deployment environment.

    Environment is detected from the folder path pattern configs/<env>/:
        configs/dev/  → "dev"    configs/sit/  → "sit"
        configs/uat/  → "uat"    configs/prod/ → "prod"
        configs/qa/   → skipped

    Files not under a recognised configs/<env>/ path are ignored.
    When multiple files exist for the same environment, their keys are merged
    (last file encountered wins on collision).

    Returns:
        {"dev": {key: value}, "sit": {...}, "uat": {...}, "prod": {...}}
        Environments with no config files are present as empty dicts.
    """
    root = Path(root_dir)
    env_data: Dict[str, Dict[str, str]] = {"dev": {}, "sit": {}, "uat": {}, "prod": {}}

    yaml_files = list(root.rglob("*.yaml")) + list(root.rglob("*.yml"))
    for yaml_file in yaml_files:
        env = _detect_environment(yaml_file, root)
        if env is None:
            continue                      # skip qa and unrecognised paths
        kv = _parse_yaml(yaml_file)
        env_data[env].update(kv)

    return env_data


def _detect_environment(file_path: Path, root: Path) -> Optional[str]:
    """
    Return the deployment environment name for a config file, or None to skip.

    Looks for the pattern  .../configs/<env>/...  anywhere in the relative path.
    Recognised envs: dev, sit, uat, prod.  qa is explicitly skipped (returns None).
    """
    _VALID  = {"dev", "sit", "uat", "prod"}
    _SKIP   = {"qa"}
    try:
        parts = [p.lower() for p in file_path.relative_to(root).parts]
    except ValueError:
        return None

    # Walk path parts; when we see "configs", the very next part is the env candidate
    for i in range(len(parts) - 1):        # -1 so parts[i+1] is always valid
        if parts[i] == "configs":
            candidate = parts[i + 1]
            if candidate in _VALID:
                return candidate
            if candidate in _SKIP:
                return None               # explicitly ignored environment
    return None


def read_config_files(root_dir: str) -> Dict[str, Dict[str, str]]:
    """
    Legacy flat reader — returns all config files keyed by relative path.

    For environment-aware validation use read_env_configs() instead.
    """
    root = Path(root_dir)
    config_by_file: Dict[str, Dict[str, str]] = {}

    for props_file in root.rglob("*.properties"):
        kv = _parse_properties(props_file)
        config_by_file[str(props_file.relative_to(root))] = kv

    yaml_files = list(root.rglob("*.yaml")) + list(root.rglob("*.yml"))
    for yaml_file in yaml_files:
        kv = _parse_yaml(yaml_file)
        config_by_file[str(yaml_file.relative_to(root))] = kv

    return config_by_file


def _parse_properties(file_path: Path) -> Dict[str, str]:
    """
    Parse a Java-style .properties file and return a {key: value} dict.

    Skips blank lines and comment lines starting with # or !.
    Value is everything after the first = or : delimiter, stripped of whitespace.
    """
    kv: Dict[str, str] = {}
    try:
        for line in _read_text_lp(file_path).splitlines():
            stripped = line.strip()
            # Skip blank lines and comment lines
            if not stripped or stripped.startswith("#") or stripped.startswith("!"):
                continue
            match = _PROPS_KEY_RE.match(stripped)
            if match:
                key = match.group(1)
                # Everything after the matched key+delimiter is the raw value
                value = stripped[match.end():].strip()
                kv[key] = value
    except OSError:
        _log.debug("Skipping unreadable properties file: %s", file_path)
    return kv


def _parse_yaml(file_path: Path) -> Dict[str, str]:
    """
    Parse a YAML file and return a {key: value} dict.

    Detection logic:
      - If the document contains a "data" key whose value is a mapping, it is
        treated as a Kubernetes ConfigMap; only the "data" section is extracted
        as flat key-value pairs (no dot-notation flattening).
      - All other YAML files fall back to recursive dot-notation flattening so
        that nested keys match TIBCO's dotted token names.

    Returns an empty dict if PyYAML is not installed or the file is malformed.
    """
    if not _YAML_AVAILABLE:
        return {}
    try:
        content = _read_text_lp(file_path)
        doc = yaml.safe_load(content)
        if not isinstance(doc, dict):
            return {}
        # ConfigMap detection: a "data" key whose value is a flat mapping
        if isinstance(doc.get("data"), dict):
            return _parse_configmap_data(doc["data"])
        # Generic YAML: flatten all leaf keys with dot notation
        return _flatten_yaml_kv(doc)
    except Exception:
        pass
    return {}


def _parse_configmap_data(data_section: dict) -> Dict[str, str]:
    """
    Extract key-value pairs from a Kubernetes ConfigMap "data" section.

    ConfigMap data values are always flat strings, so no recursion is needed.
    Non-string values (e.g. integers left unquoted in YAML) are coerced to str.
    None values become empty strings.

    Example input:
        {"DB_HOST": "localhost", "API_URL": "https://test.com"}
    Example output:
        {"DB_HOST": "localhost", "API_URL": "https://test.com"}
    """
    return {
        str(k): str(v) if v is not None else ""
        for k, v in data_section.items()
    }


def _flatten_yaml_kv(data: dict, prefix: str = "") -> Dict[str, str]:
    """Recursively walk a nested dict and emit dot-separated {key: value} pairs.

    Only leaf values (non-dict) are stored. None values become empty strings.
    """
    kv: Dict[str, str] = {}
    for k, v in data.items():
        full_key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            kv.update(_flatten_yaml_kv(v, full_key))
        else:
            kv[full_key] = str(v) if v is not None else ""
    return kv


def collect_all_config(config_by_file: Dict[str, Dict[str, str]]) -> Dict[str, str]:
    """Merge all per-file key-value dicts into one. Last file wins on key collision."""
    merged: Dict[str, str] = {}
    for kv in config_by_file.values():
        merged.update(kv)
    return merged


def collect_all_keys(config_by_file: Dict[str, Dict[str, str]]) -> Set[str]:
    """Return the set of all defined config keys. Use collect_all_config for values."""
    return set(collect_all_config(config_by_file).keys())

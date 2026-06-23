"""
Application settings store — persistent JSON-backed configuration.

This module is the single source of truth for application-level settings.
It is intentionally standalone: no imports from bwce_validator, no API
routes, no GitHub calls, no git commands, no validation logic.

Design
------
The persisted file stores only *overrides* — values the user has explicitly
changed.  DEFAULT_SETTINGS fills in any gaps at read time, so:

  - A missing or corrupt file returns all defaults (nothing is written).
  - Adding a new key to DEFAULT_SETTINGS in a future version is automatically
    available on the next load(), even on an old settings file.
  - User-changed values survive across version upgrades.

Atomic writes
-------------
All writes go to a sibling temp file in the same directory, then are
renamed over the target with os.replace() — which is atomic on both
Windows and POSIX.  The settings file is never partially written.

Usage
-----
    from tool_settings import settings          # default instance

    org = settings.get("github_org_or_user")
    settings.set("clone_timeout_seconds", 120)

    all_values = settings.load()               # full merged dict
    settings.update({"github_org_or_user": "my-org", "clone_timeout_seconds": 60})
    settings.reset()                           # restore all defaults

Or with a custom path (useful in tests):

    from tool_settings import ToolSettings
    ts = ToolSettings(settings_path="/tmp/test_settings.json")
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Optional

# ---------------------------------------------------------------------------
# Default storage location — backend/app/data/tool_settings.json
# ---------------------------------------------------------------------------
_DEFAULT_SETTINGS_PATH: Path = Path(__file__).parent / "data" / "tool_settings.json"

# ---------------------------------------------------------------------------
# DEFAULT_SETTINGS — single source of truth for all application defaults.
# To add a new setting: add it here.  Load/save logic requires no changes.
# ---------------------------------------------------------------------------
DEFAULT_SETTINGS: dict[str, Any] = {
    # GitHub organisation or personal account used for repository search and clone.
    # No settings UI in Phase 1 — change here or via settings.set() at runtime.
    "github_org_or_user": "Rajasekar-Padmanabhan-exte_3stripes",

    # Maximum seconds to wait for a git clone operation to complete.
    "clone_timeout_seconds": 300,
}


class ToolSettings:
    """
    JSON-backed persistent settings store.

    Persisted file contains only user overrides.  DEFAULT_SETTINGS fills in
    any missing keys at read time.  All writes are atomic via os.replace().
    Missing or malformed files are treated as empty (all defaults returned).
    """

    def __init__(self, settings_path: Optional[str | Path] = None) -> None:
        self._path: Path = (
            Path(settings_path) if settings_path else _DEFAULT_SETTINGS_PATH
        )

    # ── Internal I/O ─────────────────────────────────────────────────────────

    def _load_raw(self) -> dict[str, Any]:
        """
        Read the raw overrides from disk.

        Returns an empty dict if the file is absent, unreadable, or not a
        JSON object.  The caller is never exposed to I/O or parse errors.
        """
        if not self._path.exists():
            return {}

        try:
            text = self._path.read_text(encoding="utf-8")
            data = json.loads(text)
            if not isinstance(data, dict):
                return {}
            return data
        except (json.JSONDecodeError, OSError, ValueError):
            return {}

    def _save(self, data: dict[str, Any]) -> None:
        """
        Atomically write settings overrides to disk.

        Writes to a temp file in the same directory as the settings file,
        then uses os.replace() for an atomic rename.  On failure the temp
        file is cleaned up and the settings file is left unchanged.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)

        fd, tmp_path = tempfile.mkstemp(
            dir=self._path.parent,
            prefix=".tool_settings_",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
                fh.write("\n")          # POSIX-friendly trailing newline
            os.replace(tmp_path, self._path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    # ── Public API ────────────────────────────────────────────────────────────

    def load(self) -> dict[str, Any]:
        """
        Return all settings with defaults applied.

        Merges persisted overrides over DEFAULT_SETTINGS so that:
          - Keys absent from the file receive their default value.
          - Keys present in the file override the default.
          - Keys only in DEFAULT_SETTINGS (new settings) are always present.
        """
        return {**DEFAULT_SETTINGS, **self._load_raw()}

    def get(self, key: str, default: Any = None) -> Any:
        """
        Return the value for a single setting key.

        Falls back to ``default`` (not the registered DEFAULT_SETTINGS value)
        only if the key is absent from both the file and DEFAULT_SETTINGS.
        In practice, any key defined in DEFAULT_SETTINGS will always have a
        value — this parameter is a safety net for ad-hoc keys.
        """
        return self.load().get(key, default)

    def set(self, key: str, value: Any) -> None:
        """
        Update a single setting and persist immediately.

        Only the overrides file is written — other default values are not
        materialised on disk.
        """
        data = self._load_raw()
        data[key] = value
        self._save(data)

    def update(self, changes: dict[str, Any]) -> None:
        """
        Update multiple settings at once and persist in a single atomic write.

        ``changes`` is merged into the current overrides; keys not present in
        ``changes`` are left untouched.
        """
        data = self._load_raw()
        data.update(changes)
        self._save(data)

    def reset(self) -> None:
        """
        Restore all settings to DEFAULT_SETTINGS and persist.

        Writes the full default dict to disk so the file reflects a clean
        baseline state.  Any previous overrides are discarded.
        """
        self._save(dict(DEFAULT_SETTINGS))

    @property
    def path(self) -> Path:
        """The resolved path of the backing JSON file (useful for diagnostics)."""
        return self._path


# ---------------------------------------------------------------------------
# Module-level default instance — import and use directly:
#   from tool_settings import settings
# ---------------------------------------------------------------------------
settings: ToolSettings = ToolSettings()

"""
Local repository registry — persistent JSON storage for registered repositories.

This module is intentionally standalone: no imports from bwce_validator,
no API routes, no GitHub calls, no git commands, no validation logic.

Usage
-----
From anywhere in the project:

    from repo_registry import registry          # default instance

    entry = registry.add(
        local_path=r"C:\\repos\\my-app",
        name="my-app",
        source="registered",
    )
    print(entry["id"])

    all_repos = registry.list_all()
    one       = registry.get(entry["id"])
    found     = registry.find_by_path(r"C:\\repos\\my-app")
    removed   = registry.remove(entry["id"])

Or with a custom storage path (useful in tests):

    from repo_registry import RepoRegistry
    reg = RepoRegistry(registry_path="/tmp/test_registry.json")
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# Default storage location — <project_root>/data/repo_registry.json
_DEFAULT_REGISTRY_PATH: Path = Path(__file__).parent / "data" / "repo_registry.json"

# Bump this when the entry schema changes so future migrations are possible.
_SCHEMA_VERSION: int = 1


class RegistryError(Exception):
    """Raised for registry-level violations (e.g. duplicate path)."""


class RepoRegistry:
    """
    JSON-backed registry of local BWCE repository directories.

    All writes are atomic: JSON is written to a sibling temp file and then
    renamed over the registry file with os.replace(), which is atomic on
    both Windows and POSIX — the registry is never partially written.

    A missing or malformed registry file is treated as an empty registry;
    the original file (if any) is never modified until the next successful
    write.
    """

    def __init__(self, registry_path: Optional[str | Path] = None) -> None:
        self._path: Path = (
            Path(registry_path) if registry_path else _DEFAULT_REGISTRY_PATH
        )

    # ── Internal I/O ─────────────────────────────────────────────────────────

    def _load(self) -> dict:
        """
        Read the registry from disk.

        Returns an empty-but-valid structure if the file is absent, unreadable,
        or does not match the expected schema.  The caller never sees an
        exception from a missing or malformed file.
        """
        empty: dict = {"version": _SCHEMA_VERSION, "repositories": []}

        if not self._path.exists():
            return empty

        try:
            text = self._path.read_text(encoding="utf-8")
            data = json.loads(text)
            if not isinstance(data, dict) or not isinstance(
                data.get("repositories"), list
            ):
                return empty
            return data
        except (json.JSONDecodeError, OSError, ValueError):
            return empty

    def _save(self, data: dict) -> None:
        """
        Atomically persist registry data to disk.

        Writes to a temp file in the same directory as the registry, then
        uses os.replace() for an atomic rename.  If either step fails the
        temp file is cleaned up and the registry file is left unchanged.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)

        fd, tmp_path = tempfile.mkstemp(
            dir=self._path.parent,
            prefix=".repo_registry_",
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

    def add(
        self,
        local_path: str,
        name: str,
        source: str = "registered",
        remote_url: Optional[str] = None,
    ) -> dict:
        """
        Add a repository entry to the registry.

        Args:
            local_path  Absolute path to the local repository directory.
            name        Human-readable label (directory name or repo name).
            source      "registered" — user pointed at an existing directory.
                        "cloned"     — tool cloned it from GitHub.
            remote_url  GitHub remote URL; None for manually registered repos.

        Returns:
            The newly created entry dict (includes the generated ``id``).

        Raises:
            RegistryError  If local_path already resolves to a registered path.
        """
        resolved = str(Path(local_path).resolve())
        data = self._load()

        for entry in data["repositories"]:
            if Path(entry["local_path"]).resolve() == Path(resolved).resolve():
                raise RegistryError(
                    f"Path already registered: {resolved}  (id={entry['id']})"
                )

        new_entry: dict = {
            "id":                str(uuid.uuid4()),
            "name":              name,
            "local_path":        resolved,
            "remote_url":        remote_url,
            "source":            source,
            "registered_at":     datetime.now(timezone.utc).isoformat(),
            "last_validated_at": None,
        }
        data["repositories"].append(new_entry)
        self._save(data)
        return new_entry

    def list_all(self) -> list[dict]:
        """Return all entries sorted newest-first by registration timestamp."""
        entries = self._load()["repositories"]
        return sorted(
            entries,
            key=lambda e: e.get("registered_at", ""),
            reverse=True,
        )

    def get(self, repo_id: str) -> Optional[dict]:
        """Return the entry with the given ID, or None if not found."""
        for entry in self._load()["repositories"]:
            if entry["id"] == repo_id:
                return entry
        return None

    def remove(self, repo_id: str) -> bool:
        """
        Remove the entry with the given ID.

        Returns:
            True if an entry was removed, False if no entry had that ID.
        """
        data = self._load()
        original_count = len(data["repositories"])
        data["repositories"] = [
            e for e in data["repositories"] if e["id"] != repo_id
        ]
        if len(data["repositories"]) == original_count:
            return False
        self._save(data)
        return True

    def find_by_path(self, local_path: str) -> Optional[dict]:
        """
        Return the entry whose local_path resolves to the same directory, or None.

        Uses Path.resolve() so drive-letter casing, trailing slashes, and ``..``
        segments on Windows do not cause false misses.
        """
        target = Path(local_path).resolve()
        for entry in self._load()["repositories"]:
            if Path(entry["local_path"]).resolve() == target:
                return entry
        return None

    def update_last_validated(self, repo_id: str) -> bool:
        """
        Stamp last_validated_at with the current UTC time for the given entry.

        Called by the validate-local-repo route after a successful validation run.

        Returns:
            True if the entry was found and updated, False otherwise.
        """
        data = self._load()
        for entry in data["repositories"]:
            if entry["id"] == repo_id:
                entry["last_validated_at"] = datetime.now(timezone.utc).isoformat()
                self._save(data)
                return True
        return False

    @property
    def path(self) -> Path:
        """The resolved path of the backing JSON file (useful for diagnostics)."""
        return self._path


# Module-level default instance backed by the project-root data/ directory.
# Import and use directly:
#   from repo_registry import registry
registry: RepoRegistry = RepoRegistry()

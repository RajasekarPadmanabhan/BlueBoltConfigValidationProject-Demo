"""
Git utility layer — local repository inspection and cloning.

This module is intentionally standalone: no imports from bwce_validator,
repo_registry, tool_settings, or any future modules.

Capabilities:
  1. is_git_repo()         — filesystem check, no subprocess.
  2. get_repo_info()       — reads remote URL, branch, HEAD SHA via git CLI.
  3. sanitize_git_error()  — strips embedded credentials from git messages.
  4. clone_repository()    — clones a GitHub repo and checks out a branch.

Subprocess rules enforced throughout:
  - Argument lists only — never shell=True, never string concatenation.
  - capture_output=True — stdout/stderr never reach the terminal.
  - text=True           — output decoded as UTF-8 automatically.
  - Explicit timeout    — git never blocks waiting for credentials.
  - GIT_TERMINAL_PROMPT=0 — credential prompts suppressed at the git level.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Optional


class GitServiceError(Exception):
    """
    Raised when a git operation fails or a path is not a valid repository.

    All public functions in this module raise only this exception type so
    callers can use a single ``except GitServiceError`` clause.
    """


# ---------------------------------------------------------------------------
# Internal helper
# ---------------------------------------------------------------------------

def _run_git(
    args: list[str],
    cwd: str,
    timeout: int = 10,
) -> tuple[str, int]:
    """
    Run a git subcommand and return ``(stdout_stripped, returncode)``.

    Enforces all subprocess safety rules:
      - Argument list (no shell=True).
      - Captured output (no terminal leakage).
      - GIT_TERMINAL_PROMPT=0 (no credential prompt hang).
      - Explicit timeout (no indefinite block in server context).

    Raises:
        GitServiceError  If git is not installed/not on PATH.
        GitServiceError  If the command exceeds ``timeout`` seconds.
    """
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"

    try:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except FileNotFoundError:
        raise GitServiceError(
            "git executable not found. "
            "Ensure git is installed and available on PATH."
        )
    except subprocess.TimeoutExpired:
        raise GitServiceError(
            f"git command timed out after {timeout}s: git {' '.join(args)}"
        )

    return result.stdout.strip(), result.returncode


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_git_repo(path: str | Path) -> bool:
    """
    Return True if ``path`` is a Git repository directory.

    Performs a pure filesystem check — no subprocess is invoked.

    Accepts both normal repositories (containing a ``.git/`` directory) and
    git worktrees (containing a ``.git`` file that points to the worktree
    metadata).  Both cases satisfy ``Path.exists()`` on the ``.git`` entry.

    Args:
        path  Directory to inspect.  Need not be the repository root.

    Returns:
        True if a ``.git`` entry exists under ``path``, False otherwise.
    """
    return (Path(path) / ".git").exists()


def get_repo_info(path: str | Path) -> dict[str, Optional[str]]:
    """
    Read basic metadata from a local Git repository.

    Runs three git commands against the repository at ``path``:

        git remote get-url origin
        git branch --show-current
        git rev-parse --short HEAD

    Each command is handled independently — a non-zero exit code for one
    command does not prevent the others from running.  Fields that cannot
    be determined are returned as ``None``.

    The ``remote_url`` value is passed through ``sanitize_git_error()``
    before being returned, so embedded credentials are never exposed even
    if the remote was configured with a token in the URL.

    Args:
        path  Absolute path to the repository root directory.

    Returns:
        {
            "remote_url":     str | None,
            "current_branch": str | None,
            "commit_sha":     str | None,
        }

    Raises:
        GitServiceError  If ``path`` is not a git repository.
        GitServiceError  If git is not installed or a command times out.
    """
    resolved = str(Path(path).resolve())

    if not is_git_repo(resolved):
        raise GitServiceError(f"Not a git repository: {resolved}")

    # ── remote URL ───────────────────────────────────────────────────────────
    # Non-zero return means no 'origin' remote — valid for a local-only repo.
    stdout, rc = _run_git(["remote", "get-url", "origin"], cwd=resolved)
    remote_url: Optional[str] = sanitize_git_error(stdout) if rc == 0 else None

    # ── current branch ───────────────────────────────────────────────────────
    # Empty stdout means detached HEAD (e.g. after `git checkout <sha>`).
    # Non-zero return means the command itself failed (unusual).
    stdout, rc = _run_git(["branch", "--show-current"], cwd=resolved)
    if rc != 0:
        current_branch: Optional[str] = None
    elif stdout == "":
        current_branch = "(detached HEAD)"
    else:
        current_branch = stdout

    # ── HEAD commit SHA ───────────────────────────────────────────────────────
    # Non-zero return means the repo has no commits yet.
    stdout, rc = _run_git(["rev-parse", "--short", "HEAD"], cwd=resolved)
    commit_sha: Optional[str] = stdout if rc == 0 else None

    return {
        "remote_url":     remote_url,
        "current_branch": current_branch,
        "commit_sha":     commit_sha,
    }


def sanitize_git_error(message: str) -> str:
    """
    Remove embedded credentials from a git error message or URL string.

    Git error messages and remote URLs can contain PATs or passwords
    embedded directly in the URL:

        https://ghp_AbCdEfGhIjKlMnOp@github.com/org/repo.git
        https://user:password@github.com/org/repo.git

    This function strips the credential segment, preserving the rest:

        https://github.com/org/repo.git

    The function is safe to call when no credentials are present — the
    string is returned unchanged in that case.

    This utility is intended to be called on every git error message before
    it is included in an API response, a log entry, or an exception message,
    to prevent accidental credential leakage.

    Args:
        message  Any string, typically a git error message or remote URL.

    Returns:
        The input string with any ``user@`` or ``token@`` credential
        segments removed from HTTP(S) URLs.
    """
    # Capture the scheme (group 1) and discard the credential segment (group 2).
    # Pattern matches:  https://anything-without-space-or-@  followed by @
    # Replacement keeps only group 1 (the scheme + //).
    return re.sub(r"(https?://)([^@\s]+@)", r"\1", message)


def clone_repository(
    owner: str,
    repo: str,
    branch: str,
    target_directory: str | Path,
    pat: str | None = None,
    timeout: int = 300,
) -> str:
    """
    Clone a GitHub repository into <target_directory>/<repo> and return the path.

    The branch is checked out during clone via --branch / --single-branch so
    only the requested history is transferred.

    PAT handling:
        When ``pat`` is supplied it is embedded in the clone URL only for the
        duration of the subprocess call.  It is never stored, logged, or
        returned.  ``sanitize_git_error()`` is applied to all stderr output
        before any message is raised, preventing accidental PAT exposure.

    Args:
        owner            GitHub organisation or user login.
        repo             Repository name (used as the clone destination folder).
        branch           Branch to clone and check out.
        target_directory Parent directory — repo is cloned into
                         <target_directory>/<repo>.
        pat              Optional GitHub PAT for private repositories.
        timeout          Maximum seconds to wait; read from tool_settings by
                         the caller — never hardcoded here.

    Returns:
        Absolute path string of the cloned repository directory.

    Raises:
        GitServiceError  On clone failure, timeout, or git not found.
    """
    parent = Path(target_directory).resolve()
    clone_dest = parent / repo

    # PAT embedded in URL arg-list only — subprocess arg, never a string we log.
    if pat:
        remote_url = f"https://{pat}@github.com/{owner}/{repo}.git"
    else:
        remote_url = f"https://github.com/{owner}/{repo}.git"

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"

    try:
        result = subprocess.run(
            [
                "git", "clone",
                "--branch", branch,
                "--single-branch",
                remote_url,
                str(clone_dest),
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except FileNotFoundError:
        raise GitServiceError(
            "git executable not found. "
            "Ensure git is installed and available on PATH."
        )
    except subprocess.TimeoutExpired:
        raise GitServiceError(
            f"git clone timed out after {timeout}s."
        )

    if result.returncode != 0:
        raw = result.stderr.strip() or result.stdout.strip()
        raise GitServiceError(sanitize_git_error(raw))

    return str(clone_dest)

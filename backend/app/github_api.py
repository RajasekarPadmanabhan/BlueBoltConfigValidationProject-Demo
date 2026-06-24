"""
GitHub REST API abstraction layer.

This module is the single location for all GitHub API communication.
It is intentionally isolated — it has no knowledge of:
  - The local filesystem or git CLI.
  - FastAPI or any web framework.
  - The repository registry or tool settings.
  - The validation pipeline.

Two public functions:
  search_repositories() — find repos by application name within an owner.
  list_branches()       — list branches for a selected repository.

Authentication
--------------
A Personal Access Token (PAT) may be supplied to any public function.
When supplied it is sent exclusively as an Authorization header.
The PAT is never placed in a URL, query string, exception message,
log entry, or return value.

Error handling
--------------
All requests exceptions are translated to GitHubApiError subclasses.
Callers never need to import or catch requests exceptions directly.

Timeout
-------
_REQUEST_TIMEOUT (10s) covers REST API calls only.
Network-intensive git operations (clone, fetch, pull, push) are NOT
performed here; those will use clone_timeout_seconds from tool_settings.py
when implemented in a later step.
"""

from __future__ import annotations

from typing import Optional

import requests

# ---------------------------------------------------------------------------
# SSL — use the native OS certificate store when available.
#
# On Windows the native store (Windows Certificate Store) includes corporate
# and enterprise root CAs installed by IT, which are required when the
# network uses SSL inspection (e.g. Zscaler, Blue Coat).  Python's default
# certifi bundle does not include these CAs, causing SSLError on those
# networks even though a browser on the same machine succeeds.
#
# truststore patches the global ssl module once at import time.  If
# truststore is not installed the import is silently skipped and certifi
# remains in use (no functional change on networks without SSL inspection).
# ---------------------------------------------------------------------------
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

_GITHUB_API_BASE = "https://api.github.com"

# Suitable for REST calls that return JSON quickly.
# Do NOT use this for git clone / fetch / pull / push — those require
# clone_timeout_seconds from tool_settings.py passed to _run_git().
_REQUEST_TIMEOUT = 10  # seconds


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------

class GitHubApiError(Exception):
    """
    Base exception for all GitHub API failures.

    Catch this to handle any GitHub-related error.  Catch a subclass to
    handle a specific failure mode.
    """


class GitHubAuthenticationError(GitHubApiError):
    """
    Raised on HTTP 401 or 403.

    Causes include: PAT not supplied, PAT expired, PAT lacks required scopes,
    or the search rate limit has been exceeded (GitHub returns 403 for this).
    """


class GitHubRepositoryNotFoundError(GitHubApiError):
    """
    Raised on HTTP 404.

    The repository does not exist, has been deleted, or is a private
    repository that the supplied PAT cannot access.
    """


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _build_headers(pat: Optional[str]) -> dict[str, str]:
    """
    Build GitHub API request headers.

    The Authorization header is added only when a PAT is supplied.
    The PAT is never written to a URL, query parameter, or any log.
    """
    headers: dict[str, str] = {
        "Accept":               "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if pat:
        headers["Authorization"] = f"Bearer {pat}"
    return headers


def _raise_for_status(response: requests.Response) -> None:
    """
    Map GitHub HTTP error codes to domain-specific exceptions.

    The response body excerpt included in GitHubApiError is from GitHub's
    own error payload and does not contain PAT values.
    """
    if response.ok:
        return

    status = response.status_code

    if status in (401, 403):
        raise GitHubAuthenticationError(
            f"GitHub authentication failed (HTTP {status}). "
            "Verify the PAT is valid and has the required scopes. "
            "HTTP 403 may also indicate that the API rate limit has been exceeded."
        )

    if status == 404:
        raise GitHubRepositoryNotFoundError(
            f"GitHub resource not found (HTTP {status}). "
            "The repository may not exist, or a PAT may be required to access it."
        )

    # Generic fallback — body excerpt is safe: GitHub error payloads do not
    # echo back PAT values, and we never embed PATs in request URLs.
    body_excerpt = response.text[:200].strip()
    raise GitHubApiError(
        f"GitHub API error (HTTP {status}): {body_excerpt}"
    )


def _get(
    url: str,
    params: dict[str, str | int],
    pat: Optional[str] = None,
) -> list | dict:
    """
    Execute an authenticated GET request against the GitHub API.

    Returns the parsed JSON body (list or dict depending on the endpoint).

    Raises:
        GitHubAuthenticationError      — HTTP 401 or 403.
        GitHubRepositoryNotFoundError  — HTTP 404.
        GitHubApiError                 — any other HTTP error, timeout,
                                         or connection failure.
    """
    headers = _build_headers(pat)
    try:
        response = requests.get(
            url,
            headers=headers,
            params=params,
            timeout=_REQUEST_TIMEOUT,
        )
    except requests.exceptions.Timeout:
        raise GitHubApiError(
            f"GitHub API request timed out after {_REQUEST_TIMEOUT}s. "
            "Check network connectivity or try again."
        )
    except requests.exceptions.SSLError as exc:
        # SSLError is a subclass of ConnectionError — must be caught first.
        # Common in corporate environments using SSL inspection proxies.
        # str(exc) contains the URL and SSL error detail; it never contains
        # the PAT because the PAT is only ever sent in the Authorization header.
        raise GitHubApiError(
            "SSL certificate verification failed connecting to api.github.com. "
            "In corporate environments this is typically caused by an SSL "
            "inspection proxy (e.g. Zscaler). "
            f"Detail: {str(exc)[:400]}"
        ) from exc
    except requests.exceptions.ConnectionError as exc:
        # Covers DNS failure, TCP connection refused, and proxy errors.
        # str(exc) is safe to include — PAT is only in headers, never in URLs.
        raise GitHubApiError(
            "Could not connect to api.github.com. "
            "Check network connectivity and proxy settings. "
            f"Detail: {str(exc)[:400]}"
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise GitHubApiError(f"GitHub API request failed: {exc}") from exc

    _raise_for_status(response)
    return response.json()


def _shape_repo(item: dict) -> dict:
    """Extract only the required fields from a GitHub repository object."""
    return {
        "name":        item.get("name", ""),
        "full_name":   item.get("full_name", ""),
        "description": item.get("description"),        # None is valid
        "private":     item.get("private", False),
        "updated_at":  item.get("updated_at"),         # None is valid
        "html_url":    item.get("html_url", ""),
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def search_repositories(
    query: str,
    github_org_or_user: str,
    pat: Optional[str] = None,
) -> list[dict]:
    """
    Search GitHub repositories by application name within a specific owner.

    GitHub distinguishes between personal accounts (``user:`` qualifier) and
    organisations (``org:`` qualifier).  This function tries ``user:`` first;
    if no results are returned it retries with ``org:``.  This covers both
    account types without the caller needing to know which applies.

    Results are sorted by most-recently-updated.

    Args:
        query              Search term — typically an application name or keyword.
        github_org_or_user GitHub personal account login or organisation name.
                           Sourced from tool_settings.DEFAULT_SETTINGS at the
                           call site; not read directly here.
        pat                Personal Access Token.  Optional.  When supplied,
                           increases rate limits and enables access to private
                           repositories.

    Returns:
        List of repository dicts (may be empty if no matches found):
        [
            {
                "name":        "repo-name",
                "full_name":   "owner/repo-name",
                "description": "Human-readable description or null",
                "private":     false,
                "updated_at":  "2026-06-24T08:00:00Z",
                "html_url":    "https://github.com/owner/repo-name"
            },
            ...
        ]

    Raises:
        GitHubAuthenticationError  — invalid PAT, insufficient scopes,
                                     or rate limit exceeded.
        GitHubApiError             — network error or unexpected API failure.
    """
    def _search(qualifier: str) -> list[dict]:
        q = f"{query} {qualifier}:{github_org_or_user}"
        data = _get(
            f"{_GITHUB_API_BASE}/search/repositories",
            params={"q": q, "per_page": 20, "sort": "updated", "order": "desc"},
            pat=pat,
        )
        return [_shape_repo(item) for item in data.get("items", [])]

    results = _search("user")
    if not results:
        results = _search("org")
    return results


def list_branches(
    owner: str,
    repo: str,
    pat: Optional[str] = None,
) -> dict[str, list[str]]:
    """
    Return branches for a GitHub repository, classified by naming convention.

    Branches whose names begin with ``release/`` are returned in
    ``release_branches``; all others are returned in ``branches``.
    Both lists contain branch name strings only — no raw GitHub objects.

    Returns up to 100 branches per category (GitHub API page limit).

    Args:
        owner  Repository owner — organisation name or personal account login.
        repo   Repository name.
        pat    Personal Access Token.  Optional.  Required for private repos.

    Returns:
        {
            "branches":         ["main", "develop", "feature/login-page", ...],
            "release_branches": ["release/1.0.0", "release/1.1.0", ...]
        }

    Raises:
        GitHubAuthenticationError      — invalid PAT, insufficient scopes,
                                         or rate limit exceeded.
        GitHubRepositoryNotFoundError  — repository not found or not accessible
                                         with the supplied PAT.
        GitHubApiError                 — network error or unexpected API failure.
    """
    url = f"{_GITHUB_API_BASE}/repos/{owner}/{repo}/branches"
    data = _get(url, params={"per_page": 100}, pat=pat)

    branches: list[str] = []
    release_branches: list[str] = []

    for branch in data:
        name = branch.get("name", "")
        if name.startswith("release/"):
            release_branches.append(name)
        else:
            branches.append(name)

    return {"branches": branches, "release_branches": release_branches}

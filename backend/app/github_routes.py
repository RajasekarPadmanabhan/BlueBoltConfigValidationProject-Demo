"""
GitHub integration API routes.

Registered at prefix /github in backend/app/main.py.

Endpoints exposed in this step:
  GET    /github/settings           — read current application settings
  PUT    /github/settings           — update application settings
  GET    /github/repos              — list all registered repositories
  DELETE /github/repos/{repo_id}    — remove a registry entry (no filesystem delete)
  GET    /github/search             — search GitHub repos by name
  GET    /github/branches           — list branches for a GitHub repository

Endpoints reserved for later steps (not implemented here):
  POST   /github/repos/register     — register an existing local directory
  POST   /github/repos/clone        — clone from GitHub to local directory
  POST   /github/repos/{id}/validate — validate a local repository
  GET    /github/repos/{id}/status  — git status of a local repository

PAT handling
------------
The GitHub Personal Access Token is read exclusively from the
X-GitHub-PAT request header.  It is never logged, stored, returned,
or included in any exception message.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, field_validator

from .github_api import (
    GitHubApiError,
    GitHubAuthenticationError,
    GitHubRepositoryNotFoundError,
    list_branches,
    search_repositories,
)
from .repo_registry import registry
from .tool_settings import settings

github_router = APIRouter(prefix="/github", tags=["GitHub"])


# ---------------------------------------------------------------------------
# Pydantic request models
# ---------------------------------------------------------------------------

class SettingsUpdate(BaseModel):
    """Request body for PUT /github/settings."""

    github_org_or_user: str
    clone_timeout_seconds: int

    @field_validator("github_org_or_user")
    @classmethod
    def org_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("github_org_or_user cannot be blank")
        return v

    @field_validator("clone_timeout_seconds")
    @classmethod
    def timeout_in_range(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("clone_timeout_seconds must be greater than 0")
        if v > 3600:
            raise ValueError("clone_timeout_seconds must not exceed 3600")
        return v


# ---------------------------------------------------------------------------
# Internal helper
# ---------------------------------------------------------------------------

def _github_error_to_http(exc: GitHubApiError) -> HTTPException:
    """
    Translate a GitHubApiError subclass to the appropriate HTTPException.

    GitHubAuthenticationError  → 401
    GitHubRepositoryNotFoundError → 404
    GitHubApiError (base)      → 502  (upstream GitHub API failure)
    """
    if isinstance(exc, GitHubAuthenticationError):
        return HTTPException(status_code=401, detail=str(exc))
    if isinstance(exc, GitHubRepositoryNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=502, detail=str(exc))


# ---------------------------------------------------------------------------
# Settings endpoints
# ---------------------------------------------------------------------------

@github_router.get(
    "/settings",
    summary="Read current application settings",
)
def get_settings():
    """
    Return all current application settings with defaults applied.

    Missing keys (e.g. after a fresh install) are filled from DEFAULT_SETTINGS.
    """
    return settings.load()


@github_router.put(
    "/settings",
    summary="Update application settings",
)
def put_settings(body: SettingsUpdate):
    """
    Update application settings and persist atomically.

    Both fields are required.  Returns the full updated settings dict
    after the write completes, so callers see the final persisted state.
    """
    settings.update(
        {
            "github_org_or_user":    body.github_org_or_user,
            "clone_timeout_seconds": body.clone_timeout_seconds,
        }
    )
    return settings.load()


# ---------------------------------------------------------------------------
# Repository registry endpoints
# ---------------------------------------------------------------------------

@github_router.get(
    "/repos",
    summary="List all registered repositories",
)
def get_repos():
    """
    Return all entries in the local repository registry, newest-first.

    The registry is populated by the register and clone endpoints (added in
    later steps).  Returns an empty list when no repositories are registered.
    """
    return {"repositories": registry.list_all()}


@github_router.delete(
    "/repos/{repo_id}",
    summary="Remove a repository from the registry",
)
def delete_repo(repo_id: str):
    """
    Remove a repository entry from the local registry by ID.

    This operation removes only the registry record.
    It does NOT delete any files from the filesystem.
    Returns 404 if no entry with the given ID exists.
    """
    removed = registry.remove(repo_id)
    if not removed:
        raise HTTPException(
            status_code=404,
            detail=f"No repository found in registry with id: {repo_id}",
        )
    return {"success": True, "removed_id": repo_id}


# ---------------------------------------------------------------------------
# GitHub search endpoint
# ---------------------------------------------------------------------------

@github_router.get(
    "/search",
    summary="Search GitHub repositories by application name",
)
def search(
    q: str = Query(
        ...,
        min_length=1,
        description="Search term — application name or keyword",
    ),
    x_github_pat: Optional[str] = Header(
        None,
        description="GitHub Personal Access Token (optional). "
                    "Increases rate limits and enables private repo access.",
    ),
):
    """
    Search GitHub repositories within the configured organisation or user account.

    The owner is read from tool_settings (github_org_or_user).
    The PAT, if supplied, is sent only in the Authorization header to GitHub —
    it is never logged, stored, or returned.

    Returns up to 20 repositories sorted by most-recently-updated.
    Results are an empty list (not an error) when no repositories match.
    """
    org = settings.get("github_org_or_user")
    try:
        results = search_repositories(
            query=q,
            github_org_or_user=org,
            pat=x_github_pat,
        )
    except GitHubApiError as exc:
        raise _github_error_to_http(exc)

    return {
        "repositories":   results,
        "query":          q,
        "searched_owner": org,
    }


# ---------------------------------------------------------------------------
# Branch discovery endpoint
# ---------------------------------------------------------------------------

@github_router.get(
    "/branches",
    summary="List branches for a GitHub repository",
)
def branches(
    owner: str = Query(
        ...,
        min_length=1,
        description="Repository owner — organisation or personal account login",
    ),
    repo: str = Query(
        ...,
        min_length=1,
        description="Repository name",
    ),
    x_github_pat: Optional[str] = Header(
        None,
        description="GitHub Personal Access Token (optional). "
                    "Required for private repositories.",
    ),
):
    """
    Return branches for the specified GitHub repository, classified by type.

    Branches beginning with 'release/' are returned in release_branches.
    All other branches are returned in branches.

    The PAT, if supplied, is sent only in the Authorization header to GitHub —
    it is never logged, stored, or returned.

    Returns up to 100 branches per category.
    """
    try:
        result = list_branches(owner=owner, repo=repo, pat=x_github_pat)
    except GitHubApiError as exc:
        raise _github_error_to_http(exc)

    return result

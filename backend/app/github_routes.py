"""
GitHub integration API routes.

Registered at prefix /github in backend/app/main.py.

Endpoints:
  GET    /github/settings                 — read current application settings
  PUT    /github/settings                 — update application settings
  GET    /github/repos                    — list all registered repositories
  DELETE /github/repos/{repo_id}          — remove a registry entry (no filesystem delete)
  POST   /github/repos/register           — register an existing local directory
  POST   /github/repos/clone              — clone from GitHub to local directory
  POST   /github/repos/{repo_id}/validate — validate a local repository
  GET    /github/search                   — search GitHub repos by name
  GET    /github/branches                 — list branches for a GitHub repository

PAT handling
------------
The GitHub Personal Access Token is read exclusively from the
X-GitHub-PAT request header.  It is never logged, stored, returned,
or included in any exception message.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator

from .github_api import (
    GitHubApiError,
    GitHubAuthenticationError,
    GitHubRepositoryNotFoundError,
    list_branches,
    search_repositories,
)
from .git_service import (
    GitServiceError,
    clone_repository,
    get_repo_info,
    is_git_repo,
)
from .repo_registry import RegistryError, registry
from .tool_settings import settings

# ---------------------------------------------------------------------------
# Scanner root — needed to import run_validation_from_dir and
# detect_protocol_violations without modifying any scanner files.
# Identical pattern to routes.py.
# ---------------------------------------------------------------------------
_SCANNER_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..")
)
if _SCANNER_ROOT not in sys.path:
    sys.path.insert(0, _SCANNER_ROOT)

from main import run_validation_from_dir          # noqa: E402
from bwce_validator.protocol_checker import (     # noqa: E402
    detect_protocol_violations,
)

github_router = APIRouter(prefix="/github", tags=["GitHub"])

# ---------------------------------------------------------------------------
# Jenkins URL helpers — mirrored from routes.py so that the validate
# endpoint produces an identical deployment_guidance block to ZIP validation.
# ---------------------------------------------------------------------------
_JENKINS_MAP: dict[str, str] = {
    "csddistribution": "https://jenkins.internal/job/BWCE/job/csddistribution/",
    "csdfulfillment":  "https://jenkins.internal/job/BWCE/job/csdfulfillment/",
    "mbfps":           "https://jenkins.internal/job/BWCE/job/mbfps/",
}
_JENKINS_GENERIC = "https://jenkins.internal/job/BWCE/"


def _resolve_jenkins_url(name: str) -> str:
    stem = name.lower()
    for ns, url in _JENKINS_MAP.items():
        if ns in stem:
            return url
    return _JENKINS_GENERIC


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


class RegisterRepoRequest(BaseModel):
    """Request body for POST /github/repos/register."""

    local_path: str

    @field_validator("local_path")
    @classmethod
    def path_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("local_path cannot be blank")
        return v


class CloneRepoRequest(BaseModel):
    """Request body for POST /github/repos/clone."""

    owner: str
    repo: str
    branch: str
    target_directory: str

    @field_validator("owner", "repo", "branch", "target_directory")
    @classmethod
    def field_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("field cannot be blank")
        return v


# ---------------------------------------------------------------------------
# Internal helper
# ---------------------------------------------------------------------------

def _github_error_to_http(exc: GitHubApiError) -> HTTPException:
    """
    Translate a GitHubApiError subclass to the appropriate HTTPException.

    GitHubAuthenticationError     → 401
    GitHubRepositoryNotFoundError → 404
    GitHubApiError (base)         → 502  (upstream GitHub API failure)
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
# Repository registry — list and delete
# ---------------------------------------------------------------------------

@github_router.get(
    "/repos",
    summary="List all registered repositories",
)
def get_repos():
    """
    Return all entries in the local repository registry, newest-first.

    Returns an empty list when no repositories are registered.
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
# Register an existing local repository
# ---------------------------------------------------------------------------

@github_router.post(
    "/repos/register",
    summary="Register an existing local Git repository",
    status_code=201,
)
def register_repo(body: RegisterRepoRequest):
    """
    Register a local directory that already contains a Git repository.

    Validates that the path exists, is a directory, and is a valid Git
    repository before adding it to the persistent registry.

    Returns 400 if the path is missing, not a directory, or not a git repo.
    Returns 409 if the path is already registered.
    """
    resolved = Path(body.local_path).resolve()

    if not resolved.exists():
        raise HTTPException(
            status_code=400,
            detail=f"Path does not exist: {body.local_path}",
        )
    if not resolved.is_dir():
        raise HTTPException(
            status_code=400,
            detail=f"Path is not a directory: {body.local_path}",
        )

    try:
        if not is_git_repo(resolved):
            raise HTTPException(
                status_code=400,
                detail=f"Not a git repository: {body.local_path}",
            )
        info = get_repo_info(resolved)
    except GitServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    try:
        entry = registry.add(
            local_path=str(resolved),
            name=resolved.name,
            source="registered",
            remote_url=info.get("remote_url"),
        )
    except RegistryError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return {**entry, "current_branch": info.get("current_branch")}


# ---------------------------------------------------------------------------
# Clone a repository from GitHub
# ---------------------------------------------------------------------------

@github_router.post(
    "/repos/clone",
    summary="Clone a GitHub repository and register it",
    status_code=201,
)
def clone_repo(
    body: CloneRepoRequest,
    x_github_pat: Optional[str] = Header(
        None,
        description="GitHub Personal Access Token (optional). "
                    "Required for private repositories. Never stored.",
    ),
):
    """
    Clone a GitHub repository into <target_directory>/<repo_name> and register it.

    The clone destination is always <target_directory>/<repo_name>.
    Existing folders are never overwritten — a 409 is returned instead.

    Returns 400 if target_directory does not exist.
    Returns 409 if the destination directory already exists.
    Returns 409 if the path is already registered.
    Returns 502 on git clone failure.
    The PAT is used only for the clone operation — never stored, logged, or returned.
    """
    parent = Path(body.target_directory).resolve()

    if not parent.exists():
        raise HTTPException(
            status_code=400,
            detail=f"target_directory does not exist: {body.target_directory}",
        )
    if not parent.is_dir():
        raise HTTPException(
            status_code=400,
            detail=f"target_directory is not a directory: {body.target_directory}",
        )

    clone_dest = parent / body.repo
    if clone_dest.exists():
        raise HTTPException(
            status_code=409,
            detail=f"Destination already exists: {clone_dest}",
        )

    timeout = settings.get("clone_timeout_seconds")

    try:
        clone_path = clone_repository(
            owner=body.owner,
            repo=body.repo,
            branch=body.branch,
            target_directory=parent,
            pat=x_github_pat,
            timeout=timeout,
        )
    except GitServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    try:
        info = get_repo_info(clone_path)
    except GitServiceError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    try:
        entry = registry.add(
            local_path=clone_path,
            name=body.repo,
            source="cloned",
            remote_url=info.get("remote_url"),
        )
    except RegistryError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return {
        **entry,
        "current_branch": info.get("current_branch"),
        "clone_path": clone_path,
    }


# ---------------------------------------------------------------------------
# Validate a registered repository
# ---------------------------------------------------------------------------

@github_router.post(
    "/repos/{repo_id}/validate",
    summary="Validate a registered repository",
)
def validate_repo(repo_id: str):
    """
    Run the BWCE validation pipeline against a registered local repository.

    Produces the exact same report structure as POST /validate (ZIP upload),
    including the protocol_check and deployment_guidance blocks.
    Stamps last_validated_at in the registry on success.

    Returns 404 if the repository is not registered.
    Returns 400 if the local path no longer exists on disk.
    Returns 500 on pipeline failure.
    """
    entry = registry.get(repo_id)
    if not entry:
        raise HTTPException(
            status_code=404,
            detail=f"No repository found in registry with id: {repo_id}",
        )

    local_path = entry["local_path"]
    if not Path(local_path).is_dir():
        raise HTTPException(
            status_code=400,
            detail=f"Repository directory does not exist: {local_path}",
        )

    try:
        report = run_validation_from_dir(local_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Validation error: {exc}")

    report["protocol_check"] = detect_protocol_violations(
        resource_by_file   = report.get("resource_files", {}),
        process_by_file    = report.get("process_files", {}),
        process_activities = report.get("process_activities", {}),
        validation_global  = report.get("validation_result", {}).get("global", {}),
        env_config         = report.get("env_config", {}),
        bw_resource_types  = report.get("resource_bw_types", []),
    )

    passed = report["validation_result"]["summary"]["validation_passed"]
    report["deployment_guidance"] = {
        "ready":       passed,
        "message":     "Ready for deployment" if passed else "Fix issues before deployment",
        "jenkins_url": _resolve_jenkins_url(entry["name"]),
    }

    registry.update_last_validated(repo_id)

    return JSONResponse(content=report)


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

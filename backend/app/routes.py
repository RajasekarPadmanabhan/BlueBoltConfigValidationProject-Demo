"""
POST /validate — the single validation endpoint.

This module is the only bridge between FastAPI and the existing scanner.
It:
  1. Accepts a ZIP upload + compare_configs flag via multipart form.
  2. Writes the upload to a named temp file (scanner needs a real path).
  3. Calls run_validation() from the existing scanner entry point — unchanged.
  4. Enriches the response with deployment_guidance (API layer only).
  5. Cleans up the temp file regardless of success or failure.

No scanner code is modified.  The scanner root is located by resolving
two directories up from this file (backend/app/ -> backend/ -> scanner root).
"""

import os
import sys
import tempfile

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse

# ── Locate the scanner root and inject it into sys.path ──────────────────────
# File layout:
#   ConfigFileValidator/          ← scanner root  (main.py + bwce_validator/)
#     backend/
#       app/
#         routes.py               ← this file
#
# __file__ resolves to  .../backend/app/routes.py
# two levels up         .../               (ConfigFileValidator/)
_SCANNER_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..")
)
if _SCANNER_ROOT not in sys.path:
    sys.path.insert(0, _SCANNER_ROOT)

# Import the scanner entry-point function — no scanner file is changed.
from main import run_validation  # noqa: E402

# Protocol checker lives in the scanner package; imported here so no scanner
# core logic is modified.
from bwce_validator.protocol_checker import detect_protocol_violations  # noqa: E402

# ── Jenkins namespace → URL mapping (mirrors main.py _JENKINS_NAMESPACE_MAP) ─
_JENKINS_MAP: dict[str, str] = {
    "csddistribution": "https://jenkins.internal/job/BWCE/job/csddistribution/",
    "csdfulfillment":  "https://jenkins.internal/job/BWCE/job/csdfulfillment/",
    "mbfps":           "https://jenkins.internal/job/BWCE/job/mbfps/",
}
_JENKINS_GENERIC = "https://jenkins.internal/job/BWCE/"


def _resolve_jenkins_url(filename: str) -> str:
    """Return a Jenkins URL inferred from the ZIP file name."""
    stem = os.path.splitext(filename)[0].lower()
    for ns, url in _JENKINS_MAP.items():
        if ns in stem:
            return url
    return _JENKINS_GENERIC


# ─────────────────────────────────────────────────────────────────────────────

router = APIRouter()


@router.post("/validate", tags=["validation"])
async def validate(
    file: UploadFile = File(..., description="BWCE project ZIP archive"),
    compare_configs: bool = Form(
        False,
        description="When true, cross-compares token values across environments",
    ),
):
    """
    Validate a BWCE project ZIP archive.

    Returns the full scanner JSON report enriched with a `deployment_guidance`
    block containing the ready/not-ready status and the relevant Jenkins URL.
    """
    # ── Basic input validation ────────────────────────────────────────────────
    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(
            status_code=400,
            detail="Only ZIP archives are accepted. Please upload a .zip file.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    # ── Write upload to a named temp file (scanner requires a file path) ──────
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        # ── Run the scanner pipeline — no scanner code is modified ────────────
        report = run_validation(tmp_path, compare_configs=compare_configs)

        # ── Protocol governance check (API layer only — no scanner change) ─────
        report["protocol_check"] = detect_protocol_violations(
            resource_by_file   = report.get("resource_files", {}),
            process_by_file    = report.get("process_files", {}),
            process_activities = report.get("process_activities", {}),
            validation_global  = report.get("validation_result", {}).get("global", {}),
            env_config         = report.get("env_config", {}),
            bw_resource_types  = report.get("resource_bw_types", []),
        )

        # ── Augment response with deployment guidance (API layer only) ────────
        passed = report["validation_result"]["summary"]["validation_passed"]
        report["deployment_guidance"] = {
            "ready":       passed,
            "message":     "Ready for deployment" if passed else "Fix issues before deployment",
            "jenkins_url": _resolve_jenkins_url(file.filename or ""),
        }

        return JSONResponse(content=report)

    except (FileNotFoundError, ValueError) as exc:
        # Scanner raises these for invalid or non-existent ZIPs
        raise HTTPException(status_code=400, detail=str(exc))

    except HTTPException:
        raise  # Re-raise our own 400 errors unchanged

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Processing error: {exc}",
        )

    finally:
        # Always remove the temp file, even if the scanner raised
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)

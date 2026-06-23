"""
BWCE Auto Token Scanner — CLI entry point.

Usage
-----
Validate a project ZIP and print the JSON report to stdout:
    python main.py path/to/project.zip

Write the report to a file and show a summary dashboard:
    python main.py path/to/project.zip --output report.json

Cross-compare token values across environments:
    python main.py path/to/project.zip --compare-configs --output report.json

Exit codes
----------
0  All tokens are accounted for in config (validation passed).
1  Input error (file not found or not a valid ZIP).
2  Validation failed — one or more tokens are missing from config.
   Non-zero exit makes it easy to fail a CI/CD build on missing tokens.
"""

import argparse
import shutil
import sys
from pathlib import Path

from bwce_validator import (
    extract_zip,
    scan_process_files,
    scan_resource_files,
    scan_substvar_file,
    scan_process_activities,
    scan_resource_bw_types,
    collect_all_process_tokens,
    collect_all_resource_tokens,
    read_env_configs,
    compare,
    build_report,
    to_json,
)

# Namespace → Jenkins folder URL mapping.
# Add entries here to map project name segments to your team's Jenkins folders.
_JENKINS_NAMESPACE_MAP = {
    "csddistribution": "https://jenkins.internal/job/BWCE/job/csddistribution/",
    "csdfulfillment":  "https://jenkins.internal/job/BWCE/job/csdfulfillment/",
    "mbfps":           "https://jenkins.internal/job/BWCE/job/mbfps/",
}
_JENKINS_GENERIC_URL = "https://jenkins.internal/job/BWCE/"


def _detect_jenkins_url(zip_path: str) -> str:
    """Return a Jenkins URL inferred from the project namespace in the ZIP filename."""
    stem = Path(zip_path).stem.lower()
    for ns, url in _JENKINS_NAMESPACE_MAP.items():
        if ns in stem:
            return url
    return _JENKINS_GENERIC_URL


def _run_pipeline(dir_path: str, compare_configs: bool = False) -> dict:
    """
    Execute the validation pipeline against an already-extracted directory.

    This is the shared core used by both run_validation() (ZIP upload) and
    run_validation_from_dir() (local working copy).  It has no knowledge of
    where the directory came from and performs no cleanup.

    Pipeline stages:
      1. Scan .bwp / .bwm files — hybrid XML + regex extraction.
      2. Scan resource files   — XML <substitutionBindings> extraction.
      3. Scan .substvar file   — build the authoritative token reference set.
      4. Read YAML ConfigMaps  — grouped by environment (dev/sit/uat/prod).
      5. Validate:             — SUBSTVAR check (global) + per-env config check
                                 + Fortanix password governance
                                 + unused token detection.
      6. Build and return the structured report dict.
    """
    process_by_file  = scan_process_files(dir_path)
    resource_by_file = scan_resource_files(dir_path)
    substvar_tokens  = scan_substvar_file(dir_path)
    env_config       = read_env_configs(dir_path)

    all_process  = collect_all_process_tokens(process_by_file)
    all_resource = collect_all_resource_tokens(resource_by_file)

    validation = compare(
        all_process, all_resource, substvar_tokens, env_config,
        compare_configs=compare_configs,
    )
    report = build_report(
        process_by_file, resource_by_file, substvar_tokens, env_config, validation
    )

    # Attach protocol detection data for the API layer.
    # process_activities — Layer 1 activity matching
    # resource_bw_types  — Layer 2b BW resource type signals
    report["process_activities"] = scan_process_activities(dir_path)
    report["resource_bw_types"]  = scan_resource_bw_types(dir_path)

    return report


def run_validation(zip_path: str, compare_configs: bool = False) -> dict:
    """
    Execute the full validation pipeline for a BWCE project ZIP.

    Extracts the ZIP to a temp directory, delegates to _run_pipeline(), then
    always cleans up the temp directory regardless of success or failure.

    Args:
        zip_path        Path to the BWCE project ZIP archive.
        compare_configs When True, cross-compares token values across environments
                        and populates "env_mismatch_summary" in the report.
    """
    tmp_dir = None
    try:
        tmp_dir = extract_zip(zip_path)
        return _run_pipeline(tmp_dir, compare_configs=compare_configs)
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def run_validation_from_dir(dir_path: str, compare_configs: bool = False) -> dict:
    """
    Execute the full validation pipeline against a local directory.

    Intended for use with a local working copy (e.g. a cloned Git repository).
    The directory is NOT modified and NOT cleaned up — the caller owns the
    lifecycle of the directory.

    Args:
        dir_path        Absolute path to an extracted BWCE project directory.
        compare_configs When True, cross-compares token values across environments
                        and populates "env_mismatch_summary" in the report.

    Raises:
        ValueError  If dir_path does not exist or is not a directory.
    """
    if not Path(dir_path).is_dir():
        raise ValueError(f"Not a valid directory: {dir_path}")
    return _run_pipeline(dir_path, compare_configs=compare_configs)


def _print_summary(report: dict) -> None:
    """Print the enhanced validation summary dashboard to stdout."""
    vr = report["validation_result"]
    s  = vr["summary"]

    total_files  = len(report.get("process_files", {})) + len(report.get("resource_files", {}))
    total_tokens = s["total_process_tokens"] + s["total_resource_tokens"]
    unused       = vr["global"].get("unused_tokens", {})

    print()
    print("=" * 60)
    print("VALIDATION SUMMARY")
    print("=" * 60)
    print()
    print(f"  Total Files Scanned       : {total_files}")
    print(f"  Total Tokens Identified   : {total_tokens}")
    print()
    print(f"  Valid Tokens              : {s['valid_token_count']}")
    print(f"  Invalid Tokens            : {s['invalid_token_count']}")
    print(f"  Should be Tokenized       : {s['should_be_tokenized_count']}")
    print(f"  Security Warnings         : {s.get('security_warnings_count', 0)}")
    if unused.get("count", 0):
        print(f"  Unused SUBSTVAR Tokens    : {unused['count']}")

    print()
    print("-" * 60)
    print("ENVIRONMENT VALIDATION")
    print("-" * 60)
    print()

    for env in ["dev", "sit", "uat", "prod"]:
        if env not in s["environments"]:
            continue
        es   = s["environments"][env]
        mark = "PASS" if es["passed"] else "FAIL"
        print(
            f"  {env.upper():<6} -> {mark}  "
            f"(matched={es['matched_count']}  "
            f"missing={es['missing_count']}  "
            f"invalid={es['invalid_count']})"
        )
        if not es["passed"]:
            env_result = vr["environments"].get(env, {})
            for tkn in env_result.get("missing", []):
                print(f"           missing -> {tkn}")
            for iv in env_result.get("invalid_values", []):
                print(f"           empty   -> {iv['token_name']}")

    # -- Security warnings (Fortanix governance) --
    sec_warns = vr["global"].get("security_warnings", [])
    if sec_warns:
        print()
        print("-" * 60)
        print("SECURITY WARNINGS  (Fortanix Governance)")
        print("-" * 60)
        for w in sec_warns:
            print(f"  [SECURITY] {w['property_name']}: {w['issue']}")
            for rec in w.get("recommendation", []):
                print(f"             -> {rec}")

    # -- Should be tokenized --
    if vr["global"]["should_be_tokenized"]:
        print()
        print("-" * 60)
        print("SHOULD BE TOKENIZED")
        print("-" * 60)
        for t in vr["global"]["should_be_tokenized"]:
            print(f"  {t['property_name']} = '{t['property_value']}'")

    # -- Invalid tokens --
    if vr["global"]["invalid_tokens"]:
        print()
        print("-" * 60)
        print("INVALID TOKENS  (not declared in SUBSTVAR)")
        print("-" * 60)
        for t in vr["global"]["invalid_tokens"]:
            print(f"  [{t.get('source', '?')}] {t['token_name']}")

    # -- Cross-environment mismatches (only present when --compare-configs used) --
    mismatches = vr.get("env_mismatch_summary", [])
    if mismatches:
        print()
        print("-" * 60)
        print("CROSS-ENVIRONMENT VALUE MISMATCHES")
        print("-" * 60)
        for m in mismatches:
            print(f"  {m['token_name']}:")
            for key, val in m.items():
                if key == "token_name":
                    continue
                print(f"    {key}: {val!r}")

    overall = "PASS" if s["validation_passed"] else "FAIL"
    print()
    print("=" * 60)
    print(f"  OVERALL STATUS: {overall}")
    print("=" * 60)
    print()


def _print_jenkins_guidance(report: dict, zip_path: str) -> None:
    """Print Jenkins deployment guidance after the summary dashboard."""
    passed      = report["validation_result"]["summary"]["validation_passed"]
    jenkins_url = _detect_jenkins_url(zip_path)

    print("-" * 60)
    print("DEPLOYMENT GUIDANCE")
    print("-" * 60)
    if passed:
        print("  Status  : Ready for deployment")
    else:
        print("  Status  : Fix issues before deployment")
        print("  Action  : Resolve invalid / missing tokens, then re-validate")
    print(f"  Jenkins : {jenkins_url}")
    print("-" * 60)
    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="BWCE Auto Token Scanner — validates %%TOKEN%% usage against config files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Exit codes:\n"
            "  0  Validation passed (all tokens defined in config)\n"
            "  1  Input error (file missing or invalid ZIP)\n"
            "  2  Validation failed (missing token definitions)\n"
        ),
    )
    parser.add_argument("zip_file", help="Path to the BWCE project ZIP archive")
    parser.add_argument(
        "--output", "-o",
        metavar="FILE",
        help="Write the JSON report to FILE instead of printing to stdout",
    )
    parser.add_argument(
        "--compare-configs",
        action="store_true",
        default=False,
        help=(
            "Compare token values across all environments and report mismatches. "
            "Adds 'env_mismatch_summary' to the report (informational only)."
        ),
    )
    args = parser.parse_args()

    try:
        report = run_validation(args.zip_file, compare_configs=args.compare_configs)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    json_output = to_json(report)

    if args.output:
        Path(args.output).write_text(json_output, encoding="utf-8")
        print(f"Report written to: {args.output}")
        _print_summary(report)
        _print_jenkins_guidance(report, args.zip_file)
    else:
        print(json_output)

    if not report["validation_result"]["summary"]["validation_passed"]:
        sys.exit(2)


if __name__ == "__main__":
    main()

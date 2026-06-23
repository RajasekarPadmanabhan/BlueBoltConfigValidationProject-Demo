"""
bwce_validator — TIBCO BWCE Auto Token Scanner
===============================================

Public API surface for programmatic use:

    from bwce_validator import run_validation

    report = run_validation("my_project.zip")
    print(report["validation_result"]["summary"])

Lower-level building blocks are also importable directly from their modules
when you need fine-grained control over individual pipeline stages.
"""

from .extractor import (
    extract_zip,
    extract_process_tokens,
    extract_resource_tokens,
    extract_substvar_tokens,
    extract_process_activities,
    RESOURCE_EXTENSIONS,
)
from .scanner import (
    scan_process_files,
    scan_resource_files,
    scan_substvar_file,
    scan_process_activities,
    scan_resource_bw_types,
    collect_all_process_tokens,
    collect_all_resource_tokens,
    collect_all_tokens,        # legacy
    collect_all_properties,    # legacy
)
from .config_reader import (
    read_env_configs,
    read_config_files,         # legacy
    collect_all_config,
    collect_all_keys,
)
from .validator import compare
from .reporter import build_report, to_json

__all__ = [
    # Extraction
    "extract_zip",
    "extract_process_tokens",
    "extract_resource_tokens",
    "extract_substvar_tokens",
    "extract_process_activities",
    "RESOURCE_EXTENSIONS",
    # Scanning
    "scan_process_files",
    "scan_resource_files",
    "scan_substvar_file",
    "scan_process_activities",
    "scan_resource_bw_types",
    "collect_all_process_tokens",
    "collect_all_resource_tokens",
    "collect_all_tokens",
    "collect_all_properties",
    # Config
    "read_env_configs",
    "read_config_files",
    "collect_all_config",
    "collect_all_keys",
    # Validation & reporting
    "compare",
    "build_report",
    "to_json",
]

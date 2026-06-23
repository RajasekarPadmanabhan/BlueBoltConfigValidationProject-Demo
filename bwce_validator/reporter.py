"""Assembles all scan data and validation results into the final JSON report."""

import json
from typing import Dict, List, Set


def build_report(
    process_by_file:  Dict[str, List[dict]],
    resource_by_file: Dict[str, List[dict]],
    substvar_tokens:  Set[str],
    env_config:       Dict[str, Dict[str, str]],
    validation:       dict,
) -> dict:
    """
    Combine all pipeline outputs into a single report dict.

    Report sections:
      validation_result  — global classifications, per-env results, summary
      process_files      — per-file property dicts from .bwp / .bwm scans
      resource_files     — per-file token dicts from resource file scans
      substvar_tokens    — sorted list of tokens from the .substvar file
      env_config         — per-environment key-value pairs from ConfigMap files
    """
    return {
        "validation_result": validation,
        "process_files":     dict(process_by_file),
        "resource_files":    dict(resource_by_file),
        "substvar_tokens":   sorted(substvar_tokens),
        "env_config":        dict(env_config),
    }


def to_json(report: dict, indent: int = 2) -> str:
    """Serialise a report dict to a formatted JSON string."""
    return json.dumps(report, indent=indent)

"""
Core validation logic for BWCE token scanning.

Validation is split into two layers:

  Global layer  (source validation against SUBSTVAR)
    invalid_tokens      — %%TOKEN%% used in process/resource files not in SUBSTVAR
    should_be_tokenized — literal property whose name matches a SUBSTVAR token
                          (developer forgot to wrap the value in %% %%)
    valid_hardcoded     — literal property with no SUBSTVAR match (intentional)
    security_warnings   — password tokens present in ConfigMap (Case 2: exposure) → WARN
    password_info       — password tokens absent from ConfigMap (Case 1: correct Fortanix pattern)
    unused_tokens       — tokens in SUBSTVAR not referenced anywhere (informational)

  Overall status (summary.overall_status):
    PASS — no hard failures and no security/governance warnings
    WARN — validation passes but security_warnings > 0
    FAIL — hard failures (invalid tokens, missing/empty config values)

  Environment layer  (config value validation per env)
    matched        — valid non-secret token present with a non-empty value in this env's config
    missing        — valid non-secret token has no key in this env's config
    invalid_values — valid non-secret token key exists but value is empty or null
    (secret/password tokens are intentionally excluded from this layer — see password_info)

If no SUBSTVAR file is found (substvar_tokens is empty), the global SUBSTVAR check
is skipped and all tokens are treated as valid for environment validation.

Process tokens carry full metadata (property_name, property_value, is_tokenized)
produced by the hybrid XML+regex extractor in extractor.py.
"""

from typing import Dict, List, Set

# Token name substrings (case-insensitive) that trigger Fortanix password governance.
#
# "TOKEN" and "KEY" are intentionally excluded: they produce false positives on
# non-secret names such as KAFKA_CONNECTION_TIMEOUT or OFFSET_KEY.
_PASSWORD_KEYWORDS = frozenset({
    "PASSWORD",
    "PWD",
    "SECRET",
    "CREDENTIAL",
    "APIKEY",
    "API_KEY",
})


def _is_password_token(token_name: str) -> bool:
    """Return True if token_name contains any password-related keyword (case-insensitive)."""
    upper = token_name.upper()
    return any(kw in upper for kw in _PASSWORD_KEYWORDS)


# Per-environment security policy for secret/password governance.
#
# "FAIL" — secret exposed in this environment blocks deployment readiness
#           (controlled delivery environments: SIT and UAT).
# "WARN" — secret exposed in this environment raises a review advisory only
#           (developer/operational environments: DEV and PROD).
#
# Environments not present in this dict default to "WARN".
ENV_SECURITY_POLICY: Dict[str, str] = {
    "DEV":  "WARN",   # developer environment — advisory only
    "SIT":  "FAIL",   # system integration testing — blocks deployment
    "UAT":  "FAIL",   # user acceptance testing  — blocks deployment
    "PROD": "WARN",   # production — advisory (operational exceptions may apply)
}


def compare(
    process_tokens:  List[dict],
    resource_tokens: List[dict],
    substvar_tokens: Set[str],
    env_config:      Dict[str, Dict[str, str]],
    compare_configs: bool = False,
) -> dict:
    """
    Validate all extracted tokens against SUBSTVAR and per-environment config.

    Args:
        process_tokens   Flat list of token dicts from scan_process_files.
                         Each dict has: source, token_name.
        resource_tokens  Flat list of resource token dicts from scan_resource_files.
                         Each dict has: source, token_name, prop_name_raw.
        substvar_tokens  Set of authoritative token names from the .substvar file.
                         Empty set = no SUBSTVAR file found; skip SUBSTVAR checks.
        env_config       {"dev": {key: value}, "sit": {...}, "uat": {...}, "prod": {...}}
        compare_configs  When True, cross-compares token values across environments and
                         populates "env_mismatch_summary". Default False (zero overhead).

    Returns:
        Structured dict with "global", "environments", "env_mismatch_summary",
        and "summary" sections.
    """
    has_substvar = len(substvar_tokens) > 0

    invalid_tokens:      List[dict] = []
    should_be_tokenized: List[dict] = []
    valid_hardcoded:     List[dict] = []
    valid_token_names:   Set[str]   = set()

    # ── Global: classify process tokens ───────────────────────────────────────
    for prop in process_tokens:
        if prop.get("is_tokenized"):
            # %%TOKEN%% reference — validate against SUBSTVAR
            token = prop.get("token_name")
            if not token:
                continue
            if has_substvar and token not in substvar_tokens:
                invalid_tokens.append({
                    "token_name":    token,
                    "property_name": prop.get("property_name", token),
                    "source":        "process",
                })
            else:
                valid_token_names.add(token)
        else:
            # Literal (non-tokenized) value — check if developer forgot to tokenize
            prop_name  = prop.get("property_name", "")
            prop_value = (prop.get("property_value") or "").strip()
            if has_substvar and prop_name in substvar_tokens:
                # Property name matches a SUBSTVAR token → should use %%prop_name%%
                should_be_tokenized.append({
                    "property_name":          prop_name,
                    "property_value":         prop_value,
                    "matching_substvar_token": prop_name,
                })
            else:
                valid_hardcoded.append({
                    "property_name":  prop_name,
                    "property_value": prop_value,
                })

    # ── Global: classify resource tokens ──────────────────────────────────────
    for rt in resource_tokens:
        token = rt.get("token_name")
        if not token:
            continue
        if has_substvar and token not in substvar_tokens:
            invalid_tokens.append({
                "token_name":    token,
                "source":        "resource",
                "prop_name_raw": rt.get("prop_name_raw", ""),
            })
        else:
            valid_token_names.add(token)

    # ── Fortanix: classify password-related valid tokens (informational layer) ─
    security_warnings: List[dict] = []
    password_info:     List[dict] = []

    for token in sorted(valid_token_names):
        if not _is_password_token(token):
            continue
        # Find which environments expose this token in their ConfigMap
        exposed_envs = [
            env_name.upper()
            for env_name, kv in env_config.items()
            if token in kv
        ]
        if exposed_envs:
            # Case 2 — password value stored in ConfigMap: security exposure.
            # Determine per-environment severity using ENV_SECURITY_POLICY.
            env_breakdown = [
                {"env": env, "severity": ENV_SECURITY_POLICY.get(env, "WARN")}
                for env in sorted(exposed_envs)
            ]
            # Worst-case severity drives overall governance decision.
            worst_severity = (
                "FAIL" if any(e["severity"] == "FAIL" for e in env_breakdown)
                else "WARN"
            )
            env_label = ", ".join(
                f"{e['env']} ({e['severity']})" for e in env_breakdown
            )
            security_warnings.append({
                "property_name": token,
                "severity":      worst_severity,
                "env_breakdown": env_breakdown,
                "issue": (
                    f"Sensitive password/secret property found in {env_label} "
                    f"ConfigMap: {token}. "
                    "Remove this property from ConfigMap and ensure the Fortanix "
                    "Jenkins job is used for secret management."
                ),
                "recommendation": [
                    "Remove from ConfigMap immediately",
                    "Run Jenkins job: FortanixCreateSecret",
                    "Run Jenkins job: FortanixSyncSecret",
                ],
            })
        else:
            # Case 1 — password absent from ConfigMap: correct Fortanix pattern
            password_info.append({
                "property_name": token,
                "message": (
                    f"Password/secret-related property detected: {token}. "
                    "Ensure the corresponding value is managed through Fortanix / "
                    "external secret management and the Fortanix Jenkins job "
                    "has been executed."
                ),
                "recommendation": [
                    "Run Jenkins job: FortanixCreateSecret",
                    "Run Jenkins job: FortanixSyncSecret",
                ],
            })

    # ── Unused tokens: in SUBSTVAR but not referenced in any file ─────────────
    # Includes both valid and invalid tokens so genuinely unused ones surface
    all_used_tokens   = valid_token_names | {t["token_name"] for t in invalid_tokens}
    unused_tokens_list = sorted(substvar_tokens - all_used_tokens) if has_substvar else []

    # ── Environment layer: validate each valid token against each env config ──
    # Secret/password tokens are excluded from missing + invalid_values checks.
    # They are externally managed via Fortanix and must never appear in ConfigMaps.
    # Their governance is handled entirely by the security_warnings / password_info
    # sections above; surfacing them here would create false validation failures.
    environments: Dict[str, dict] = {}
    for env, kv in env_config.items():
        matched:        List[str]  = []
        missing:        List[str]  = []
        invalid_values: List[dict] = []

        for token in sorted(valid_token_names):
            if _is_password_token(token):        # externally managed — skip env check
                continue
            if token not in kv:
                missing.append(token)
            elif not kv[token].strip():
                invalid_values.append({
                    "token_name": token,
                    "reason":     "Config value is empty or null",
                })
            else:
                matched.append(token)

        environments[env] = {
            "matched":        matched,
            "missing":        missing,
            "invalid_values": invalid_values,
        }

    # ── Summary ───────────────────────────────────────────────────────────────
    env_summary: Dict[str, dict] = {}
    overall_passed = True

    for env, result in environments.items():
        env_passed = (
            len(result["missing"]) == 0 and len(result["invalid_values"]) == 0
        )
        env_summary[env] = {
            "matched_count": len(result["matched"]),
            "missing_count": len(result["missing"]),
            "invalid_count": len(result["invalid_values"]),
            "passed":        env_passed,
        }
        if not env_passed:
            overall_passed = False

    if invalid_tokens or should_be_tokenized:
        overall_passed = False

    # Environment-aware security severity classification.
    # FAIL-severity warnings (secrets in SIT/UAT) block deployment readiness.
    # WARN-severity warnings (secrets in DEV/PROD) raise an advisory only.
    security_hard_failures = [w for w in security_warnings if w.get("severity") == "FAIL"]
    security_soft_warnings  = [w for w in security_warnings if w.get("severity") == "WARN"]

    if security_hard_failures:
        overall_passed = False

    # overall_status  — 3-state classification:
    #   "FAIL"  hard token/config failures OR secret exposure in SIT/UAT (blocking envs)
    #   "WARN"  validation passes but secret exposure in DEV/PROD (advisory envs only)
    #   "PASS"  no failures and no warnings
    if not overall_passed:
        overall_status = "FAIL"
    elif security_soft_warnings:
        overall_status = "WARN"
    else:
        overall_status = "PASS"

    # ── Optional: cross-environment config value comparison ───────────────────
    env_mismatch_summary: List[dict] = []
    if compare_configs:
        envs_list = sorted(env_config.keys())
        for token in sorted(valid_token_names):
            if _is_password_token(token):        # externally managed — skip comparison
                continue
            values = {env: env_config[env].get(token) for env in envs_list}
            non_none = [v for v in values.values() if v is not None]
            if len(set(non_none)) > 1:
                row: dict = {"token_name": token}
                row.update(values)
                env_mismatch_summary.append(row)

    return {
        "global": {
            "invalid_tokens":      invalid_tokens,
            "should_be_tokenized": should_be_tokenized,
            "valid_hardcoded":     valid_hardcoded,
            "security_warnings":   security_warnings,
            "password_info":       password_info,
            "unused_tokens": {
                "count":  len(unused_tokens_list),
                "tokens": unused_tokens_list,
            },
        },
        "environments":         environments,
        "env_mismatch_summary": env_mismatch_summary,
        "summary": {
            "total_process_tokens":      len(process_tokens),
            "total_resource_tokens":     len(resource_tokens),
            "substvar_token_count":      len(substvar_tokens),
            "valid_token_count":         len(valid_token_names),
            "invalid_token_count":       len(invalid_tokens),
            "should_be_tokenized_count": len(should_be_tokenized),
            "valid_hardcoded_count":     len(valid_hardcoded),
            "security_warnings_count":   len(security_warnings),
            "unused_token_count":        len(unused_tokens_list),
            "environments":              env_summary,
            "overall_status":            overall_status,
            "validation_passed":         overall_passed,
        },
    }

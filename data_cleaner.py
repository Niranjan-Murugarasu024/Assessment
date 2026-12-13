import json
import re


SENSITIVE_METADATA_KEYS = {
    "apikey",
    "secret",
    "secretkey",
    "secrettoken",
    "password",
    "passwd",
    "authorization",
    "accesstoken",
    "refreshtoken",
    "contactemail",
    "email",
    "emailaddress",
}

EMAIL_PATTERN = re.compile(
    r"(?<![\w.-])[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?![\w.-])"
)


def _is_sensitive_key(key: object) -> bool:
    if not isinstance(key, str):
        return False

    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    return (
        normalized in SENSITIVE_METADATA_KEYS
        or "apikey" in normalized
        or "secret" in normalized
        or "password" in normalized
        or "passwd" in normalized
        or "token" in normalized
        or "authorization" in normalized
        or "email" in normalized
    )


def _sanitize_metadata_value(value: object) -> object:
    if isinstance(value, dict):
        return {
            str(key): _sanitize_metadata_value(child)
            for key, child in value.items()
            if not _is_sensitive_key(key)
        }

    if isinstance(value, list):
        return [_sanitize_metadata_value(child) for child in value]

    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
            except (json.JSONDecodeError, TypeError):
                parsed = None
            if parsed is not None:
                sanitized = _sanitize_metadata_value(parsed)
                return json.dumps(sanitized, sort_keys=True)

        value = EMAIL_PATTERN.sub("[REDACTED]", value)
        return re.sub(
            r"(?i)\b(api[_ -]?key|secret(?:[_ -]?token)?|password|token)"
            r"\b\s*[:=]\s*[^\s,;\"'}]+",
            r"\1=[REDACTED]",
            value,
        )

    return value


def clean_record(raw: dict) -> dict:
    tenant_id = raw.get("tenant_id")
    normalized_tenant = (
        tenant_id.strip().lower()
        if isinstance(tenant_id, str) and tenant_id.strip()
        else "unknown"
    )

    risk_score = raw.get("risk_score")
    if isinstance(risk_score, bool):
        normalized_risk_score = 0
    elif isinstance(risk_score, int):
        normalized_risk_score = risk_score
    elif isinstance(risk_score, str):
        try:
            normalized_risk_score = int(risk_score.strip())
        except (TypeError, ValueError):
            normalized_risk_score = 0
    else:
        normalized_risk_score = 0

    metadata = raw.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}

    sanitized_metadata = _sanitize_metadata_value(metadata)
    if not isinstance(sanitized_metadata, dict):
        sanitized_metadata = {}

    region = sanitized_metadata.get("region")
    if not isinstance(region, str) or not region.strip():
        region = None

    return {
        "asset_id": raw.get("asset_id"),
        "name": raw.get("name"),
        "tenant_id": normalized_tenant,
        "owner_id": raw.get("owner_id"),
        "provider": raw.get("provider"),
        "risk_score": normalized_risk_score,
        "region": region,
        "raw_metadata": json.dumps(sanitized_metadata, sort_keys=True),
    }

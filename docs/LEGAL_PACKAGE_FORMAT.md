# Offline Legal Reference Package Format & Update Workflow

Offline legal packages are JSON bundles verified strictly by `LegalPackageVerifier` before DB writes:

```json
{
  "package_version": "legal-in-cyber-v1.0.0",
  "title": "...",
  "created_at": "ISO-8601 UTC",
  "source_verified_at": "ISO-8601 UTC",
  "acts": [...],
  "provisions": [{ "act_code": "...", "section_number": "...", "provision_sha256": "<64-hex>", ... }],
  "manifest_sha256": "<64-hex>",
  "integrity_seal": "<64-hex>"
}
```

## Security Checks on Installation

1. Rejects any dictionary containing forbidden executable keys (`__code__`, `exec`, `eval`, `script`, `python`, `__import__`, `cmd`).
2. Validates every Act and Provision URL against `OFFICIAL_DOMAIN_ALLOWLIST` over `https://`.
3. Rejects duplicate `(act_code, section_number)` pairs within one package.
4. Recomputes canonical per-provision SHA-256, canonical `manifest_sha256`, and `integrity_seal`.
5. Automatically marks packages `OUTDATED` when `source_verified_at` is older than 180 days (`PACKAGE_STALENESS_DAYS`).
6. Restricted solely to `Role.ADMIN` (`Permission.LEGAL_PACKAGE_MANAGE`); ordinary IO users and unrestricted Admin text edits are blocked.

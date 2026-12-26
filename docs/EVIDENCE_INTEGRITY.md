# Evidence Integrity & Change Detection (`app/evidence/hashing.py`, `integrity.py`, `change_detection.py`)

## Streaming SHA-256 Hashing

- `compute_sha256_streaming()` computes `SHA-256` (`hashlib.sha256`) over raw original file bytes in bounded chunks (default 1 MiB) via read-only descriptors (`SafeFileAccessService`).
- Every hash observation records `algorithm`, `hash_value`, `file_size_bytes`, `duration_ms`, `observed_at`, `observed_by_id`, `observation_kind` (`INITIAL_BASELINE | RESCAN | REVERIFY`), and `verification_result`.

## Baseline Preservation & Change Detection

- **Original Baseline Preserved:** `evidence_files.baseline_sha256` is recorded on initial baseline and **never silently overwritten**.
- **Reverification Outcomes:** `MATCH`, `CHANGED`, `MISSING`, `UNREADABLE`, `VERIFICATION_ERROR`.
- **Byte vs Metadata Separation:** Modification timestamp drift with matching SHA-256 is surfaced as a non-content note (`MATCH` with warning), whereas differing SHA-256 marks the file `CHANGED` and sets `requires_change_acknowledgement = true`.
- **Explicit Acknowledgement Required:** Changed, missing, or unreadable files cannot be selected for future processing unless an authorized IO explicitly acknowledges a `CHANGED` file (`POST .../acknowledge-change` with reason).
- *Disclaimer:* A matching SHA-256 indicates raw bytes match the recorded baseline observation; it does not independently certify forensic chain of custody or OS-level immutability.
